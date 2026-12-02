#!/usr/bin/env python3
"""Issue and self-check a PulseWatch Pro license key (stdlib only).

The signing secret is read by the `pulsewatch` package from the environment
variable ``PULSEWATCH_LICENSE_SECRET``; this helper never prints it and never
writes it anywhere. By default the full license key is written to a 0600 file
and only a masked preview plus a SHA-256 fingerprint are printed.

Usage::

    python3 issue_license.py --email buyer@example.com --days 365 \
        --pulsewatch /opt/auto_biz/repos/pulsewatch \
        --out /tmp/pw-license-buyer.txt

Exit codes: 0 ok, 2 invalid arguments/paths, 3 license tool failed,
4 self-check failed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN_RE = re.compile(r"^pw1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
MIN_DAYS, MAX_DAYS = 1, 3660


def parse_email(value: str) -> str:
    email = (value or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise argparse.ArgumentTypeError("not a valid email address")
    return email


def parse_days(value: str) -> int:
    try:
        days = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("days must be an integer")
    if not (MIN_DAYS <= days <= MAX_DAYS):
        raise argparse.ArgumentTypeError(f"days must be between {MIN_DAYS} and {MAX_DAYS}")
    return days


def mask_token(token: str) -> str:
    parts = token.split(".")
    if len(parts) != 3:
        return "***"
    return f"{parts[0]}.{parts[1][:6]}…{parts[2][-4:]}"


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()[:16]


def _run(pulsewatch: Path, args: list[str]) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    return subprocess.run(
        [sys.executable, "-m", "pulsewatch.license", *args],
        cwd=str(pulsewatch),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _write_private(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (token + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(path, 0o600)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Issue a PulseWatch Pro license key")
    parser.add_argument("--email", required=True, type=parse_email,
                        help="license email; must match the console account")
    parser.add_argument("--days", type=parse_days, default=365,
                        help="validity in days (monthly 30, yearly 365)")
    parser.add_argument("--pulsewatch", default=os.environ.get("PULSEWATCH_DIR", ""),
                        help="path to the pulsewatch source checkout")
    parser.add_argument("--out", help="write the full key to this file (0600)")
    parser.add_argument("--show-token", action="store_true",
                        help="print the full key to stdout (for manual delivery)")
    args = parser.parse_args(argv)

    if not args.out and not args.show_token:
        parser.error("choose --out FILE or --show-token (avoid accidental key exposure)")

    if not args.pulsewatch:
        parser.error("--pulsewatch is required (or set PULSEWATCH_DIR)")
    pulsewatch = Path(args.pulsewatch).expanduser().resolve()
    if not (pulsewatch / "pulsewatch" / "license.py").is_file():
        print(f"error: no pulsewatch/license.py under {pulsewatch}", file=sys.stderr)
        return 2

    issued = _run(pulsewatch, ["issue", "--email", args.email, "--days", str(args.days)])
    if issued.returncode != 0:
        detail = (issued.stdout + issued.stderr).strip().splitlines()
        print("error: license issue failed: " + (detail[-1] if detail else f"exit {issued.returncode}"),
              file=sys.stderr)
        return 3
    token = issued.stdout.strip().splitlines()[-1].strip() if issued.stdout.strip() else ""
    if not TOKEN_RE.match(token):
        print("error: license tool returned an unexpected token format", file=sys.stderr)
        return 3

    checked = _run(pulsewatch, ["check", token])
    try:
        info = json.loads(checked.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        info = {}
    if checked.returncode != 0 or not info.get("valid"):
        print("error: self-check failed: " + str(info.get("reason", "unknown")), file=sys.stderr)
        return 4
    if (info.get("email") or "").lower() != args.email:
        print("error: self-check email mismatch", file=sys.stderr)
        return 4

    expires = info.get("expires_ts")
    expires_at = datetime.fromtimestamp(int(expires), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC") \
        if expires else "-"
    fp = fingerprint(token)

    print(f"email:       {args.email}")
    print(f"plan:        {info.get('plan', 'pro')}")
    print(f"expires:     {expires_at}")
    print(f"fingerprint: {fp}")
    print(f"key:         {mask_token(token)}")
    if args.out:
        _write_private(Path(args.out).expanduser(), token)
        print(f"written:     {args.out} (mode 0600)")
    if args.show_token:
        print(f"full-key:    {token}")
    print("reminder: deliver the key privately; never commit it or paste it into a public issue.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
