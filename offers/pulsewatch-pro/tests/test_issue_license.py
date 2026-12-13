#!/usr/bin/env python3
"""Tests for the PulseWatch Pro purchase/delivery package (stdlib only).

Run from this directory:

    python3 -m unittest discover -s tests -v

The end-to-end test uses the local pulsewatch checkout (``PULSEWATCH_DIR`` or
the default path) and a signing secret generated at runtime; no real key is
stored in this repository.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "issue_license.py"
PULSEWATCH = Path(os.environ.get("PULSEWATCH_DIR", "/opt/auto_biz/repos/pulsewatch")).resolve()
STORE_URL = "https://afdian.com/a/stackpulse-lab"

sys.path.insert(0, str(SCRIPT.parent))
import issue_license  # noqa: E402

TOKEN_RE = re.compile(r"^pw1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SUSPICIOUS = [
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[0-9a-f-]{20,}"),
]


def run_script(args, env=None, cwd=None):
    merged = os.environ.copy()
    merged.update(env or {})
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(cwd or ROOT),
        env=merged,
        capture_output=True,
        text=True,
        timeout=60,
    )


class ValidationTests(unittest.TestCase):
    def test_email(self):
        self.assertEqual(issue_license.parse_email(" Buyer@Example.COM "), "buyer@example.com")
        for bad in ("", "buyer", "buyer@", "@example.com", "a b@example.com"):
            with self.assertRaises(Exception):
                issue_license.parse_email(bad)

    def test_days(self):
        self.assertEqual(issue_license.parse_days("30"), 30)
        for bad in ("0", "-1", "3661", "abc"):
            with self.assertRaises(Exception):
                issue_license.parse_days(bad)

    def test_mask_hides_payload_and_signature(self):
        token = "pw1.abcdefghijklmnop.qrstuvwxyz012345"
        masked = issue_license.mask_token(token)
        self.assertTrue(masked.startswith("pw1.abcdef"))
        self.assertIn("…", masked)
        self.assertNotIn("abcdefghijklmnop", masked)
        self.assertNotIn("qrstuvwxyz012345", masked)

    def test_fingerprint_is_stable_and_short(self):
        token = "pw1.a.b"
        self.assertEqual(issue_license.fingerprint(token), issue_license.fingerprint(" " + token + "\n"))
        self.assertEqual(len(issue_license.fingerprint(token)), 16)


@unittest.skipUnless((PULSEWATCH / "pulsewatch" / "license.py").is_file(),
                     f"pulsewatch checkout not found at {PULSEWATCH}")
class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.signing_key = secrets.token_hex(24)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _env(self, **extra):
        env = {"PULSEWATCH_LICENSE_SECRET": self.signing_key, "PULSEWATCH_DIR": str(PULSEWATCH)}
        env.update(extra)
        return env

    def test_issue_writes_private_file_and_only_masks_stdout(self):
        out = Path(self.tmp.name) / "license.txt"
        result = run_script([
            "--email", "buyer@example.com", "--days", "365",
            "--pulsewatch", str(PULSEWATCH), "--out", str(out),
        ], env=self._env())
        self.assertEqual(result.returncode, 0, result.stderr)

        token = out.read_text(encoding="utf-8").strip()
        self.assertRegex(token, TOKEN_RE)
        mode = stat.S_IMODE(out.stat().st_mode)
        self.assertEqual(mode, 0o600)
        self.assertNotIn(token, result.stdout)
        self.assertNotIn("full-key", result.stdout)
        self.assertIn("fingerprint:", result.stdout)
        self.assertIn(issue_license.fingerprint(token), result.stdout)

        check = subprocess.run(
            [sys.executable, "-m", "pulsewatch.license", "check", token],
            cwd=str(PULSEWATCH), env=self._env(), capture_output=True, text=True, timeout=30,
        )
        info = json.loads(check.stdout.strip())
        self.assertTrue(info["valid"], info)
        self.assertEqual(info["email"], "buyer@example.com")
        self.assertEqual(info["plan"], "pro")

    def test_show_token_is_explicit(self):
        result = run_script([
            "--email", "buyer@example.com", "--days", "30",
            "--pulsewatch", str(PULSEWATCH), "--show-token",
        ], env=self._env())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("full-key:", result.stdout)

    def test_requires_explicit_output_choice(self):
        result = run_script([
            "--email", "buyer@example.com", "--pulsewatch", str(PULSEWATCH),
        ], env=self._env())
        self.assertEqual(result.returncode, 2)
        self.assertIn("--out", result.stderr)

    def test_missing_secret_fails_closed(self):
        out = Path(self.tmp.name) / "license.txt"
        env = self._env()
        env.pop("PULSEWATCH_LICENSE_SECRET")
        result = run_script([
            "--email", "buyer@example.com", "--pulsewatch", str(PULSEWATCH), "--out", str(out),
        ], env=env)
        self.assertEqual(result.returncode, 3)
        self.assertFalse(out.exists())
        self.assertNotIn(self.signing_key, result.stdout + result.stderr)

    def test_invalid_days_rejected(self):
        result = run_script([
            "--email", "buyer@example.com", "--days", "0",
            "--pulsewatch", str(PULSEWATCH), "--show-token",
        ], env=self._env())
        self.assertEqual(result.returncode, 2)


class DocsTests(unittest.TestCase):
    def _read(self, rel):
        return (ROOT / rel).read_text(encoding="utf-8")

    def test_required_files(self):
        for rel in ("README.md", "selftest.py", "issue_license.py",
                    "templates/license-request.md", "templates/license-delivery.md"):
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_pricing_and_quota_are_explicit(self):
        text = self._read("README.md")
        for needle in ("9.9 CNY / 月", "49 CNY / 年", "50 个监控位", "免费 3 个"):
            self.assertIn(needle, text)

    def test_faq_covers_operational_questions(self):
        text = self._read("README.md")
        for needle in ("到期后监控会被删除吗", "退款", "换邮箱", "自部署", "离线", "发票"):
            self.assertIn(needle, text)

    def test_never_asks_for_credentials(self):
        text = self._read("README.md") + self._read("templates/license-request.md")
        self.assertIn("不要", text)
        self.assertIn("密钥", text)
        self.assertIn("密码", text)

    def test_relative_links_resolve(self):
        broken = []
        for md in ROOT.rglob("*.md"):
            if "__pycache__" in md.parts:
                continue
            for target in LINK_RE.findall(md.read_text(encoding="utf-8")):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                path = (md.parent / target.split("#", 1)[0]).resolve()
                if not path.exists():
                    broken.append(f"{md.relative_to(ROOT)} -> {target}")
        self.assertEqual(broken, [])

    def test_no_secret_like_strings(self):
        offenders = []
        for path in ROOT.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for pattern in SUSPICIOUS:
                if pattern.search(text):
                    offenders.append(f"{path.relative_to(ROOT)}: {pattern.pattern}")
        self.assertEqual(offenders, [])

    def test_templates_use_placeholders_only(self):
        delivery = self._read("templates/license-delivery.md")
        self.assertIn("<pw1.", delivery)
        for match in re.finditer(r"pw1\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)", delivery):
            self.assertEqual(set(match.group(1)), {"x"})
            self.assertEqual(set(match.group(2)), {"x"})

    def test_purchase_path_points_to_live_store(self):
        """The store went live on 2026-12-06; the doc must not send buyers away."""
        text = self._read("README.md")
        self.assertIn(STORE_URL, text)
        for stale in ("商品页需管理员完成上架后生效", "商品页暂不可用",
                      "once published", "等待运营方回复收款方式"):
            self.assertNotIn(stale, text)

    def test_auto_delivery_is_documented(self):
        text = self._read("README.md")
        for needle in ("自动签发", "10 分钟", "订单号", "邮箱"):
            self.assertIn(needle, text)
        # 自动发码是付款主路径，人工兜底只能排在它后面
        section = text.split("## 3. 购买流程", 1)[1].split("## 4.", 1)[0]
        self.assertLess(section.index("自动收码"), section.index("人工兜底"))

    def test_store_url_matches_console_linking(self):
        ui = (PULSEWATCH / "pulsewatch" / "ui.py").read_text(encoding="utf-8")
        self.assertIn(STORE_URL, ui)
        self.assertIn(STORE_URL, self._read("README.md"))


if __name__ == "__main__":
    unittest.main()
