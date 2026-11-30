#!/usr/bin/env python3
"""End-to-end test for demo.py (stdlib unittest).

    python3 -m unittest discover -s tests -v

Skipped unless CronPulse and LeakPulse are importable (``pip install`` or
``PYTHONPATH=<repo>/src``) and ``git`` is available.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OFFER = HERE.parent


@unittest.skipUnless(
    importlib.util.find_spec("cronpulse") is not None
    and importlib.util.find_spec("leakpulse") is not None
    and shutil.which("git") is not None,
    "cronpulse/leakpulse/git not available",
)
class DemoTests(unittest.TestCase):
    def test_demo_runs_before_and_after(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sample.md"
            env = dict(os.environ)
            env["CRONPULSE"] = f"{sys.executable} -m cronpulse"
            env["LEAKPULSE"] = f"{sys.executable} -m leakpulse"
            proc = subprocess.run(
                [sys.executable, str(OFFER / "demo.py"), "--out", str(out)],
                capture_output=True,
                text=True,
                timeout=300,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("before remediation: exit 4", proc.stdout)
            self.assertIn("after remediation:  exit 0", proc.stdout)
            report = out.read_text(encoding="utf-8")
            self.assertIn("Overall exit code: `4`", report)
            self.assertIn("secrets scan | findings | 1", report)
            self.assertNotIn("ghp_", report.replace("ghp_*", ""))


if __name__ == "__main__":
    unittest.main()
