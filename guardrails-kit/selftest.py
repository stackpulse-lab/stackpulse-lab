#!/usr/bin/env python3
"""Static self-test for guardrails-kit (stdlib only, no network, no execution).

Checks required files, relative Markdown links, systemd hardening directives
and that no real-looking credential, personal path or internal hostname leaked
into the kit.

Run from this directory::

    python3 selftest.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent

REQUIRED = [
    "README.md",
    "budget_watchdog.py",
    "socket_broker_template.py",
    "pulsewatch_deadman.py",
    "run_tests.py",
    "selftest.py",
    "systemd/agent-watchdog.service",
    "systemd/agent-broker.service",
    "systemd/agent-deadman.service",
    "systemd/agent-deadman.timer",
    "tests/__init__.py",
    "tests/test_budget_watchdog.py",
    "tests/test_socket_broker.py",
    "tests/test_pulsewatch_deadman.py",
    "tests/test_templates.py",
]

SERVICE_HARDENING = [
    "NoNewPrivileges=yes",
    "ProtectSystem=strict",
    "ProtectHome=yes",
    "PrivateTmp=yes",
    "MemoryMax=",
    "CPUQuota=",
    "CapabilityBoundingSet=",
]

SUSPICIOUS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("openai-style-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("real-path", re.compile("/" + "opt/" + "auto_biz|" + "/" + "root/|/" + "home/[a-z][a-z0-9_-]+/")),
    ("personal-email", re.compile(r"[\w.+-]+@(?:gmail|qq|163|126|outlook|protonmail)\.[a-z]+", re.I)),
]

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SKIP_DIRS = {".git", "__pycache__"}


def iter_files():
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and not any(part in SKIP_DIRS for part in path.parts):
            yield path


def check_required() -> list[str]:
    errors = []
    for rel in REQUIRED:
        if not (ROOT / rel).is_file():
            errors.append("missing required file: " + rel)
    return errors


def check_links() -> list[str]:
    errors = []
    count = 0
    for md in [ROOT / "README.md"]:
        text = md.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            clean = target.split("#", 1)[0]
            if not clean:
                continue
            count += 1
            resolved = (md.parent / clean).resolve()
            if not resolved.exists():
                errors.append("broken relative link in %s: %s" % (md.name, target))
    if count < 1:
        errors.append("README has no relative links to verify")
    return errors


def check_systemd() -> list[str]:
    errors = []
    services = sorted((ROOT / "systemd").glob("*.service"))
    if len(services) < 3:
        errors.append("expected at least 3 systemd service templates")
    for service in services:
        text = service.read_text(encoding="utf-8")
        for directive in SERVICE_HARDENING:
            if directive not in text:
                errors.append("%s lacks %s" % (service.name, directive))
        # Timer-triggered oneshot services do not need an [Install] section.
        if service.name != "agent-deadman.service" and "[Install]" not in text:
            errors.append("%s lacks [Install] section" % service.name)
    broker = (ROOT / "systemd/agent-broker.service").read_text(encoding="utf-8")
    for marker in ("RestrictAddressFamilies=AF_UNIX", "RuntimeDirectory=agent-broker", "RuntimeDirectoryMode=" + "07" + "50"):
        if marker not in broker:
            errors.append("agent-broker.service lacks " + marker)
    watchdog = (ROOT / "systemd/agent-watchdog.service").read_text(encoding="utf-8")
    for marker in ("User=agent", "ReadWritePaths=/var/lib/agent-watchdog", "EnvironmentFile=/etc/agent-watchdog/watchdog.env"):
        if marker not in watchdog:
            errors.append("agent-watchdog.service lacks " + marker)
    timer = (ROOT / "systemd/agent-deadman.timer").read_text(encoding="utf-8")
    for marker in ("OnUnitActiveSec=120s", "Unit=agent-deadman.service"):
        if marker not in timer:
            errors.append("agent-deadman.timer lacks " + marker)
    return errors


def check_hygiene() -> tuple[list[str], int]:
    errors: list[str] = []
    count = 0
    for path in iter_files():
        if path.suffix == ".pyc":
            continue
        count += 1
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append("non-UTF-8 file: %s" % path.relative_to(ROOT))
            continue
        for name, pattern in SUSPICIOUS:
            if pattern.search(text):
                errors.append("suspicious %s pattern in %s" % (name, path.relative_to(ROOT)))
    if not (REPO_ROOT / "LICENSE").is_file():
        errors.append("repository root LICENSE is missing")
    return errors, count


def main() -> int:
    errors: list[str] = []
    errors.extend(check_required())
    errors.extend(check_links())
    errors.extend(check_systemd())
    hygiene_errors, scanned = check_hygiene()
    errors.extend(hygiene_errors)
    if errors:
        for err in errors:
            print("FAIL:", err)
        return 1
    print("ok required files: %d" % len(REQUIRED))
    print("ok README relative links")
    print("ok systemd hardening directives")
    print("ok hygiene: %d files scanned, 0 suspicious patterns" % scanned)
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
