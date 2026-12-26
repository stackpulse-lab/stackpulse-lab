#!/usr/bin/env python3
"""Render and deliver circuit-breaker alerts for Feishu, DingTalk and WeCom.

Only the Python standard library is used. Webhook URLs are bearer credentials:
they are read from an environment variable or a 0600 file, validated against a
fixed allowlist of official bot hosts, and masked in every output line.

Exit codes: 0 delivered (or dry-run rendered), 1 network / platform rejection,
2 configuration or input error.

Usage::

    python3 notify_circuit.py --platform feishu --event auto \
        --state-file /var/lib/agent-guardrails/state.json --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

__version__ = "1.0.0"

EXIT_OK = 0
EXIT_DELIVER = 1
EXIT_USAGE = 2

ALLOWED_HOSTS = {
    "feishu": {"open.feishu.cn", "open.larksuite.com"},
    "dingtalk": {"oapi.dingtalk.com"},
    "wecom": {"qyapi.weixin.qq.com"},
}
ENV_VARS = {
    "feishu": "FEISHU_WEBHOOK_URL",
    "dingtalk": "DINGTALK_WEBHOOK_URL",
    "wecom": "WECOM_WEBHOOK_URL",
}
TEMPLATE_FILES = {
    "feishu": "feishu_card.json",
    "dingtalk": "dingtalk_markdown.json",
    "wecom": "wecom_markdown.json",
}
DEFAULT_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

EVENTS: Dict[str, Dict[str, str]] = {
    "circuit_open": {
        "severity": "critical",
        "label": "余额熔断已触发",
        "color": "red",
        "hint": "看门狗已停止 Agent 进程组。请先核对当日消耗与异常循环，再决定是否人工调整上限；次日基线会自动重置。",
    },
    "budget_error": {
        "severity": "error",
        "label": "余额源异常（失败关闭）",
        "color": "red",
        "hint": "余额查询失败，看门狗已按失败关闭原则停止 Agent。请检查网络、余额接口与 API Key 环境变量。",
    },
    "watchdog_stale": {
        "severity": "warning",
        "label": "看门狗心跳过期",
        "color": "orange",
        "hint": "超过宽限时间未收到看门狗心跳；请检查主机、容器资源与 watchdog 服务是否仍在运行。",
    },
    "recovered": {
        "severity": "ok",
        "label": "运行恢复",
        "color": "green",
        "hint": "账本显示已低于单日上限，Agent 可以继续运行；请确认上一轮异常已复盘并留下交接记录。",
    },
}

def validate_webhook_url(platform: str, url: str) -> str:
    """Allow only official HTTPS bot endpoints on port 443 with a path."""
    if platform not in ALLOWED_HOSTS:
        raise ValueError("unsupported platform: %s" % platform)
    if not isinstance(url, str) or not url.strip():
        raise ValueError("webhook URL is empty")
    url = url.strip()
    if len(url) > 2048:
        raise ValueError("webhook URL is too long")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https":
        raise ValueError("webhook URL must use https")
    if parsed.username or parsed.password:
        raise ValueError("webhook URL must not contain userinfo")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("webhook URL has an invalid port") from exc
    if port not in (None, 443):
        raise ValueError("webhook URL must use port 443")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS[platform]:
        raise ValueError("webhook host is not in the official allowlist for %s" % platform)
    if not parsed.path or parsed.path == "/":
        raise ValueError("webhook URL path is missing")
    return url


def mask_webhook_url(url: str) -> str:
    """Hide path and query (which carry the bot token)."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "<invalid-url>"
    return "%s://%s/***" % (parsed.scheme, parsed.hostname)


