import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import budget_watchdog as bw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "budget_watchdog.py")


class FakeProvider:
    def __init__(self, values):
        self.values = list(values)
        self.calls = 0

    def fetch(self):
        value = self.values[min(self.calls, len(self.values) - 1)]
        self.calls += 1
        if isinstance(value, Exception):
            raise value
        return bw.BalanceSample(float(value), source="fake")


class ParseTests(unittest.TestCase):
    def test_deepseek_shape(self):
        payload = {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "1.00"}, {"currency": "CNY", "total_balance": "36.54"}]}
        self.assertEqual(bw.parse_balance_payload(payload), 36.54)

    def test_other_shapes(self):
        self.assertEqual(bw.parse_balance_payload({"balance_cny": 2.5}), 2.5)
        self.assertEqual(bw.parse_balance_payload({"balance": "7.25"}), 7.25)
        self.assertEqual(bw.parse_balance_payload({"balance_infos": [{"currency": "USD", "total_balance": "3"}]}), 3.0)

    def test_invalid_shapes(self):
        for payload in ([], {}, {"balance": "abc"}, {"balance": "nan"}, {"balance_infos": [1]}):
            with self.assertRaises(bw.BalanceError):
                bw.parse_balance_payload(payload)

    def test_redact_url(self):
        masked = bw.redact_url("https://hook.kogasa.xyz/ping/secret-token?x=1")
        self.assertEqual(masked, "https://hook.kogasa.xyz/ping/secret-token")
        self.assertNotIn("x=", masked)
        self.assertNotIn("user:pass", bw.redact_url("https://user:pass@example.com/ping/abc"))


class LedgerTests(unittest.TestCase):
    def test_spend_accumulates_and_opens_circuit(self):
        today = "2026-12-23"
        s1 = bw.compute_ledger(None, 10.0, today, 2.0, now_ts=100)
        self.assertEqual(s1["spent_cny"], 0.0)
        self.assertFalse(s1["circuit_open"])
        s2 = bw.compute_ledger(s1, 8.5, today, 2.0, now_ts=160)
        self.assertAlmostEqual(s2["spent_cny"], 1.5)
        self.assertFalse(s2["circuit_open"])
        s3 = bw.compute_ledger(s2, 7.9, today, 2.0, now_ts=220)
        self.assertAlmostEqual(s3["spent_cny"], 2.1)
        self.assertTrue(s3["circuit_open"])
        self.assertEqual(s3["remaining_cny"], 0.0)
        self.assertEqual(s3["polls"], 3)

    def test_topup_preserves_recorded_spend(self):
        today = "2026-12-23"
        s1 = bw.compute_ledger(None, 10.0, today, 2.0, now_ts=100)
        s2 = bw.compute_ledger(s1, 8.5, today, 2.0, now_ts=160)
        s3 = bw.compute_ledger(s2, 30.0, today, 2.0, now_ts=220)
        self.assertAlmostEqual(s3["spent_cny"], 1.5)
        self.assertFalse(s3["circuit_open"])
        s4 = bw.compute_ledger(s3, 28.0, today, 2.0, now_ts=280)
        self.assertTrue(s4["circuit_open"])

    def test_new_day_resets_baseline(self):
        s1 = bw.compute_ledger(None, 10.0, "2026-12-23", 2.0, now_ts=100)
        s2 = bw.compute_ledger(s1, 6.0, "2026-12-23", 2.0, now_ts=200)
        self.assertTrue(s2["circuit_open"])
        s3 = bw.compute_ledger(s2, 6.0, "2026-12-24", 2.0, now_ts=300)
        self.assertEqual(s3["spent_cny"], 0.0)
        self.assertFalse(s3["circuit_open"])
        self.assertEqual(s3["polls"], 1)

    def test_cap_must_be_positive(self):
        with self.assertRaises(ValueError):
            bw.compute_ledger(None, 1.0, "2026-12-23", 0, now_ts=1)

    def test_state_file_written_0600_and_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            provider = FakeProvider([10.0, 8.9])
            watchdog = bw.BudgetWatchdog(path, provider, cap_cny=1.0, clock=lambda: 1000.0, today_fn=lambda ts: "2026-12-23")
            state = watchdog.poll()
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertFalse(state["circuit_open"])
            state = watchdog.poll()
            self.assertTrue(state["circuit_open"])
            data = json.load(open(path, encoding="utf-8"))
            self.assertEqual(data["polls"], 2)
            self.assertEqual([name for name in os.listdir(tmp) if name.endswith(".tmp")], [])


