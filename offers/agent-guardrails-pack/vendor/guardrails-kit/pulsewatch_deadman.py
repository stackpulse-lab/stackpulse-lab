#!/usr/bin/env python3
"""External dead-man's-switch pinger for the budget watchdog.

The watchdog can only kill a process while the watchdog itself is alive. If
the whole host, container or watchdog unit dies, nothing local can notice.
This script closes that gap: run it from a separate timer (or another host)
and ping a PulseWatch heartbeat URL only while the watchdog state file is
fresh. When the watchdog stops ticking, pings stop, and PulseWatch alerts.

The ping URL is a bearer credential. It is read from an environment variable
or a 0600 file, never from the command line, and is masked in every output
line and log record. ``--dry-run`` makes no network calls.

Exit codes: 0 pinged (or dry-run would ping), 1 network/HTTP failure,
2 configuration error, 4 heartbeat stale or state unreadable (ping skipped).

Run ``python3 pulsewatch_deadman.py --help`` for CLI usage.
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
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

__version__ = "0.1.0"

DEFAULT_ENV = "PULSEWATCH_PING_URL"
DEFAULT_MAX_AGE_S = 300.0
DEFAULT_TIMEOUT_S = 5.0
MAX_URL_LENGTH = 2048

EXIT_OK = 0
EXIT_NETWORK = 1
EXIT_USAGE = 2
EXIT_STALE = 4


def mask_ping_url(url: str) -> str:
    """Hide the secret token path segment: ``https://host/ping/***``."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "<invalid-url>"
    host = parsed.hostname
    if parsed.port:
        host = "%s:%d" % (host, parsed.port)
    path = parsed.path or ""
    if "/ping/" in path:
        prefix = path.split("/ping/", 1)[0]
        path = prefix + "/ping/***"
    elif path:
        path = "/***"
    return "%s://%s%s" % (parsed.scheme, host, path)


def load_ping_url(env_var: str = DEFAULT_ENV, url_file: Optional[str] = None) -> str:
    """Read the ping URL from a 0600 file (preferred) or an env variable."""
    if url_file:
        try:
            mode = os.stat(url_file).st_mode & 0o777
        except OSError as exc:
            raise ValueError("cannot stat ping URL file") from exc
        if mode & 0o077:
            raise ValueError("ping URL file must not be group/world accessible (chmod 600)")
        try:
            with open(url_file, "r", encoding="utf-8") as handle:
                url = handle.read().strip()
        except OSError as exc:
            raise ValueError("cannot read ping URL file") from exc
    else:
        url = os.environ.get(env_var, "").strip()
    if not url:
        raise ValueError("ping URL is empty (use --ping-url-file or %s)" % env_var)
    if len(url) > MAX_URL_LENGTH:
        raise ValueError("ping URL is too long")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("ping URL must be an http(s) URL")
    if "/ping/" not in (parsed.path or ""):
        raise ValueError("ping URL path must contain /ping/")
    return url