def load_env_file(path: str) -> Dict[str, str]:
    """Read simple KEY=VALUE lines from a 0600 env file without executing it."""
    file_path = Path(path)
    try:
        mode = file_path.stat().st_mode & 0o777
    except OSError as exc:
        raise ValueError("cannot stat alert env file") from exc
    if mode & 0o077:
        raise ValueError("alert env file must be chmod 600 (not group/world accessible)")
    values: Dict[str, str] = {}
    try:
        lines = file_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError("cannot read alert env file") from exc
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def load_webhook(platform: str, webhook_file: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> str:
    environ = os.environ if env is None else env
    env_var = ENV_VARS[platform]
    if webhook_file:
        values = load_env_file(webhook_file)
        candidates = [values.get(env_var, ""), values.get("ALERT_WEBHOOK_URL", "")]
        url = next((item for item in candidates if item), "")
    else:
        url = environ.get(env_var, "") or environ.get("ALERT_WEBHOOK_URL", "")
    if not url.strip():
        raise ValueError("webhook URL is not configured (%s or --webhook-file)" % env_var)
    return validate_webhook_url(platform, url)


def read_ledger(state_file: Optional[str]) -> Tuple[Dict[str, Any], Optional[str]]:
    if not state_file:
        return {}, "state_missing"
    try:
        with open(state_file, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}, "state_missing"
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}, "state_unreadable"
    if not isinstance(data, dict):
        return {}, "state_unreadable"
    return data, None


def resolve_event(requested: str, state: Dict[str, Any], state_error: Optional[str]) -> str:
    if requested and requested != "auto":
        if requested not in EVENTS:
            raise ValueError("unknown event: %s" % requested)
        return requested
    if state_error is not None:
        return "watchdog_stale"
    if state.get("circuit_open"):
        return "circuit_open"
    return "recovered"


def _fmt(value: Any, digits: int = 2) -> str:
    try:
        return ("%." + str(digits) + "f") % float(value)
    except (TypeError, ValueError):
        return "n/a"


def build_context(event: str, state: Dict[str, Any], state_error: Optional[str], now: Optional[float] = None) -> Dict[str, str]:
    meta = EVENTS[event]
    moment = time.localtime(now if now is not None else time.time())
    today = time.strftime("%Y-%m-%d", moment)
    date_label = str(state.get("date") or today)
    spent = _fmt(state.get("spent_cny", 0.0))
    cap = _fmt(state.get("cap_cny", 0.0))
    remaining = _fmt(state.get("remaining_cny", 0.0))
    balance = _fmt(state.get("balance_cny", 0.0))
    try:
        ratio = float(state.get("spent_cny", 0.0)) / float(state.get("cap_cny", 0.0)) * 100.0
        percent = "%.0f%%" % ratio if float(state.get("cap_cny", 0.0)) > 0 else "n/a"
    except (TypeError, ValueError, ZeroDivisionError):
        percent = "n/a"
    title = "[Guardrails] %s" % meta["label"]
    if event == "watchdog_stale":
        summary = "**%s**：未读到有效看门狗账本（%s）。" % (meta["label"], state_error or "state_missing")
    else:
        summary = "**%s**：今日已消耗 %s / %s CNY（%s），账户余额 %s CNY。" % (
            meta["label"], spent, cap, percent, balance,
        )
    markdown_lines = [
        "### %s" % title,
        "> 状态：%s" % meta["label"],
        "> 日期：%s" % date_label,
    ]
    if event == "watchdog_stale":
        markdown_lines.append("> 账本状态：%s" % (state_error or "state_missing"))
    markdown_lines.extend([
        "> 今日已消耗：%s / %s CNY" % (spent, cap),
        "> 账户余额：%s CNY" % balance,
        "> 剩余额度：%s CNY" % remaining,
        "> 事件：`%s`" % event,
        "",
        "**处置建议**：%s" % meta["hint"],
        "",
        "_Guardrails Kit 自动告警 · 非 LLM 确定性护栏_",
    ])
    return {
        "title": title,
        "header_color": meta["color"],
        "status_label": meta["label"],
        "date": date_label,
        "spent_cny": spent,
        "cap_cny": cap,
        "remaining_cny": remaining,
        "balance_cny": balance,
        "percent": percent,
        "event": event,
        "summary": summary,
        "action_hint": "**处置建议**：%s" % meta["hint"],
        "markdown": "\n".join(markdown_lines),
        "footer": "Guardrails Kit 自动告警 · 非 LLM 确定性护栏",
    }


def substitute(value: Any, context: Dict[str, str]) -> Any:
    if isinstance(value, str):
        result = value
        for key, replacement in context.items():
            result = result.replace("{{" + key + "}}", replacement)
        return result
    if isinstance(value, list):
        return [substitute(item, context) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, context) for key, item in value.items()}
    return value