class ProviderTests(unittest.TestCase):
    def test_command_provider_parses_last_json_line(self):
        code = "print('debug'); print('{\"balance_cny\": 12.34}')"
        provider = bw.CommandBalanceProvider([sys.executable, "-c", code])
        sample = provider.fetch()
        self.assertEqual(sample.balance_cny, 12.34)
        self.assertEqual(sample.source, "command")

    def test_command_provider_errors(self):
        with self.assertRaises(bw.BalanceError):
            bw.CommandBalanceProvider([sys.executable, "-c", "print('not json')"]).fetch()
        with self.assertRaises(bw.BalanceError):
            bw.CommandBalanceProvider([sys.executable, "-c", "import sys; sys.exit(4)"]).fetch()

    def test_deepseek_provider_uses_env_and_header(self):
        captured = {}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, size):
                return json.dumps({"balance_infos": [{"currency": "CNY", "total_balance": "36.54"}]}).encode()

        def fake_urlopen(request, timeout):
            captured["auth"] = request.headers.get("Authorization")
            captured["url"] = request.full_url
            return Response()

        fake_key = "unit-test-" + "x" * 12
        with mock.patch.dict(os.environ, {"MY_DEEPSEEK_KEY": fake_key}, clear=False):
            provider = bw.DeepSeekBalanceProvider(env_var="MY_DEEPSEEK_KEY")
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                sample = provider.fetch()
        self.assertEqual(sample.balance_cny, 36.54)
        self.assertEqual(captured["auth"], "Bearer " + fake_key)
        self.assertEqual(captured["url"], bw.DEEPSEEK_BALANCE_URL)

    def test_deepseek_provider_missing_key_fails_closed(self):
        with mock.patch.dict(os.environ, {"EMPTY_KEY": ""}, clear=False):
            provider = bw.DeepSeekBalanceProvider(env_var="EMPTY_KEY")
            with self.assertRaises(bw.BalanceError):
                provider.fetch()


class SupervisorTests(unittest.TestCase):
    def test_kills_process_group_when_circuit_opens(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            provider = FakeProvider([10.0, 7.5])
            watchdog = bw.BudgetWatchdog(path, provider, cap_cny=2.0, clock=lambda: time.time(), today_fn=lambda ts: "2026-12-23")
            child = [sys.executable, "-c", "import time; time.sleep(30)"]
            started = time.time()
            status, returncode, last_state = bw.run_supervised(
                child, watchdog, interval_s=0.01, sleep_fn=time.sleep
            )
            elapsed = time.time() - started
        self.assertEqual(status, "circuit_open")
        self.assertEqual(returncode, -9)
        self.assertTrue(last_state["circuit_open"])
        self.assertLess(elapsed, 5.0)

    def test_child_exit_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            provider = FakeProvider([10.0])
            watchdog = bw.BudgetWatchdog(path, provider, cap_cny=2.0, clock=lambda: 100.0, today_fn=lambda ts: "2026-12-23")
            status, returncode, last_state = bw.run_supervised(
                [sys.executable, "-c", "raise SystemExit(7)"],
                watchdog,
                interval_s=0.01,
                max_polls=50,
                sleep_fn=lambda _: time.sleep(0.01),
            )
        self.assertIn(status, ("child_exited", "max_polls"))
        if status == "child_exited":
            self.assertEqual(returncode, 7)

    def test_budget_error_kills_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            provider = FakeProvider([bw.BalanceError("network down")])
            watchdog = bw.BudgetWatchdog(path, provider, cap_cny=2.0, clock=lambda: 100.0, today_fn=lambda ts: "2026-12-23")
            status, returncode, _ = bw.run_supervised(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                watchdog,
                interval_s=0.01,
            )
        self.assertEqual(status, "budget_error")
        self.assertEqual(returncode, -9)


class CliTests(unittest.TestCase):
    def test_poll_then_check_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state.json")
            provider = os.path.join(tmp, "balance.py")
            with open(provider, "w", encoding="utf-8") as handle:
                handle.write("import json\nprint(json.dumps({'balance_cny': 5.0}))\n")
            poll = subprocess.run(
                [sys.executable, SCRIPT, "poll", "--state-file", state, "--provider", "command",
                 "--balance-cmd", "%s %s" % (sys.executable, provider)],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(poll.returncode, 0, poll.stderr)
            self.assertIn('"spent_cny": 0.0', poll.stdout)
            check = subprocess.run(
                [sys.executable, SCRIPT, "check", "--state-file", state],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(check.returncode, 0, check.stderr)
            stale = subprocess.run(
                [sys.executable, SCRIPT, "check", "--state-file", state, "--max-age", "0"],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(stale.returncode, 2)

    def test_supervise_cli_exits_3_over_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state.json")
            counter = os.path.join(tmp, "count.txt")
            provider = os.path.join(tmp, "balance.py")
            with open(provider, "w", encoding="utf-8") as handle:
                handle.write(
                    "import json, os\n"
                    "p = %r\n"
                    "n = int(open(p).read()) if os.path.exists(p) else 0\n"
                    "open(p, 'w').write(str(n + 1))\n"
                    "print(json.dumps({'balance_cny': 10.0 if n == 0 else 7.0}))\n" % counter
                )
            cmd = [
                sys.executable, SCRIPT, "supervise",
                "--state-file", state, "--cap-cny", "2.0", "--provider", "command",
                "--balance-cmd", "%s %s" % (sys.executable, provider),
                "--interval", "0.02", "--", sys.executable, "-c", "import time; time.sleep(30)",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertIn('"status": "circuit_open"', proc.stdout)
            saved = json.load(open(state, encoding="utf-8"))
            self.assertTrue(saved["circuit_open"])

            check = subprocess.run(
                [sys.executable, SCRIPT, "check", "--state-file", state],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(check.returncode, 3)


if __name__ == "__main__":
    unittest.main()
