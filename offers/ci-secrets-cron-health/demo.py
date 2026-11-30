#!/usr/bin/env python3
"""One-command synthetic demo for the offer package. Standard library only.

Builds a throwaway git repo, a drifted crontab and a drifted set of systemd
timers under a temporary directory, then runs ``quickcheck.py`` twice:

1. before remediation, with a runtime-generated fake GitHub token committed in
   the repo and in a cron command -> report shows drift + one high finding;
2. after remediation (crontab/timers fixed, secret suppressed by a baseline)
   -> report is clean.

Nothing outside the temp directory is touched, no network is used, and the
fake token only exists for the duration of the run. The "before" report is
copied to ``samples/quickcheck-report.example.md`` so prospects can see what a
delivery report looks like without sending any real repository.

Run from the offer directory:

    PYTHONPATH=<cronpulse>/src:<leakpulse>/src \
    CRONPULSE="python3 -m cronpulse" LEAKPULSE="python3 -m leakpulse" \
    python3 demo.py

Exit codes: 0 = both stages behaved as expected, 1 = unexpected result,
2 = missing tool or failed setup.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_SAMPLE = ROOT / "samples" / "quickcheck-report.example.md"


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, check=False)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_fixture(root: Path) -> str:
    token = "ghp_" + secrets.token_hex(18)

    repo = root / "repo"
    repo.mkdir(parents=True)
    write(repo / "app" / "settings.py", f'GITHUB_TOKEN = "{token}"\n')
    write(repo / "README.md", "Synthetic demo repository for the StackPulse Lab offer.\n")
    run(["git", "init", "-q"], repo)
    run(["git", "config", "user.email", "demo@example.invalid"], repo)
    run(["git", "config", "user.name", "StackPulse Demo"], repo)
    run(["git", "add", "."], repo)
    run(["git", "commit", "-q", "-m", "synthetic fixture"], repo)

    # Drifted crontab: backup moved to weekdays, db snapshot carries a token.
    write(
        root / "crontab.txt",
        "\n".join(
            [
                "0 9 * * 1-5 /usr/local/bin/backup.sh --full",
                "*/5 * * * * /usr/local/bin/queue-health.sh",
                "0 3 * * * /usr/local/bin/logrotate-run.sh",
                f"30 2 * * * /usr/local/bin/db-snapshot.sh --token={token}",
                "",
            ]
        ),
    )

    units = root / "units"
    units.mkdir()
    write(units / "backup.timer", "[Timer]\nOnCalendar=daily\nUnit=backup.service\n")
    write(units / "report.timer", "[Timer]\nOnCalendar=weekly\nUnit=report.service\n")
    write(units / "cert-renew.timer", "[Timer]\nOnCalendar=*-*-* 04:15:00\nUnit=cert-renew.service\n")
    write(units / "rogue.timer", "[Timer]\nOnCalendar=daily\nUnit=rogue.service\n")

    write(
        root / "expect-cron.json",
        json.dumps(
            {
                "entries": [
                    {"schedule": "@daily", "command": "/usr/local/bin/backup.sh --full"},
                    {"schedule": "*/5 * * * *", "command": "/usr/local/bin/queue-health.sh"},
                    {"schedule": "0 3 * * *", "command": "/usr/local/bin/logrotate-run.sh"},
                    {"schedule": "30 2 * * *", "command": "/usr/local/bin/db-snapshot.sh"},
                ]
            },
            indent=2,
        )
        + "\n",
    )
    write(
        root / "expect-timers.json",
        json.dumps(
            {
                "timers": [
                    {"name": "backup.timer", "calendar": "daily", "service": "backup.service"},
                    {
                        "name": "report.timer",
                        "calendars": ["Mon..Fri 09:00", "Fri 18:00"],
                        "service": "report.service",
                    },
                    {
                        "name": "cert-renew.timer",
                        "calendar": "*-*-* 04:15:00",
                        "service": "cert-renew.service",
                    },
                ]
            },
            indent=2,
        )
        + "\n",
    )
    return token


def remediate(root: Path) -> None:
    write(
        root / "crontab.txt",
        "\n".join(
            [
                "@daily /usr/local/bin/backup.sh --full",
                "*/5 * * * * /usr/local/bin/queue-health.sh",
                "0 3 * * * /usr/local/bin/logrotate-run.sh",
                "30 2 * * * /usr/local/bin/db-snapshot.sh",
                "",
            ]
        ),
    )
    units = root / "units"
    write(units / "backup.timer", "[Timer]\nOnCalendar=daily\nUnit=backup.service\n")
    write(
        units / "report.timer",
        "[Timer]\nOnCalendar=Mon..Fri 09:00\nOnCalendar=Fri 18:00\nUnit=report.service\n",
    )
    write(units / "cert-renew.timer", "[Timer]\nOnCalendar=*-*-* 04:15:00\nUnit=cert-renew.service\n")
    (units / "rogue.timer").unlink()


def quickcheck(root: Path, out: Path, baseline: Path | None) -> subprocess.CompletedProcess:
    cmd = [
        sys.executable,
        str(ROOT / "quickcheck.py"),
        "--repo",
        "repo",
        "--secrets",
        "--history",
        "0",
        "--crontab",
        "crontab.txt",
        "--expect-cron",
        "expect-cron.json",
        "--timers",
        "units",
        "--expect-timers",
        "expect-timers.json",
        "--out",
        str(out),
    ]
    if baseline is not None:
        cmd += ["--baseline", str(baseline)]
    return run(cmd, root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synthetic end-to-end demo for the offer package")
    parser.add_argument("--out", default=str(DEFAULT_SAMPLE), help="where to write the sample report")
    args = parser.parse_args(argv)
    sample = Path(args.out)

    with tempfile.TemporaryDirectory(prefix="stackpulse-demo-") as tmp:
        root = Path(tmp)
        try:
            token = build_fixture(root)
        except OSError as exc:
            print(f"demo setup failed: {exc}", file=sys.stderr)
            return 2

        before_out = root / "report-before.md"
        before = quickcheck(root, before_out, None)
        if before.returncode != 4:
            print(f"expected exit 4 before remediation, got {before.returncode}", file=sys.stderr)
            print(before.stdout + before.stderr, file=sys.stderr)
            return 1

        baseline = root / "baseline.json"
        if os.environ.get("LEAKPULSE"):
            leak = shlex.split(os.environ["LEAKPULSE"])
        elif shutil.which("leakpulse"):
            leak = [shutil.which("leakpulse") or "leakpulse"]
        elif importlib.util.find_spec("leakpulse") is not None:
            leak = [sys.executable, "-m", "leakpulse"]
        else:
            print("LeakPulse not found; install with: pip install leakpulse", file=sys.stderr)
            return 2
        baseline_run = run(
            leak + ["scan", "repo", "--history", "0", "--write-baseline", str(baseline)],
            root,
        )
        if baseline_run.returncode != 0:
            print(f"baseline creation failed ({baseline_run.returncode})", file=sys.stderr)
            print(baseline_run.stdout + baseline_run.stderr, file=sys.stderr)
            return 2

        remediate(root)
        after_out = root / "report-after.md"
        after = quickcheck(root, after_out, baseline)
        if after.returncode != 0:
            print(f"expected exit 0 after remediation, got {after.returncode}", file=sys.stderr)
            print(after.stdout + after.stderr, file=sys.stderr)
            return 1

        before_text = before_out.read_text(encoding="utf-8")
        after_text = after_out.read_text(encoding="utf-8")
        for text in (before_text, after_text):
            if token in text:
                print("refusing to publish a report containing the raw token", file=sys.stderr)
                return 1

        sample.parent.mkdir(parents=True, exist_ok=True)
        sample.write_text(before_text, encoding="utf-8")

    print("before remediation: exit 4 (drift + 1 high finding)")
    print("after remediation:  exit 0 (baseline suppresses the known finding)")
    print(f"sample report: {sample}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