def render_alert(platform: str, event: str, state: Dict[str, Any], template_dir: Optional[Path] = None, now: Optional[float] = None, state_error: Optional[str] = None) -> Dict[str, Any]:
    if platform not in TEMPLATE_FILES:
        raise ValueError("unsupported platform: %s" % platform)
    if event not in EVENTS:
        raise ValueError("unknown event: %s" % event)
    directory = Path(template_dir) if template_dir else DEFAULT_TEMPLATE_DIR
    template_path = directory / TEMPLATE_FILES[platform]
    try:
        template = json.loads(template_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("cannot load alert template for %s" % platform) from exc
    context = build_context(event, state, state_error, now=now)
    payload = substitute(template, context)
    serialized = json.dumps(payload, ensure_ascii=False)
    if "{{" in serialized:
        raise ValueError("unresolved placeholder in rendered alert")
    return payload


def _platform_ok(platform: str, body: Dict[str, Any]) -> bool:
    if platform == "feishu":
        if "code" in body:
            return body.get("code") == 0
        if "StatusCode" in body:
            return body.get("StatusCode") == 0
        return False
    return body.get("errcode") == 0


def send_alert(platform: str, payload: Dict[str, Any], url: str, timeout: float = 5.0, opener: Callable[..., Any] = urllib.request.urlopen) -> Tuple[int, bool, str]:
    """POST the rendered JSON; return (http_status, ok, detail). Never echoes the URL."""
    validated = validate_webhook_url(platform, url)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        validated,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "agent-guardrails-pack/%s" % __version__,
        },
        method="POST",
    )
    try:
        with opener(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200))
            raw = response.read(8192)
    except urllib.error.HTTPError as exc:
        return int(exc.code), False, "http_error"
    except Exception as exc:  # noqa: BLE001 - redact transport errors
        raise OSError("webhook transport error: %s" % type(exc).__name__) from exc
    try:
        body = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return status, False, "non_json_response"
    if not isinstance(body, dict):
        return status, False, "unexpected_response"
    if 200 <= status < 300 and _platform_ok(platform, body):
        return status, True, "accepted"
    code = body.get("code", body.get("errcode", "unknown"))
    return status, False, "platform_rejected code=%s" % code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="notify_circuit.py",
        description="Render and send Guardrails circuit-breaker alert cards.",
    )
    parser.add_argument("--version", action="version", version="agent-guardrails-pack " + __version__)
    parser.add_argument("--platform", choices=tuple(TEMPLATE_FILES), default="feishu")
    parser.add_argument("--event", choices=("auto",) + tuple(EVENTS), default="auto")
    parser.add_argument("--state-file", help="watchdog ledger JSON written by budget_watchdog.py")
    parser.add_argument("--webhook-file", help="0600 env file holding <PLATFORM>_WEBHOOK_URL")
    parser.add_argument("--template-dir", help="override alert template directory")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--dry-run", action="store_true", help="print rendered payload without sending")
    return parser


def main(argv: Optional[Sequence[str]] = None, opener: Callable[..., Any] = urllib.request.urlopen, now: Optional[float] = None) -> int:
    args = build_parser().parse_args(argv)
    state, state_error = read_ledger(args.state_file)
    try:
        event = resolve_event(args.event, state, state_error)
        payload = render_alert(
            args.platform,
            event,
            state,
            template_dir=Path(args.template_dir) if args.template_dir else None,
            now=now,
            state_error=state_error,
        )
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return EXIT_USAGE

    if args.dry_run:
        print(json.dumps({
            "ok": True,
            "dry_run": True,
            "platform": args.platform,
            "event": event,
            "state_error": state_error,
            "payload": payload,
        }, ensure_ascii=False))
        return EXIT_OK

    try:
        url = load_webhook(args.platform, args.webhook_file)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return EXIT_USAGE

    masked = mask_webhook_url(url)
    try:
        status, ok, detail = send_alert(args.platform, payload, url, timeout=args.timeout, opener=opener)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "platform": args.platform, "event": event, "url": masked, "error": str(exc)}, ensure_ascii=False))
        return EXIT_DELIVER
    print(json.dumps({
        "ok": ok,
        "platform": args.platform,
        "event": event,
        "url": masked,
        "http_status": status,
        "detail": detail,
    }, ensure_ascii=False))
    return EXIT_OK if ok else EXIT_DELIVER


if __name__ == "__main__":
    raise SystemExit(main())