def read_heartbeat_state(state_file: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Return (state, error). Missing or invalid JSON is an error."""
    try:
        with open(state_file, "r", encoding="utf-8") as handle:
            state = json.load(handle)
    except FileNotFoundError:
        return None, "state_missing"
    except (OSError, json.JSONDecodeError):
        return None, "state_unreadable"
    if not isinstance(state, dict):
        return None, "state_unreadable"
    return state, None


def evaluate_heartbeat(
    state_file: str,
    max_age_s: float,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Check whether the watchdog heartbeat is fresh enough to report."""
    now_ts = time.time() if now is None else float(now)
    state, error = read_heartbeat_state(state_file)
    if error is not None:
        return {"fresh": False, "reason": error, "age_s": None, "state": None}
    updated_ts = state.get("updated_ts")
    if not isinstance(updated_ts, (int, float)):
        return {"fresh": False, "reason": "state_missing_timestamp", "age_s": None, "state": state}
    age = now_ts - float(updated_ts)
    if age < -max_age_s:
        return {"fresh": False, "reason": "state_clock_skew", "age_s": round(age, 3), "state": state}
    age = max(0.0, age)
    if age > float(max_age_s):
        return {"fresh": False, "reason": "heartbeat_stale", "age_s": round(age, 3), "state": state}
    return {"fresh": True, "reason": "heartbeat_fresh", "age_s": round(age, 3), "state": state}


def send_ping(
    url: str,
    timeout: float = DEFAULT_TIMEOUT_S,
    opener: Callable[..., Any] = urllib.request.urlopen,
    user_agent: Optional[str] = None,
) -> Tuple[int, str]:
    """GET the ping URL; return (http_status, short_body)."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": user_agent or ("guardrails-kit-deadman/%s" % __version__)},
        method="GET",
    )
    try:
        with opener(request, timeout=timeout) as response:
            body = response.read(2048).decode("utf-8", errors="replace")
            return int(getattr(response, "status", 200)), body[:200]
    except urllib.error.HTTPError as exc:
        return int(exc.code), ""
    except Exception as exc:  # noqa: BLE001 - redact network errors
        raise OSError("ping transport error: %s" % type(exc).__name__) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulsewatch_deadman.py",
        description="Ping PulseWatch only while the local watchdog heartbeat is fresh.",
    )
    parser.add_argument("--version", action="version", version="guardrails-kit " + __version__)
    parser.add_argument("--state-file", required=True, help="watchdog ledger JSON written by budget_watchdog.py")
    parser.add_argument("--max-age", type=float, default=DEFAULT_MAX_AGE_S, help="maximum heartbeat age in seconds")
    parser.add_argument("--ping-url-file", help="0600 file containing the PulseWatch ping URL")
    parser.add_argument("--env-var", default=DEFAULT_ENV, help="environment variable holding the ping URL")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="HTTP timeout in seconds")
    parser.add_argument("--dry-run", action="store_true", help="decide and print without sending a request")
    parser.add_argument(
        "--skip-if-circuit-open",
        action="store_true",
        help="do not ping while the budget circuit breaker is open",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    heartbeat = evaluate_heartbeat(args.state_file, args.max_age)
    state = heartbeat.get("state") or {}
    summary: Dict[str, Any] = {
        "heartbeat": heartbeat["reason"],
        "fresh": heartbeat["fresh"],
        "age_s": heartbeat["age_s"],
        "circuit_open": bool(state.get("circuit_open", False)),
    }

    if not heartbeat["fresh"]:
        print(json.dumps({"decision": "skip", **summary}, ensure_ascii=False))
        return EXIT_STALE

    if args.skip_if_circuit_open and summary["circuit_open"]:
        print(json.dumps({"decision": "skip_circuit_open", **summary}, ensure_ascii=False))
        return EXIT_OK

    try:
        url = load_ping_url(args.env_var, args.ping_url_file)
    except ValueError as exc:
        print(json.dumps({"decision": "error", "error": str(exc), **summary}, ensure_ascii=False), file=sys.stderr)
        return EXIT_USAGE

    summary["url"] = mask_ping_url(url)

    if args.dry_run:
        print(json.dumps({"decision": "would_ping", "dry_run": True, **summary}, ensure_ascii=False))
        return EXIT_OK

    try:
        status, body = send_ping(url, timeout=args.timeout)
    except OSError as exc:
        print(json.dumps({"decision": "ping_failed", "error": str(exc), **summary}, ensure_ascii=False))
        return EXIT_NETWORK

    summary["http_status"] = status
    if 200 <= status < 300:
        print(json.dumps({"decision": "pinged", **summary}, ensure_ascii=False))
        return EXIT_OK
    summary["body_preview"] = body[:120]
    print(json.dumps({"decision": "ping_rejected", **summary}, ensure_ascii=False))
    return EXIT_NETWORK


if __name__ == "__main__":
    raise SystemExit(main())
