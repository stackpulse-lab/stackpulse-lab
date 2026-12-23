import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TemplateTests(unittest.TestCase):
    def test_selftest_passes(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "selftest.py")],
            capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("all checks passed", proc.stdout)

    def test_systemd_templates_are_least_privilege(self):
        services = sorted((ROOT / "systemd").glob("*.service"))
        self.assertGreaterEqual(len(services), 3)
        for service in services:
            text = service.read_text(encoding="utf-8")
            for directive in (
                "NoNewPrivileges=yes",
                "ProtectSystem=strict",
                "ProtectHome=yes",
                "PrivateTmp=yes",
                "MemoryMax=",
                "CPUQuota=",
                "CapabilityBoundingSet=",
                "RestrictAddressFamilies=",
            ):
                self.assertIn(directive, text, "%s lacks %s" % (service.name, directive))
        watchdog = (ROOT / "systemd/agent-watchdog.service").read_text(encoding="utf-8")
        self.assertIn("User=agent", watchdog)
        self.assertIn("ReadWritePaths=/var/lib/agent-watchdog", watchdog)
        broker = (ROOT / "systemd/agent-broker.service").read_text(encoding="utf-8")
        self.assertIn("RestrictAddressFamilies=AF_UNIX", broker)
        self.assertIn("RuntimeDirectory=agent-broker", broker)
        timer = (ROOT / "systemd/agent-deadman.timer").read_text(encoding="utf-8")
        self.assertIn("OnUnitActiveSec=120s", timer)
        deadman = (ROOT / "systemd/agent-deadman.service").read_text(encoding="utf-8")
        self.assertIn("SuccessExitStatus=0 4", deadman)
        self.assertIn("ReadOnlyPaths=/var/lib/agent-watchdog", deadman)

    def test_no_hardcoded_secrets_or_personal_paths(self):
        forbidden = ("/" + "opt/" + "auto" + "_biz", "/" + "root" + "/")
        for path in ROOT.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            text = path.read_text(encoding="utf-8")
            for needle in forbidden:
                self.assertNotIn(needle, text, "%s contains %s" % (path.relative_to(ROOT), needle))

    def test_readme_documents_components_and_pulsewatch(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in (
            "budget_watchdog.py",
            "socket_broker_template.py",
            "pulsewatch_deadman.py",
            "https://hook.kogasa.xyz",
            "SO_PEERCRED",
            "SIGKILL",
            "9.9",
            "English summary",
        ):
            self.assertIn(needle, readme)

    def test_cli_help_entry_points(self):
        for script in ("budget_watchdog.py", "socket_broker_template.py", "pulsewatch_deadman.py"):
            proc = subprocess.run(
                [sys.executable, str(ROOT / script), "--help"],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(proc.returncode, 0, script + ": " + proc.stderr)
            self.assertIn("usage:", proc.stdout.lower())


if __name__ == "__main__":
    unittest.main()
