#!/usr/bin/env python3
"""Read-only health quickcheck for the offer package. Standard library only.

Runs CronPulse's ``drift`` / ``timer-drift`` against a customer-provided
crontab or timer directory and, with ``--secrets``, LeakPulse against a repo
working tree; both JSON results become one small Markdown report. Nothing is
changed, no network is used, and no credentials are read. Command lines and
tool output are redacted before they reach the report, because cron entries
sometimes embed tokens.

Examples (run from this directory):

    python3 quickcheck.py --repo /path/to/repo --secrets \
        --crontab /path/to/crontab --expect-cron cron-manifest.json \
        --timers /etc/systemd/system --expect-timers timers.json \
        --out quickcheck-report.md

Exit codes: 0 = clean, 4 = drift or secrets found (report still written),
2 = missing tool / unreadable input / bad arguments.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

MAX_SNIPPET = 400

REDACTIONS = [
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{8,}"), "gh*_***"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{8,}"), "github_pat_***"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"), "sk-***"),
    (re.compile(r"\bAKIA[0-9A-Z]{12,}"), "AKIA***"),
    (
        re.compile(
            r"(?i)\b(token|secret|password|passwd|api[_-]?key|authorization)"
            r"(\s*[=:]\s*)(['\"]?)([^\s'\"]{6,})"
        ),
        r"\1\2\3***",
    ),
    (
        re.compile(r"https://(?:open\.feishu\.cn|qyapi\.weixin\.qq\.com|oapi\.dingtalk\.com)/\S+"),
        "https://<webhook-host>/***",
    ),
]


def redact(text: str) -> str:
    """Mask token-like values while keeping the surrounding context."""
    if not text:
        return ""
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_obj(item) for key, item in value.items()}
    return value


@dataclass
class CheckResult:
    name: str
    command: List[str]
    exit_code: Optional[int] = None
    payload: Optional[Dict[str, Any]] = None
    stderr: str = ""
    error: str = ""

    @property
    def drift(self) -> bool:
        return bool(self.payload and self.payload.get("drift"))

    def counts(self) -> Dict[str, int]:
        if not self.payload:
            return {}
        keys = ("missing", "unexpected", "changed", "duplicates", "never_fires")
        return {key: len(self.payload.get(key) or []) for key in keys}

    def status(self) -> str:
        if self.error:
            return "error"
        if self.exit_code == 0:
            return "clean"
        if self.exit_code == 4:
            return "drift"
        return f"exit {self.exit_code}"


@dataclass
class SecretsResult:
    command: List[str]
    exit_code: Optional[int] = None
    payload: Optional[Dict[str, Any]] = None
    stderr: str = ""
    error: str = ""

    def summary(self) -> Dict[str, int]:
        if not self.payload:
            return {}
        summary = self.payload.get("summary") or {}
        return {key: int(summary.get(key) or 0) for key in ("total", "high", "medium", "low")}

    def scanned(self) -> Dict[str, int]:
        if not self.payload:
            return {}
        scanned = self.payload.get("scanned") or {}
        return {key: int(scanned.get(key) or 0) for key in ("files", "commits")}

    def findings(self) -> List[Dict[str, Any]]:
        entries = (self.payload or {}).get("findings") or []
        return [entry for entry in entries if isinstance(entry, dict)]

    def status(self) -> str:
        if self.error:
            return "error"
        if self.exit_code == 0:
            return "clean"
        if self.exit_code == 1:
            return "findings"
        return f"exit {self.exit_code}"


@dataclass
class Report:
    generated_at: str
    tool: str
    checks: List[CheckResult] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    secrets: Optional[SecretsResult] = None

    def exit_code(self) -> int:
        codes = [c.exit_code for c in self.checks if c.exit_code is not None]
        if any(c.error for c in self.checks) or not (codes or self.secrets is not None):
            return 2
        if any(code not in (0, 4) for code in codes):
            return 2
        if self.secrets is not None:
            if self.secrets.error:
                return 2
            if self.secrets.exit_code == 1:
                return 4
            if self.secrets.exit_code != 0:
                return 2
        return 4 if any(code == 4 for code in codes) else 0


def resolve_tool(explicit: Optional[str]) -> Optional[List[str]]:
    if explicit:
        return shlex.split(explicit)
    env = os.environ.get("CRONPULSE")
    if env:
        return shlex.split(env)
    found = shutil.which("cronpulse")
    if found:
        return [found]
    if importlib.util.find_spec("cronpulse") is not None:
        return [sys.executable, "-m", "cronpulse"]
    return None


def run_check(tool: Sequence[str], args: Sequence[str], name: str) -> CheckResult:
    command = list(tool) + list(args)
    result = CheckResult(name=name, command=command)
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except FileNotFoundError:
        result.error = "CronPulse executable not found; install with: pip install cronpulse-cli"
        return result
    except subprocess.TimeoutExpired:
        result.error = "timed out after 120s"
        return result

    result.exit_code = proc.returncode
    result.stderr = redact(proc.stderr.strip())[:MAX_SNIPPET]
    raw = proc.stdout.strip()
    if not raw:
        if proc.returncode == 0:
            result.error = "tool produced no output"
        else:
            result.error = f"CronPulse exited {proc.returncode}: {result.stderr or 'no stderr'}"
        return result
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        result.error = "tool did not return JSON; stderr kept as evidence"
        return result
    if not isinstance(parsed, dict):
        result.error = "tool returned an unexpected JSON shape"
        return result
    result.payload = redact_obj(parsed)
    if proc.returncode not in (0, 4):
        result.error = f"CronPulse exited {proc.returncode}: {result.stderr or 'no stderr'}"
    return result


def resolve_leakpulse(explicit: Optional[str]) -> Optional[List[str]]:
    if explicit:
        return shlex.split(explicit)
    env = os.environ.get("LEAKPULSE")
    if env:
        return shlex.split(env)
    found = shutil.which("leakpulse")
    if found:
        return [found]
    if importlib.util.find_spec("leakpulse") is not None:
        return [sys.executable, "-m", "leakpulse"]
    return None


def run_secrets(
    tool: Sequence[str],
    repo: str,
    history: int,
    baseline: Optional[str],
) -> SecretsResult:
    args = ["scan", repo, "--format", "json", "--history", str(history)]
    if baseline:
        args += ["--baseline", baseline]
    result = SecretsResult(command=list(tool) + args)
    try:
        proc = subprocess.run(
            result.command,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except FileNotFoundError:
        result.error = "LeakPulse not found; install with: pip install leakpulse"
        return result
    except subprocess.TimeoutExpired:
        result.error = "timed out after 180s"
        return result

    result.exit_code = proc.returncode
    result.stderr = redact(proc.stderr.strip())[:MAX_SNIPPET]
    raw = proc.stdout.strip()
    if not raw:
        result.error = f"LeakPulse exited {proc.returncode}: {result.stderr or 'no output'}"
        return result
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        result.error = "LeakPulse did not return JSON; stderr kept as evidence"
        return result
    if not isinstance(parsed, dict):
        result.error = "LeakPulse returned an unexpected JSON shape"
        return result
    result.payload = redact_obj(parsed)
    if proc.returncode not in (0, 1):
        result.error = f"LeakPulse exited {proc.returncode}: {result.stderr or 'no stderr'}"
    return result


def build_report(args: argparse.Namespace) -> Report:
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    tool = resolve_tool(args.cronpulse)
    report = Report(generated_at=stamp, tool=" ".join(tool) if tool else "(not found)")
    report.notes.append("Read-only: no files were modified, no services restarted, no credentials read.")

    schedule_requested = bool(args.crontab or args.timers)
    if schedule_requested and not tool:
        report.checks.append(
            CheckResult(name="tool", command=["cronpulse"], error="CronPulse not found")
        )
        report.notes.append("Install CronPulse with: pip install cronpulse-cli")

    if schedule_requested and tool:
        if bool(args.crontab) != bool(args.expect_cron):
            report.checks.append(
                CheckResult(
                    name="crontab",
                    command=[],
                    error="--crontab and --expect-cron must be given together",
                )
            )
        elif args.crontab:
            report.checks.append(
                run_check(
                    tool,
                    ["drift", args.crontab, "--expect", args.expect_cron, "--json"]
                    + (["--system"] if args.system else []),
                    "crontab drift",
                )
            )

        if bool(args.timers) != bool(args.expect_timers):
            report.checks.append(
                CheckResult(
                    name="timers",
                    command=[],
                    error="--timers and --expect-timers must be given together",
                )
            )
        elif args.timers:
            report.checks.append(
                run_check(
                    tool,
                    ["timer-drift", *args.timers, "--expect", args.expect_timers, "--json"]
                    + (["--allow-relative"] if args.allow_relative else []),
                    "systemd timer drift",
                )
            )

    if args.secrets:
        if not args.repo:
            report.secrets = SecretsResult(command=[], error="--secrets requires --repo <path>")
        else:
            leak_tool = resolve_leakpulse(args.leakpulse)
            if not leak_tool:
                report.secrets = SecretsResult(
                    command=["leakpulse"], error="LeakPulse not found (install with: pip install leakpulse)"
                )
                report.notes.append("Install LeakPulse with: pip install leakpulse")
            else:
                report.secrets = run_secrets(
                    leak_tool, args.repo, args.history, args.baseline
                )
                if args.baseline:
                    report.notes.append(
                        f"Baseline used: `{args.baseline}`; only findings outside the baseline are listed."
                    )

    if not report.checks and report.secrets is None:
        report.checks.append(
            CheckResult(name="input", command=[], error="nothing to check; pass crontab, timer paths or --secrets")
        )
    return report


def _fmt_entry(kind: str, entry: Dict[str, Any]) -> str:
    command = entry.get("command")
    if command:
        detail = f"`{command}`"
    elif entry.get("calendar"):
        detail = f"`{entry.get('calendar')}`"
    elif entry.get("expected_calendar") or entry.get("actual_calendar"):
        expected_calendar = entry.get("expected_calendar") or "?"
        actual_calendar = entry.get("actual_calendar") or "?"
        detail = (
            f"`{entry.get('name') or '?'}` calendar "
            f"expected `{expected_calendar}` -> actual `{actual_calendar}`"
        )
    else:
        detail = "`(no command/calendar)`"
    expected = entry.get("expected_schedule")
    actual = entry.get("actual_schedule")
    if expected or actual:
        detail += f" expected `{expected or '?'}` -> actual `{actual or '?'}`"
    if entry.get("service"):
        detail += f" service `{entry['service']}`"
    elif (entry.get("expected_service") or entry.get("actual_service")) and (
        entry.get("expected_service") != entry.get("actual_service")
    ):
        detail += (
            f" service expected `{entry.get('expected_service') or '?'}`"
            f" -> actual `{entry.get('actual_service') or '?'}`"
        )
    line = entry.get("line")
    source = entry.get("source")
    location = ""
    if source:
        location = f" ({source}" + (f":{line})" if line else ")")
    return f"- {kind}: {detail}{location}"


def _fmt_finding(entry: Dict[str, Any]) -> str:
    severity = str(entry.get("severity") or "?")
    rule = entry.get("rule") or "?"
    path = entry.get("path") or "?"
    line = entry.get("line")
    match = entry.get("match") or ""
    location = f"{path}:{line}" if line else str(path)
    detail = f"- {severity}: `{rule}` at `{location}`"
    if match:
        detail += f" (masked `{match}`)"
    return detail


def render_markdown(report: Report, repo: Optional[str]) -> str:
    lines: List[str] = ["# Health quickcheck report (CI secrets + scheduled jobs)", ""]
    lines.append(f"- Generated: {report.generated_at}")
    if repo:
        lines.append(f"- Scope: `{repo}`")
    lines.append(f"- CronPulse: `{report.tool}`")
    lines.append(f"- Overall exit code: `{report.exit_code()}` (0 clean / 4 drift or secrets / 2 error)")
    lines.append("")

    lines.append("## Summary")
    lines.append("")
    if report.checks:
        lines.append("| Check | Status | Exit | Missing | Unexpected | Changed | Duplicates | Never fires |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for check in report.checks:
            counts = check.counts()
            row = [
                check.name,
                check.status(),
                str(check.exit_code if check.exit_code is not None else "-"),
            ]
            for key in ("missing", "unexpected", "changed", "duplicates", "never_fires"):
                row.append(str(counts.get(key, "-")))
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    if report.secrets is not None:
        secrets = report.secrets
        scanned = secrets.scanned()
        summary = secrets.summary()
        lines.append(
            "| Check | Status | Exit | Files | Findings | High | Medium | Low |"
        )
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        row = [
            "secrets scan",
            secrets.status(),
            str(secrets.exit_code if secrets.exit_code is not None else "-"),
            str(scanned.get("files", "-")),
            str(summary.get("total", "-")),
            str(summary.get("high", "-")),
            str(summary.get("medium", "-")),
            str(summary.get("low", "-")),
        ]
        lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    for check in report.checks:
        lines.append(f"## {check.name}")
        lines.append("")
        if check.error:
            lines.append(f"**Error:** {check.error}")
            lines.append("")
        if check.payload:
            for key, label in (
                ("missing", "Missing"),
                ("unexpected", "Unexpected"),
                ("changed", "Changed"),
                ("duplicates", "Duplicate entries"),
                ("never_fires", "Never fires (8-year window)"),
            ):
                entries = check.payload.get(key) or []
                if not entries:
                    continue
                lines.append(f"### {label} ({len(entries)})")
                lines.append("")
                for entry in entries:
                    if isinstance(entry, dict):
                        lines.append(_fmt_entry(label.lower(), entry))
                    else:
                        lines.append(f"- `{entry}`")
                lines.append("")
        if check.stderr:
            lines.append("```text")
            lines.append(check.stderr)
            lines.append("```")
            lines.append("")
        if check.command:
            lines.append("Evidence:")
            lines.append("")
            lines.append("```bash")
            lines.append(redact(" ".join(shlex.quote(part) for part in check.command)))
            lines.append(f"# exit {check.exit_code}")
            lines.append("```")
            lines.append("")

    if report.secrets is not None:
        secrets = report.secrets
        lines.append("## secrets scan")
        lines.append("")
        if secrets.error:
            lines.append(f"**Error:** {secrets.error}")
            lines.append("")
        findings = secrets.findings()
        if findings:
            shown = findings[:50]
            lines.append(f"### Findings ({len(findings)})")
            lines.append("")
            for entry in shown:
                lines.append(_fmt_finding(entry))
            if len(findings) > len(shown):
                lines.append(f"- … {len(findings) - len(shown)} more finding(s) omitted")
            lines.append("")
        if secrets.stderr:
            lines.append("```text")
            lines.append(secrets.stderr)
            lines.append("```")
            lines.append("")
        if secrets.command:
            lines.append("Evidence:")
            lines.append("")
            lines.append("```bash")
            lines.append(redact(" ".join(shlex.quote(part) for part in secrets.command)))
            lines.append(f"# exit {secrets.exit_code if secrets.exit_code is not None else '-'}")
            lines.append("```")
            lines.append("")

    lines.append("## Notes")
    lines.append("")
    for note in report.notes:
        lines.append(f"- {note}")
    lines.append("- Values in this report are redacted before rendering; review before sharing.")
    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only CI secrets + cron/systemd timer quickcheck (Markdown report)")
    parser.add_argument("--repo", help="repository path (scope header, and secrets scan target)")
    parser.add_argument("--secrets", action="store_true", help="also scan --repo for committed secrets with LeakPulse")
    parser.add_argument("--history", type=int, default=0, help="git history depth for --secrets (default: 0 = working tree)")
    parser.add_argument("--baseline", help="LeakPulse baseline JSON (only new findings are reported)")
    parser.add_argument("--leakpulse", help="LeakPulse command (default: $LEAKPULSE, PATH, then python -m)")
    parser.add_argument("--crontab", help="crontab file to inspect")
    parser.add_argument("--expect-cron", help="expected crontab manifest JSON")
    parser.add_argument("--system", action="store_true", help="crontab has a user column (/etc/crontab, /etc/cron.d)")
    parser.add_argument("--timers", nargs="+", help="timer files or directories (non-recursive)")
    parser.add_argument("--expect-timers", help="expected timer manifest JSON")
    parser.add_argument("--allow-relative", action="store_true", help="skip relative timers instead of failing")
    parser.add_argument("--cronpulse", help="CronPulse command (default: $CRONPULSE, PATH, then python -m)")
    parser.add_argument("--out", help="write Markdown here instead of stdout")
    args = parser.parse_args(argv)

    report = build_report(args)
    markdown = render_markdown(report, args.repo)
    if args.out:
        Path(args.out).write_text(markdown, encoding="utf-8")
        print(f"report written to {args.out} (exit {report.exit_code()})")
    else:
        print(markdown)
    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
