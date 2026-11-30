#!/usr/bin/env python3
"""Tests for quickcheck.py (stdlib unittest).

    python3 -m unittest discover -s tests -v

The integration cases need CronPulse importable (``pip install cronpulse-cli``
or ``PYTHONPATH=<cronpulse>/src``); they are skipped otherwise.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OFFER = HERE.parent
SPEC = importlib.util.spec_from_file_location("quickcheck", OFFER / "quickcheck.py")
quickcheck = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = quickcheck
SPEC.loader.exec_module(quickcheck)

HAVE_CRONPULSE = importlib.util.find_spec("cronpulse") is not None


class RedactionTests(unittest.TestCase):
    def test_masks_common_tokens(self) -> None:
        token = "ghp_" + "a" * 24
        text = f"GITHUB_TOKEN={token} curl https://open.feishu.cn/open-apis/bot/v2/hook/abcdef01-2345"
        masked = quickcheck.redact(text)
        self.assertNotIn(token, masked)
        self.assertNotIn("abcdef01-2345", masked)
        self.assertIn("GITHUB_TOKEN=", masked)

    def test_keeps_ordinary_text(self) -> None:
        text = "0 3 * * * /usr/local/bin/backup.sh --mode=full"
        self.assertEqual(quickcheck.redact(text), text)

    def test_redacts_nested_payload(self) -> None:
        payload = {"command": "deploy --token=supersecretvalue", "n": 3}
        masked = quickcheck.redact_obj(payload)
        self.assertNotIn("supersecretvalue", json.dumps(masked))
        self.assertEqual(masked["n"], 3)


@unittest.skipUnless(HAVE_CRONPULSE, "cronpulse is not importable")
class ReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = dict(os.environ)
        self.env["CRONPULSE"] = f"{sys.executable} -m cronpulse"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def run_main(self, *args: str) -> tuple[int, str]:
        out = self.root / "report.md"
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(self.env)
        try:
            code = quickcheck.main([*args, "--out", str(out)])
        finally:
            os.environ.clear()
            os.environ.update(old)
        return code, out.read_text(encoding="utf-8")

    def test_drift_report_redacts(self) -> None:
        token = "ghp_" + "b" * 24
        command = f"/usr/local/bin/backup.sh --token={token}"
        crontab = self.write("crontab", f"0 3 * * * {command}\n")
        expect = self.write(
            "expect.json",
            json.dumps({"entries": [{"schedule": "0 2 * * *", "command": command}]}),
        )
        code, report = self.run_main("--crontab", str(crontab), "--expect-cron", str(expect))
        self.assertEqual(code, 4)
        self.assertIn("Changed (1)", report)
        self.assertIn("exit 4", report)
        self.assertNotIn(token, report)
        self.assertIn("Read-only", report)

    def test_clean_crontab_exits_0(self) -> None:
        crontab = self.write("crontab", "0 2 * * * /usr/local/bin/backup.sh\n")
        expect = self.write(
            "expect.json",
            json.dumps({"entries": [{"schedule": "0 2 * * *", "command": "/usr/local/bin/backup.sh"}]}),
        )
        code, report = self.run_main("--crontab", str(crontab), "--expect-cron", str(expect))
        self.assertEqual(code, 0)
        self.assertIn("| crontab drift | clean | 0 |", report)

    def test_timer_drift_exits_4(self) -> None:
        units = self.root / "units"
        units.mkdir()
        (units / "backup.timer").write_text(
            "[Timer]\nOnCalendar=daily\nUnit=backup.service\n", encoding="utf-8"
        )
        expect = self.write(
            "timers.json",
            json.dumps({"timers": [{"name": "backup", "calendar": "Mon *-*-* 09:00:00", "service": "backup.service"}]}),
        )
        code, report = self.run_main("--timers", str(units), "--expect-timers", str(expect))
        self.assertEqual(code, 4)
        self.assertIn("systemd timer drift", report)
        self.assertIn("Missing (1)", report)

    def test_timer_change_shows_calendar_diff(self) -> None:
        units = self.root / "units"
        units.mkdir()
        (units / "backup.timer").write_text(
            "[Timer]\nOnCalendar=weekly\nUnit=backup.service\n", encoding="utf-8"
        )
        expect = self.write(
            "timers.json",
            json.dumps({"timers": [{"name": "backup.timer", "calendar": "daily", "service": "backup.service"}]}),
        )
        code, report = self.run_main("--timers", str(units), "--expect-timers", str(expect))
        self.assertEqual(code, 4)
        self.assertIn("calendar expected `daily` -> actual `weekly`", report)

    def test_missing_tool_exits_2(self) -> None:
        code, report = self.run_main("--crontab", "x", "--expect-cron", "y", "--cronpulse", "/nonexistent/cronpulse")
        self.assertEqual(code, 2)
        self.assertIn("Error", report)


class SecretsReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        (self.repo / "app.py").write_text("print('hello')\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def fake_tool(self, payload: dict, code: int) -> str:
        script = self.root / "fake_leak.py"
        script.write_text(
            "import json, sys\n"
            f"print(json.dumps({payload!r}))\n"
            f"sys.exit({code})\n",
            encoding="utf-8",
        )
        return f"{sys.executable} {script}"

    def run_main(self, *args: str) -> tuple[int, str]:
        out = self.root / "report.md"
        code = quickcheck.main([*args, "--out", str(out)])
        return code, out.read_text(encoding="utf-8")

    def test_findings_report_exit_4_and_redacted(self) -> None:
        token = "ghp_" + "c" * 24
        payload = {
            "tool": "leakpulse",
            "version": "0.5.0",
            "scanned": {"files": 1, "commits": 0},
            "summary": {"total": 1, "high": 1, "medium": 0, "low": 0},
            "findings": [
                {
                    "rule": "github-token",
                    "severity": "high",
                    "path": "app.py",
                    "line": 1,
                    "match": token,
                    "description": "GitHub token",
                }
            ],
        }
        tool = self.fake_tool(payload, 1)
        code, report = self.run_main(
            "--repo", str(self.repo), "--secrets", "--leakpulse", tool
        )
        self.assertEqual(code, 4)
        self.assertIn("secrets scan | findings | 1", report)
        self.assertIn("Findings (1)", report)
        self.assertIn("github-token", report)
        self.assertIn("app.py:1", report)
        self.assertNotIn(token, report)
        self.assertIn("exit 1", report)

    def test_clean_secrets_exit_0(self) -> None:
        payload = {
            "tool": "leakpulse",
            "version": "0.5.0",
            "scanned": {"files": 1, "commits": 0},
            "summary": {"total": 0, "high": 0, "medium": 0, "low": 0},
            "findings": [],
        }
        tool = self.fake_tool(payload, 0)
        code, report = self.run_main(
            "--repo", str(self.repo), "--secrets", "--leakpulse", tool
        )
        self.assertEqual(code, 0)
        self.assertIn("secrets scan | clean | 0 | 1 | 0", report)

    def test_secrets_without_repo_exits_2(self) -> None:
        tool = self.fake_tool({"summary": {}, "findings": []}, 0)
        code, report = self.run_main("--secrets", "--leakpulse", tool)
        self.assertEqual(code, 2)
        self.assertIn("--secrets requires --repo", report)

    def test_missing_leakpulse_exits_2(self) -> None:
        code, report = self.run_main(
            "--repo", str(self.repo), "--secrets", "--leakpulse", "/nonexistent/leakpulse"
        )
        self.assertEqual(code, 2)
        self.assertIn("LeakPulse not found", report)


if __name__ == "__main__":
    unittest.main()
