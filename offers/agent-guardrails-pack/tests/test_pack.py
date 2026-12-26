"""Zero-network tests for the Agent Guardrails Pack (stdlib unittest)."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
NOTIFY = ROOT / "alerts" / "notify_circuit.py"
GATE = ROOT / "HARNESS_TEMPLATE" / "scripts" / "pulse_gate.py"
INSTALLER = ROOT / "setup" / "install-agent-guardrails.sh"
RUN_WATCHDOG = ROOT / "setup" / "run-watchdog.py"
BUILD = ROOT / "build_pack_zip.py"
NOW = "2026-01-01T21:00:00+08:00"

GOOD_HANDOFF = """# 本轮交接

## 时间
2026-01-01T20:58:00+08:00

## 本轮目标
给 fmt 命令补一个失败用例并让测试通过

## 结果
done — 新增 1 个测试且全套通过

## 验证证据
python3 -m unittest tests.test_fmt -> Ran 3 tests OK, exit 0

## 产物
src/fmt.py, tests/test_fmt.py

## 下一步
把 fmt 的退出码说明补进 README
"""


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs)


class _Response:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self, _limit: int = -1) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class SelftestAndVendorTests(unittest.TestCase):
    def test_selftest_passes(self):
        proc = run([PY, str(ROOT / "selftest.py")])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("all checks passed", proc.stdout)

    def test_vendored_guardrails_kit_matches_upstream(self):
        upstream = ROOT.parent.parent / "guardrails-kit"
        if not upstream.is_dir():
            self.skipTest("upstream guardrails-kit checkout not present (zip distribution)")
        files = [
            "budget_watchdog.py",
            "socket_broker_template.py",
            "pulsewatch_deadman.py",
            "systemd/agent-watchdog.service",
            "systemd/agent-broker.service",
            "systemd/agent-deadman.service",
            "systemd/agent-deadman.timer",
        ]
        for rel in files:
            vendored = (ROOT / "vendor/guardrails-kit" / rel).read_bytes()
            original = (upstream / rel).read_bytes()
            self.assertEqual(hashlib.sha256(vendored).hexdigest(), hashlib.sha256(original).hexdigest(), rel)


class PackZipTests(unittest.TestCase):
    def test_build_zip_is_clean_verifiable_and_deterministic(self):
        manifest = json.loads((ROOT / "PACK_MANIFEST.json").read_text(encoding="utf-8"))
        required = manifest["required_files"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            first = tmp_path / "one.zip"
            second = tmp_path / "two.zip"
            proc1 = run([PY, str(BUILD), "--output", str(first)])
            self.assertEqual(proc1.returncode, 0, proc1.stdout + proc1.stderr)
            summary1 = json.loads(proc1.stdout)
            proc2 = run([PY, str(BUILD), "--output", str(second)])
            self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
            summary2 = json.loads(proc2.stdout)

            self.assertEqual(summary1["sha256"], summary2["sha256"], "zip build must be deterministic")
            digest = hashlib.sha256(first.read_bytes()).hexdigest()
            self.assertEqual(digest, summary1["sha256"])
            sha_line = (tmp_path / "one.zip.sha256").read_text(encoding="utf-8").strip()
            self.assertEqual(sha_line, "%s  one.zip" % digest)
            self.assertEqual(summary1["version"], manifest["version"])

            with zipfile.ZipFile(first) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertTrue(names)
                for name in names:
                    parts = name.split("/")
                    self.assertEqual(parts[0], "agent-guardrails-pack", name)
                    self.assertNotIn("__pycache__", parts, name)
                    self.assertFalse(name.endswith((".pyc", ".zip", ".sha256", ".env")), name)
                    self.assertNotIn("dist", parts[:-1], name)
                for rel in required:
                    self.assertIn("agent-guardrails-pack/" + rel, names)
                sh_info = archive.getinfo("agent-guardrails-pack/setup/install-agent-guardrails.sh")
                self.assertTrue(sh_info.external_attr >> 16 & 0o111, "shell scripts keep exec bit")
                archive.extractall(tmp_path / "extracted")

            extracted = tmp_path / "extracted" / "agent-guardrails-pack"
            selftest = run([PY, str(extracted / "selftest.py")])
            self.assertEqual(selftest.returncode, 0, selftest.stdout + selftest.stderr)
            gate = run(
                [PY, str(extracted / "HARNESS_TEMPLATE/scripts/pulse_gate.py"),
                 "--state", str(extracted / "HARNESS_TEMPLATE/STATE.json"), "--now", NOW],
                cwd=str(extracted),
            )
            self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.notify = load_module("test_notify_circuit", NOTIFY)
        self.state = {
            "date": "2026-01-01",
            "baseline_cny": 36.5,
            "balance_cny": 34.1,
            "spent_cny": 2.4,
            "cap_cny": 2.0,
            "remaining_cny": 0.0,
            "circuit_open": True,
        }

    def test_render_all_platforms_and_events(self):
        feishu = self.notify.render_alert("feishu", "circuit_open", self.state)
        self.assertEqual(feishu["msg_type"], "interactive")
        self.assertEqual(feishu["card"]["header"]["template"], "red")
        self.assertIn("2.40", json.dumps(feishu, ensure_ascii=False))
        dingtalk = self.notify.render_alert("dingtalk", "circuit_open", self.state)
        self.assertEqual(dingtalk["msgtype"], "markdown")
        self.assertIn("2.40", dingtalk["markdown"]["text"])
        self.assertIn("2.00", dingtalk["markdown"]["text"])
        wecom = self.notify.render_alert("wecom", "budget_error", self.state)
        self.assertEqual(wecom["msgtype"], "markdown")
        self.assertIn("budget_error", wecom["markdown"]["content"])
        stale = self.notify.render_alert("wecom", "watchdog_stale", {}, state_error="state_missing")
        self.assertIn("state_missing", stale["markdown"]["content"])
        recovered = self.notify.render_alert("feishu", "recovered", dict(self.state, circuit_open=False))
        self.assertEqual(recovered["card"]["header"]["template"], "green")
        for payload in (feishu, dingtalk, wecom, stale, recovered):
            self.assertNotIn("{{", json.dumps(payload, ensure_ascii=False))

    def test_webhook_allowlist_masking_and_env_file_permissions(self):
        good = {
            "feishu": "https://open.feishu.cn/open-apis/bot/v2/hook/" + "a" * 16,
            "dingtalk": "https://oapi.dingtalk.com/robot/send?access_token=" + "b" * 16,
            "wecom": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=" + "c" * 16,
        }
        for platform, url in good.items():
            self.assertEqual(self.notify.validate_webhook_url(platform, url), url)
            masked = self.notify.mask_webhook_url(url)
            self.assertNotIn("a" * 16, masked)
            self.assertNotIn("b" * 16, masked)
            self.assertNotIn("c" * 16, masked)
            self.assertTrue(masked.endswith("/***"))
        bad_urls = [
            "http://open.feishu.cn/open-apis/bot/v2/hook/" + "a" * 16,
            "https://open.feishu.cn:8443/open-apis/bot/v2/hook/" + "a" * 16,
            "https://open.feishu.cn.evil.example/open-apis/bot/v2/hook/" + "a" * 16,
            "https://user:pass@open.feishu.cn/open-apis/bot/v2/hook/" + "a" * 16,
            "https://evil.example/open-apis/bot/v2/hook/" + "a" * 16,
            "https://open.feishu.cn/",
            "",
        ]
        for url in bad_urls:
            with self.assertRaises(ValueError, msg=url):
                self.notify.validate_webhook_url("feishu", url)
        with self.assertRaises(ValueError):
            self.notify.validate_webhook_url("wecom", good["feishu"])
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "alerts.env"
            env_file.write_text("ALERT_PLATFORM=feishu\nFEISHU_WEBHOOK_URL=%s\n" % good["feishu"], encoding="utf-8")
            os.chmod(env_file, 0o644)
            with self.assertRaises(ValueError):
                self.notify.load_env_file(str(env_file))
            os.chmod(env_file, 0o600)
            self.assertEqual(self.notify.load_webhook("feishu", str(env_file)), good["feishu"])
            self.assertEqual(self.notify.mask_webhook_url(good["feishu"]), "https://open.feishu.cn/***")

    def test_cli_dry_run_masks_webhook_and_send_handles_platform_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "state.json"
            ledger.write_text(json.dumps(self.state), encoding="utf-8")
            token = "t" * 24
            env = dict(os.environ, FEISHU_WEBHOOK_URL="https://open.feishu.cn/open-apis/bot/v2/hook/" + token)
            dry = run([PY, str(NOTIFY), "--platform", "feishu", "--state-file", str(ledger), "--dry-run"], env=env)
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            payload = json.loads(dry.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["event"], "circuit_open")
            self.assertNotIn(token, dry.stdout + dry.stderr)
            self.assertNotIn(token, json.dumps(payload))

            bare_env = {k: v for k, v in os.environ.items() if k not in ("FEISHU_WEBHOOK_URL", "ALERT_WEBHOOK_URL")}
            missing = run([PY, str(NOTIFY), "--platform", "feishu", "--state-file", str(ledger)], env=bare_env)
            self.assertEqual(missing.returncode, 2)
            self.assertIn("not configured", missing.stderr)

            seen = []

            def opener_ok(request, timeout=None):
                seen.append(request)
                return _Response(b'{"code": 0, "msg": "success"}')

            with unittest.mock.patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": env["FEISHU_WEBHOOK_URL"], "ALERT_PLATFORM": "feishu"}):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    ok_code = self.notify.main(
                        ["--platform", "feishu", "--state-file", str(ledger)], opener=opener_ok, now=1767272400
                    )
            self.assertEqual(ok_code, 0, out.getvalue())
            self.assertEqual(len(seen), 1)
            self.assertEqual(seen[0].full_url, "https://open.feishu.cn/open-apis/bot/v2/hook/" + token)
            body = json.loads(seen[0].data.decode("utf-8"))
            self.assertEqual(body["msg_type"], "interactive")
            self.assertIn("https://open.feishu.cn/***", out.getvalue())
            self.assertNotIn(token, out.getvalue())

            def opener_reject(request, timeout=None):
                return _Response(b'{"code": 19021, "msg": "sign match fail"}')

            with unittest.mock.patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": env["FEISHU_WEBHOOK_URL"]}):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rejected = self.notify.main(
                        ["--platform", "feishu", "--state-file", str(ledger)], opener=opener_reject, now=1767272400
                    )
            self.assertEqual(rejected, 1, out.getvalue())
            self.assertIn('"ok": false', out.getvalue())
            self.assertNotIn(token, out.getvalue())


class RunWatchdogTests(unittest.TestCase):
    def test_circuit_open_and_budget_error_emit_dry_run_alerts(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            seq = tmp_path / "bal_seq.py"
            seq.write_text(
                "import json, pathlib\n"
                "p = pathlib.Path(__file__).with_name('count.txt')\n"
                "n = int(p.read_text()) if p.exists() else 0\n"
                "p.write_text(str(n + 1))\n"
                "print(json.dumps({'balance_cny': 40.0 if n == 0 else 37.6}))\n",
                encoding="utf-8",
            )
            state_file = tmp_path / "state.json"
            env = {k: v for k, v in os.environ.items() if k not in ("FEISHU_WEBHOOK_URL", "DINGTALK_WEBHOOK_URL", "WECOM_WEBHOOK_URL")}
            proc = run(
                [PY, str(RUN_WATCHDOG), "--state-file", str(state_file), "--dry-run-alerts", "--",
                 "--cap-cny", "2.0", "--interval", "0.05", "--provider", "command",
                 "--balance-cmd", "%s %s" % (PY, seq), "--", "/bin/sleep", "30"],
                env=env,
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertIn('"status": "circuit_open"', proc.stdout)
            self.assertIn('"event": "alert"', proc.stdout)
            self.assertIn('"alert_event": "circuit_open"', proc.stdout)
            self.assertIn("2.40", proc.stdout)
            self.assertIn("red", proc.stdout)

            bad = tmp_path / "bal_bad.py"
            bad.write_text("import sys\nprint('not-json')\nsys.exit(0)\n", encoding="utf-8")
            state2 = tmp_path / "state2.json"
            proc2 = run(
                [PY, str(RUN_WATCHDOG), "--state-file", str(state2), "--dry-run-alerts", "--",
                 "--cap-cny", "2.0", "--interval", "0.05", "--provider", "command",
                 "--balance-cmd", "%s %s" % (PY, bad), "--", "/bin/sleep", "30"],
                env=env,
            )
            self.assertEqual(proc2.returncode, 2, proc2.stdout + proc2.stderr)
            self.assertIn('"alert_event": "budget_error"', proc2.stdout)
            self.assertIn('"status": "budget_error"', proc2.stdout)


class InstallerTests(unittest.TestCase):
    def test_dry_run_writes_nothing_and_staged_install_renders_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            dry = run(["bash", str(INSTALLER), "--dry-run", "--destdir", str(stage),
                       "--agent-cmd", "/usr/local/bin/agent-runner", "--cap-cny", "2.0", "--interval", "60"])
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            self.assertIn("[dry-run]", dry.stdout)
            self.assertFalse(stage.exists(), "dry-run must not create files")

            staged = run(["bash", str(INSTALLER), "--destdir", str(stage),
                          "--user", "agent", "--group", "agent",
                          "--agent-cmd", "/usr/local/bin/agent-runner --mode pulse",
                          "--cap-cny", "2.0", "--interval", "60"])
            self.assertEqual(staged.returncode, 0, staged.stdout + staged.stderr)

            etc = stage / "etc/agent-guardrails"
            for name in ("watchdog.env", "alerts.env", "ping.env"):
                env_file = etc / name
                self.assertTrue(env_file.is_file(), name)
                self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600, name)
            self.assertEqual(stat.S_IMODE((stage / "var/lib/agent-guardrails").stat().st_mode), 0o750)

            unit = (stage / "etc/systemd/system/agent-watchdog.service").read_text(encoding="utf-8")
            for needle in (
                "User=agent", "Group=agent", "EnvironmentFile=/etc/agent-guardrails/watchdog.env",
                "ExecStart=/usr/bin/python3 /usr/local/lib/agent-guardrails/setup/run-watchdog.py",
                "--state-file /var/lib/agent-guardrails/state.json",
                "--alert-env-file /etc/agent-guardrails/alerts.env",
                "--cap-cny 2.0 --interval 60 --provider deepseek -- /usr/local/bin/agent-runner --mode pulse",
                "NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes",
                "ReadWritePaths=/var/lib/agent-guardrails", "CapabilityBoundingSet=", "MemoryMax=", "CPUQuota=",
            ):
                self.assertIn(needle, unit)
            self.assertNotIn("__", unit.replace("__pycache__", ""))
            deadman = (stage / "etc/systemd/system/agent-deadman.service").read_text(encoding="utf-8")
            self.assertIn("SuccessExitStatus=0 4", deadman)
            self.assertIn("ReadOnlyPaths=/var/lib/agent-guardrails", deadman)
            broker = (stage / "etc/systemd/system/agent-broker.service").read_text(encoding="utf-8")
            self.assertIn("RestrictAddressFamilies=AF_UNIX", broker)
            self.assertIn("RuntimeDirectory=agent-broker", broker)
            self.assertIn("OnUnitActiveSec=120s", (stage / "etc/systemd/system/agent-deadman.timer").read_text(encoding="utf-8"))

            lib = stage / "usr/local/lib/agent-guardrails"
            for rel in ("alerts/notify_circuit.py", "alerts/templates/feishu_card.json",
                        "vendor/guardrails-kit/budget_watchdog.py", "setup/run-watchdog.py",
                        "manual/playbook-0.45-cny-agent.zh.md", "HARNESS_TEMPLATE/scripts/pulse_gate.py"):
                self.assertTrue((lib / rel).is_file(), rel)
            self.assertEqual(list(lib.rglob("__pycache__")), [])
            for name in ("budget_watchdog.py", "socket_broker_template.py", "pulsewatch_deadman.py",
                         "notify_circuit.py", "run-watchdog.py"):
                self.assertTrue((stage / "usr/local/bin" / name).is_file(), name)

            # Idempotent: existing 0600 env files are never overwritten.
            env_file = etc / "watchdog.env"
            env_file.write_text("DEEPSEEK_API_KEY=dummy-placeholder-value\n", encoding="utf-8")
            os.chmod(env_file, 0o600)
            again = run(["bash", str(INSTALLER), "--destdir", str(stage), "--agent-cmd", "/usr/local/bin/agent-runner"])
            self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
            self.assertEqual(env_file.read_text(encoding="utf-8"), "DEEPSEEK_API_KEY=dummy-placeholder-value\n")
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)

    def test_installer_rejects_injection_and_bad_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = str(Path(tmp) / "stage")
            for extra in (
                ["--agent-cmd", "agent; rm -rf /"],
                ["--agent-cmd", "/bin/agent && curl http://evil.example"],
                ["--cap-cny", "0"],
                ["--cap-cny", "abc"],
                ["--interval", "0"],
                ["--destdir", stage, "--agent-cmd", "/bin/true", "--lib-dir", "relative/path"],
            ):
                proc = run(["bash", str(INSTALLER)] + extra)
                self.assertNotEqual(proc.returncode, 0, extra)
                self.assertIn("ERROR", proc.stderr, extra)
            self.assertFalse(Path(stage).exists())


class PulseGateTests(unittest.TestCase):
    def _gate(self, *args):
        proc = run([PY, str(GATE), *args])
        return proc.returncode, json.loads(proc.stdout)

    def _copy_state(self, tmp: Path, mutate=None, name: str = "state.json") -> Path:
        state = json.loads((ROOT / "HARNESS_TEMPLATE/STATE.json").read_text(encoding="utf-8"))
        if mutate:
            mutate(state)
        path = tmp / name
        path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        return path

    def test_exit_codes_budget_frequency_and_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            state = self._copy_state(tmp_path)
            code, body = self._gate("--state", str(state), "--now", NOW)
            self.assertEqual(code, 0)
            self.assertEqual(body["decision"], "allow")

            warn_ledger = tmp_path / "warn.json"
            warn_ledger.write_text(json.dumps({"date": "2026-01-01", "spent_cny": 1.7, "cap_cny": 2.0, "circuit_open": False}), encoding="utf-8")
            code, body = self._gate("--state", str(state), "--ledger", str(warn_ledger), "--now", NOW)
            self.assertEqual(code, 0)
            self.assertTrue(any(item.startswith("budget_warn") for item in body["warnings"]))

            open_ledger = tmp_path / "open.json"
            open_ledger.write_text(json.dumps({"date": "2026-01-01", "spent_cny": 2.4, "cap_cny": 2.0, "circuit_open": True}), encoding="utf-8")
            code, body = self._gate("--state", str(state), "--ledger", str(open_ledger), "--now", NOW)
            self.assertEqual(code, 3)
            self.assertEqual(body["code"], "budget_circuit_open")

            code, body = self._gate("--state", str(state), "--ledger", str(tmp_path / "missing.json"), "--now", NOW)
            self.assertEqual(code, 2)
            self.assertEqual(body["code"], "ledger_unreadable")

            for index, (mutate, expected) in enumerate((
                (lambda s: s["daily"].update(rounds=24), "max_rounds_reached"),
                (lambda s: s["daily"].update(no_progress_rounds=2), "no_progress_circuit_open"),
                (lambda s: s["daily"].update(steps_in_round=31), "max_steps_per_round_exceeded"),
            )):
                bad_state = self._copy_state(tmp_path, mutate, name="bad-state-%d.json" % index)
                code, body = self._gate("--state", str(bad_state), "--now", NOW)
                self.assertEqual(code, 4, expected)
                self.assertEqual(body["code"], expected)

            # Counters on a previous day are treated as a fresh day.
            next_day = self._copy_state(tmp_path, lambda s: s["daily"].update(rounds=99, no_progress_rounds=9), name="next.json")
            code, body = self._gate("--state", str(next_day), "--now", "2026-01-02T09:00:00+08:00")
            self.assertEqual(code, 0, body)

            bad_json = tmp_path / "bad.json"
            bad_json.write_text("{not json", encoding="utf-8")
            code, body = self._gate("--state", str(bad_json), "--now", NOW)
            self.assertEqual(code, 2)
            self.assertEqual(body["code"], "state_unreadable")

            handoff = tmp_path / "HANDOFF.md"
            handoff.write_text(GOOD_HANDOFF, encoding="utf-8")
            code, body = self._gate("--state", str(state), "--handoff", str(handoff), "--require-handoff", "--now", NOW)
            self.assertEqual(code, 0, body)
            self.assertEqual(body["handoff"]["status"], "done")

            incomplete = tmp_path / "HANDOFF-bad.md"
            incomplete.write_text(GOOD_HANDOFF.replace("## 验证证据\npython3 -m unittest tests.test_fmt -> Ran 3 tests OK, exit 0\n", "## 验证证据\n\n"), encoding="utf-8")
            code, body = self._gate("--state", str(state), "--handoff", str(incomplete), "--now", NOW)
            self.assertEqual(code, 5)
            self.assertEqual(body["code"], "handoff_incomplete")

            template = ROOT / "HARNESS_TEMPLATE/HANDOFF.md"
            code, body = self._gate("--state", str(state), "--handoff", str(template), "--now", NOW)
            self.assertEqual(code, 5)
            self.assertEqual(body["code"], "handoff_invalid_status")

            secret = tmp_path / "HANDOFF-secret.md"
            fake_token = "ghp_" + "A" * 24
            secret.write_text(GOOD_HANDOFF + "\n备注: " + fake_token + "\n", encoding="utf-8")
            code, body = self._gate("--state", str(state), "--handoff", str(secret), "--now", NOW)
            self.assertEqual(code, 5)
            self.assertEqual(body["code"], "handoff_contains_secret")


class EntryDocumentationTests(unittest.TestCase):
    def test_guardrails_kit_readme_links_the_pack_with_tree_and_preview(self):
        readme = ROOT.parent.parent / "guardrails-kit" / "README.md"
        if not readme.is_file():
            self.skipTest("upstream guardrails-kit checkout not present (zip distribution)")
        text = readme.read_text(encoding="utf-8")
        head = "\n".join(text.splitlines()[:60])
        for needle in ("¥9.9", "¥49", "agent-guardrails-pack", "试读预览", "目录树", "激活码"):
            self.assertIn(needle, head, needle)
        self.assertTrue((ROOT / "manual/preview-1page.zh.md").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
