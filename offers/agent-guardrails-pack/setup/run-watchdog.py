#!/usr/bin/env python3
"""Supervise an agent with guardrails-kit and send alert cards on breaker events.

Thin wrapper around ``vendor/guardrails-kit/budget_watchdog.py supervise``.
It preserves the watchdog exit code (0 / 2 / 3) and, after the supervised run
finishes, renders and delivers a Feishu / DingTalk / WeCom alert card when the
budget breaker opened (exit 3) or the balance source failed (exit 2).

Alert delivery is best-effort: a webhook outage never changes the watchdog's
own exit code. Webhook URLs are read from the alert env file / environment and
masked in all output.

Example::

    python3 setup/run-watchdog.py --state-file /var/lib/agent-guardrails/state.json \
        --alert-env-file /etc/agent-guardrails/alerts.env --dry-run-alerts -- \
        --cap-cny 2.0 --interval 60 --provider deepseek -- /usr/local/bin/agent-runner
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

__version__ = "1.0.0"


def _default_dirs() -> tuple[Path, Path]:
    pack_root = Path(__file__).resolve().parent.parent
    return pack_root / "vendor" / "guardrails-kit", pack_root / "alerts"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load module from %s" % path)
    module = importlib.util.module_from_spec(spec)
    # dataclasses and typing look the module up in sys.modules during exec.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run-watchdog.py",
        description="Run guardrails-kit budget_watchdog supervise and send alert cards on events.",
    )
    parser.add_argument("--version", action="version", version="agent-guardrails-pack " + __version__)
    parser.add_argument("--state-file", required=True, help="watchdog ledger JSON path")
    parser.add_argument("--kit-dir", help="directory containing budget_watchdog.py")
    parser.add_argument("--alerts-dir", help="directory containing notify_circuit.py")
    parser.add_argument("--alert-env-file", help="0600 env file with ALERT_PLATFORM and <PLATFORM>_WEBHOOK_URL")
    parser.add_argument("--alert-platform", choices=("feishu", "dingtalk", "wecom"), help="override ALERT_PLATFORM")
    parser.add_argument("--dry-run-alerts", action="store_true", help="print rendered alert payloads instead of sending")
    parser.add_argument("--notify-recovered", action="store_true", help="also send an alert when the run ends without an open breaker")
    parser.add_argument("--no-alerts", action="store_true", help="disable alert delivery")
    parser.add_argument("watchdog_args", nargs=argparse.REMAINDER, help="-- arguments forwarded to budget_watchdog.py supervise")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    default_kit, default_alerts = _default_dirs()
    kit_dir = Path(args.kit_dir) if args.kit_dir else default_kit
    alerts_dir = Path(args.alerts_dir) if args.alerts_dir else default_alerts

    try:
        watchdog_mod = _load_module("guardrails_budget_watchdog", kit_dir / "budget_watchdog.py")
        notify_mod = _load_module("guardrails_notify_circuit", alerts_dir / "notify_circuit.py")
    except (ImportError, OSError) as exc:
        print(json.dumps({"event": "error", "error": "module_load_failed: %s" % exc}, ensure_ascii=False), file=sys.stderr)
        return 2

    forwarded: List[str] = list(args.watchdog_args)
    if forwarded and forwarded[0] == "--":
        forwarded = forwarded[1:]
    if "--state-file" not in forwarded:
        forwarded = ["--state-file", args.state_file] + forwarded

    merged_env: Dict[str, str] = dict(os.environ)
    if args.alert_env_file:
        try:
            merged_env.update(notify_mod.load_env_file(args.alert_env_file))
        except ValueError as exc:
            print(json.dumps({"event": "alert_config_error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)

    try:
        rc = int(watchdog_mod.main(["supervise"] + forwarded))
    except SystemExit as exc:
        rc = int(exc.code) if isinstance(exc.code, int) else 2
    except Exception as exc:  # noqa: BLE001 - keep wrapper fail-closed
        print(json.dumps({"event": "watchdog_crashed", "error": type(exc).__name__}, ensure_ascii=False), file=sys.stderr)
        rc = 2

    if args.no_alerts:
        return rc

    event: Optional[str] = None
    if rc == 3:
        event = "circuit_open"
    elif rc == 2:
        event = "budget_error"
    elif args.notify_recovered:
        event = "auto"

    if event is None:
        return rc

    platform = args.alert_platform or merged_env.get("ALERT_PLATFORM", "feishu").strip() or "feishu"
    if platform not in ("feishu", "dingtalk", "wecom"):
        print(json.dumps({"event": "alert_skipped", "reason": "unsupported_platform", "platform": platform}, ensure_ascii=False))
        return rc

    state, state_error = notify_mod.read_ledger(args.state_file)
    if event == "auto":
        event = notify_mod.resolve_event("auto", state, state_error)
        if event == "watchdog_stale":
            return rc

    try:
        payload = notify_mod.render_alert(platform, event, state, state_error=state_error)
    except ValueError as exc:
        print(json.dumps({"event": "alert_render_failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return rc

    if args.dry_run_alerts:
        print(json.dumps({
            "event": "alert",
            "dry_run": True,
            "platform": platform,
            "alert_event": event,
            "payload": payload,
        }, ensure_ascii=False))
        return rc

    try:
        url = notify_mod.load_webhook(platform, None, env=merged_env)
    except ValueError as exc:
        print(json.dumps({"event": "alert_skipped", "reason": "webhook_not_configured", "detail": str(exc), "alert_event": event}, ensure_ascii=False))
        return rc

    try:
        status, ok, detail = notify_mod.send_alert(platform, payload, url)
    except (OSError, ValueError) as exc:
        print(json.dumps({"event": "alert_failed", "alert_event": event, "platform": platform, "error": str(exc)}, ensure_ascii=False))
        return rc
    print(json.dumps({
        "event": "alert",
        "dry_run": False,
        "platform": platform,
        "alert_event": event,
        "url": notify_mod.mask_webhook_url(url),
        "ok": ok,
        "http_status": status,
        "detail": detail,
    }, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
