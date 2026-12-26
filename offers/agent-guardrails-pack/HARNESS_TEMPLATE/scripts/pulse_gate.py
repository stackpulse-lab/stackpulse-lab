#!/usr/bin/env python3
"""Dual circuit-breaker gate for an unattended AI agent pulse / round.

Reads the harness state file, the guardrails-kit watchdog ledger and the
previous round's HANDOFF.md, then decides whether the next round may start.

Exit codes (designed so a shell wrapper or systemd can route each failure):

    0  allow
    2  invalid input / config / unreadable ledger (fail closed)
    3  budget circuit open (watchdog ledger circuit_open or spent >= cap)
    4  frequency / anti-spin circuit open (rounds, no-progress or steps)
    5  handoff missing, incomplete, or contains secret-looking material

Standard library only, no network, read-only.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

EXIT_ALLOW = 0
EXIT_INVALID = 2
EXIT_BUDGET = 3
EXIT_FREQUENCY = 4
EXIT_HANDOFF = 5

DEFAULT_CAPS = {
    "daily_api_cap_cny": 2.0,
    "warn_ratio": 0.8,
    "max_rounds_per_day": 24,
    "max_steps_per_round": 30,
    "max_no_progress_rounds": 2,
}
REQUIRED_HANDOFF_SECTIONS = ("时间", "本轮目标", "结果", "验证证据", "产物", "下一步")
VALID_STATUSES = ("done", "partial", "blocked", "failed")
SECRET_PATTERNS = (
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("api-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("cloud-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("feishu-webhook", re.compile(r"open\.feishu\.cn/open-apis/bot/v2/hook/[0-9A-Za-z-]{16,}")),
    ("dingtalk-webhook", re.compile(r"oapi\.dingtalk\.com/robot/send\?access_token=[0-9A-Za-z]{16,}")),
    ("wecom-webhook", re.compile(r"qyapi\.weixin\.qq\.com/cgi-bin/webhook/send\?key=[0-9A-Za-z-]{16,}")),
)
HEADING = re.compile(r"^##\s+(.+?)\s*$")


class GateError(Exception):
    def __init__(self, exit_code: int, code: str, reason: str) -> None:
        super().__init__(reason)
        self.exit_code = exit_code
        self.code = code
        self.reason = reason


def parse_now(value: Optional[str]) -> _dt.datetime:
    if not value:
        return _dt.datetime.now().astimezone()
    text = str(value).strip()
    try:
        moment = _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GateError(EXIT_INVALID, "invalid_now", "--now must be ISO-8601 or epoch seconds") from exc
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment


def load_json_file(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise GateError(EXIT_INVALID, "%s_unreadable" % label, "cannot read %s JSON: %s" % (label, path.name)) from exc


def load_caps(path: Optional[Path]) -> Dict[str, Any]:
    caps = dict(DEFAULT_CAPS)
    if path is not None:
        data = load_json_file(path, "caps")
        if not isinstance(data, dict):
            raise GateError(EXIT_INVALID, "caps_invalid", "caps config must be a JSON object")
        caps.update(data)
    for key in ("daily_api_cap_cny", "warn_ratio", "max_rounds_per_day", "max_steps_per_round", "max_no_progress_rounds"):
        value = caps.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            raise GateError(EXIT_INVALID, "caps_invalid", "caps.%s must be a positive number" % key)
    if float(caps["warn_ratio"]) > 1:
        raise GateError(EXIT_INVALID, "caps_invalid", "caps.warn_ratio must be <= 1")
    return caps


def load_state(path: Path) -> Dict[str, Any]:
    data = load_json_file(path, "state")
    if not isinstance(data, dict):
        raise GateError(EXIT_INVALID, "state_invalid", "state must be a JSON object")
    daily = data.get("daily")
    if not isinstance(daily, dict):
        raise GateError(EXIT_INVALID, "state_invalid", "state.daily must be an object")
    for key in ("rounds", "no_progress_rounds", "steps_in_round"):
        value = daily.get(key, 0)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise GateError(EXIT_INVALID, "state_invalid", "state.daily.%s must be a non-negative integer" % key)
    if not isinstance(data.get("phase", ""), str):
        raise GateError(EXIT_INVALID, "state_invalid", "state.phase must be a string")
    return data


def check_budget(ledger_path: Optional[Path], caps: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    warnings: List[str] = []
    if ledger_path is None:
        return {"checked": False}, warnings
    ledger = load_json_file(ledger_path, "ledger")
    if not isinstance(ledger, dict):
        raise GateError(EXIT_INVALID, "ledger_unreadable", "watchdog ledger must be a JSON object")
    try:
        spent = float(ledger.get("spent_cny", 0.0))
        ledger_cap = float(ledger.get("cap_cny", caps["daily_api_cap_cny"]))
    except (TypeError, ValueError) as exc:
        raise GateError(EXIT_INVALID, "ledger_unreadable", "watchdog ledger has non-numeric spend") from exc
    cap = ledger_cap if ledger_cap > 0 else float(caps["daily_api_cap_cny"])
    info = {
        "checked": True,
        "date": ledger.get("date"),
        "spent_cny": round(spent, 4),
        "cap_cny": round(cap, 4),
        "circuit_open": bool(ledger.get("circuit_open", False)),
    }
    if info["circuit_open"] or spent >= cap - 1e-9:
        raise GateError(EXIT_BUDGET, "budget_circuit_open", "daily spend %.2f / %.2f CNY reached the cap" % (spent, cap))
    if spent >= cap * float(caps["warn_ratio"]):
        warnings.append("budget_warn: spent %.2f / %.2f CNY is above the %.0f%% warning line" % (spent, cap, float(caps["warn_ratio"]) * 100))
    return info, warnings


def check_frequency(state: Dict[str, Any], caps: Dict[str, Any], today: str) -> Dict[str, Any]:
    daily = state.get("daily", {})
    same_day = daily.get("date") == today
    rounds = int(daily.get("rounds", 0)) if same_day else 0
    no_progress = int(daily.get("no_progress_rounds", 0)) if same_day else 0
    steps = int(daily.get("steps_in_round", 0)) if same_day else 0
    info = {
        "today": today,
        "same_day": same_day,
        "rounds": rounds,
        "max_rounds": int(caps["max_rounds_per_day"]),
        "no_progress_rounds": no_progress,
        "max_no_progress_rounds": int(caps["max_no_progress_rounds"]),
        "steps_in_round": steps,
        "max_steps_per_round": int(caps["max_steps_per_round"]),
    }
    if rounds >= info["max_rounds"]:
        raise GateError(EXIT_FREQUENCY, "max_rounds_reached", "today already used %d / %d rounds" % (rounds, info["max_rounds"]))
    if no_progress >= info["max_no_progress_rounds"]:
        raise GateError(EXIT_FREQUENCY, "no_progress_circuit_open", "%d consecutive rounds without new evidence (limit %d)" % (no_progress, info["max_no_progress_rounds"]))
    if steps > info["max_steps_per_round"]:
        raise GateError(EXIT_FREQUENCY, "max_steps_per_round_exceeded", "steps_in_round %d exceeds limit %d" % (steps, info["max_steps_per_round"]))
    return info


def parse_handoff(text: str) -> Dict[str, str]:
    sections: Dict[str, List[str]] = {}
    current: Optional[str] = None
    for line in text.splitlines():
        match = HEADING.match(line)
        if match:
            current = match.group(1).strip()
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return {key: "\n".join(value).strip() for key, value in sections.items()}


def check_handoff(path: Path) -> Dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GateError(EXIT_HANDOFF, "handoff_missing", "cannot read HANDOFF.md") from exc
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            raise GateError(EXIT_HANDOFF, "handoff_contains_secret", "HANDOFF.md looks like it contains a real secret (%s); redact it first" % name)
    sections = parse_handoff(text)
    missing = [name for name in REQUIRED_HANDOFF_SECTIONS if not sections.get(name)]
    if missing:
        raise GateError(EXIT_HANDOFF, "handoff_incomplete", "HANDOFF.md missing or empty sections: %s" % ", ".join(missing))
    status_line = sections["结果"].splitlines()[0].strip().lower()
    status = status_line.split()[0].strip(":：,，") if status_line else ""
    if status not in VALID_STATUSES:
        raise GateError(EXIT_HANDOFF, "handoff_invalid_status", "HANDOFF.md 结果 must start with one of: %s" % "/".join(VALID_STATUSES))
    return {
        "checked": True,
        "status": status,
        "goal": sections["本轮目标"].splitlines()[0].strip()[:120],
        "next": sections["下一步"].splitlines()[0].strip()[:120],
    }


def evaluate(state_path: Path, handoff_path: Optional[Path], ledger_path: Optional[Path], caps_path: Optional[Path], now_text: Optional[str], require_handoff: bool) -> Dict[str, Any]:
    moment = parse_now(now_text)
    today = moment.date().isoformat()
    caps = load_caps(caps_path)
    state = load_state(state_path)
    budget, warnings = check_budget(ledger_path, caps)
    frequency = check_frequency(state, caps, today)
    handoff: Dict[str, Any] = {"checked": False}
    if require_handoff or handoff_path is not None:
        if handoff_path is None:
            raise GateError(EXIT_HANDOFF, "handoff_missing", "--require-handoff needs --handoff PATH")
        handoff = check_handoff(handoff_path)
    return {
        "decision": "allow",
        "exit_code": EXIT_ALLOW,
        "today": today,
        "phase": state.get("phase", ""),
        "budget": budget,
        "frequency": frequency,
        "handoff": handoff,
        "warnings": warnings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulse_gate.py",
        description="Dual circuit-breaker gate: budget (3), frequency (4), handoff (5), invalid input (2).",
    )
    parser.add_argument("--version", action="version", version="agent-guardrails-pack " + __version__)
    parser.add_argument("--state", required=True, help="HARNESS_TEMPLATE STATE.json for your agent")
    parser.add_argument("--handoff", help="previous round HANDOFF.md")
    parser.add_argument("--ledger", help="guardrails-kit watchdog ledger JSON")
    parser.add_argument("--caps", help="caps JSON (defaults to ../config/caps.json)")
    parser.add_argument("--now", help="ISO-8601 timestamp or epoch seconds (default: now)")
    parser.add_argument("--require-handoff", action="store_true", help="fail with exit 5 unless HANDOFF.md is valid")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    caps_path = Path(args.caps) if args.caps else Path(__file__).resolve().parent.parent / "config" / "caps.json"
    try:
        result = evaluate(
            state_path=Path(args.state),
            handoff_path=Path(args.handoff) if args.handoff else None,
            ledger_path=Path(args.ledger) if args.ledger else None,
            caps_path=caps_path,
            now_text=args.now,
            require_handoff=args.require_handoff,
        )
    except GateError as exc:
        print(json.dumps({"decision": "deny", "exit_code": exc.exit_code, "code": exc.code, "reason": exc.reason}, ensure_ascii=False))
        return exc.exit_code
    print(json.dumps(result, ensure_ascii=False))
    return EXIT_ALLOW


if __name__ == "__main__":
    raise SystemExit(main())
