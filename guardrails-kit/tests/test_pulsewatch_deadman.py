import http.server
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import pulsewatch_deadman as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "pulsewatch_deadman.py")


class FakeResponse:
    def __init__(self, status=200, body=b'{"ok": true}'):
        self.status = status
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size=-1):
        return self.body[:size] if size and size > 0 else self.body


class HelperTests(unittest.TestCase):
    def test_mask_ping_url_hides_token(self):
        token = "demo" + "0123456789abcdef" * 2
        masked = pd.mask_ping_url("https://hook.kogasa.xyz/ping/" + token)
        self.assertEqual(masked, "https://hook.kogasa.xyz/ping/***")
        self.assertNotIn(token, masked)
        self.assertEqual(pd.mask_ping_url("not a url"), "<invalid-url>")

    def test_load_ping_url_file_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ping.env")
            url = "https://example.invalid/ping/" + "demo" * 8
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(url + "\n")
            os.chmod(path, 0o644)
            with self.assertRaises(ValueError):
                pd.load_ping_url(url_file=path)
            os.chmod(path, 0o600)
            self.assertEqual(pd.load_ping_url(url_file=path), url)

    def test_load_ping_url_env_validation(self):
        with self.assertRaises(ValueError):
            pd.load_ping_url(url_file=None)
        url = "http://127.0.0.1:9999/ping/" + "demo" * 8
        with mock.patch.dict(os.environ, {"TEST_PING_URL": url}, clear=False):
            self.assertEqual(pd.load_ping_url(env_var="TEST_PING_URL"), url)
        with mock.patch.dict(os.environ, {"TEST_PING_URL": "https://example.invalid/other"}, clear=False):
            with self.assertRaises(ValueError):
                pd.load_ping_url(env_var="TEST_PING_URL")
        with mock.patch.dict(os.environ, {"TEST_PING_URL": "ftp://example.invalid/ping/x"}, clear=False):
            with self.assertRaises(ValueError):
                pd.load_ping_url(env_var="TEST_PING_URL")


class HeartbeatTests(unittest.TestCase):
    def write_state(self, tmp, state):
        path = os.path.join(tmp, "state.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        return path

    def test_fresh_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_state(tmp, {"updated_ts": 1000.0, "circuit_open": False})
            fresh = pd.evaluate_heartbeat(path, 300, now=1100.0)
            self.assertTrue(fresh["fresh"])
            self.assertEqual(fresh["age_s"], 100.0)
            stale = pd.evaluate_heartbeat(path, 300, now=1400.0)
            self.assertFalse(stale["fresh"])
            self.assertEqual(stale["reason"], "heartbeat_stale")

    def test_missing_invalid_and_skew(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pd.evaluate_heartbeat(os.path.join(tmp, "missing.json"), 300, now=100.0)
            self.assertEqual(missing["reason"], "state_missing")
            bad = self.write_state(tmp, {"no": "timestamp"})
            self.assertEqual(pd.evaluate_heartbeat(bad, 300, now=100.0)["reason"], "state_missing_timestamp")
            skewed = self.write_state(tmp, {"updated_ts": 1000.0})
            self.assertEqual(pd.evaluate_heartbeat(skewed, 300, now=10.0)["reason"], "state_clock_skew")
            broken = os.path.join(tmp, "broken.json")
            with open(broken, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            self.assertEqual(pd.evaluate_heartbeat(broken, 300, now=100.0)["reason"], "state_unreadable")

    def test_main_dry_run_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            token = "demo" + "abcdef0123456789" * 2
            state = self.write_state(tmp, {"updated_ts": time.time(), "circuit_open": False})
            env = dict(os.environ, TEST_PING_URL="https://hook.kogasa.xyz/ping/" + token)
            dry = subprocess.run(
                [sys.executable, SCRIPT, "--state-file", state, "--max-age", "300", "--env-var", "TEST_PING_URL", "--dry-run"],
                capture_output=True, text=True, env=env, timeout=10, check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            payload = json.loads(dry.stdout)
            self.assertEqual(payload["decision"], "would_ping")
            self.assertEqual(payload["url"], "https://hook.kogasa.xyz/ping/***")
            self.assertNotIn(token, dry.stdout + dry.stderr)

            stale_state = self.write_state(tmp, {"updated_ts": time.time() - 1000, "circuit_open": False})
            stale = subprocess.run(
                [sys.executable, SCRIPT, "--state-file", stale_state, "--max-age", "300", "--env-var", "TEST_PING_URL"],
                capture_output=True, text=True, env=env, timeout=10, check=False,
            )
            self.assertEqual(stale.returncode, 4)
            self.assertEqual(json.loads(stale.stdout)["decision"], "skip")
            self.assertNotIn(token, stale.stdout + stale.stderr)

            opened = self.write_state(tmp, {"updated_ts": time.time(), "circuit_open": True})
            skip = subprocess.run(
                [sys.executable, SCRIPT, "--state-file", opened, "--env-var", "TEST_PING_URL", "--dry-run", "--skip-if-circuit-open"],
                capture_output=True, text=True, env=env, timeout=10, check=False,
            )
            self.assertEqual(skip.returncode, 0)
            self.assertEqual(json.loads(skip.stdout)["decision"], "skip_circuit_open")


class NetworkTests(unittest.TestCase):
    def test_send_ping_and_main_against_local_server(self):
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                if self.path.startswith("/ping/"):
                    body = b'{"ok": true, "status": "up"}'
                    self.send_response(200)
                else:
                    body = b'{"ok": false}'
                    self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            token = "demo" + "1234567890abcdef" * 2
            url = "http://127.0.0.1:%d/ping/%s" % (port, token)
            status, body = pd.send_ping(url, timeout=3)
            self.assertEqual(status, 200)
            self.assertIn("up", body)
            self.assertEqual(seen[-1], "/ping/" + token)

            with tempfile.TemporaryDirectory() as tmp:
                state = os.path.join(tmp, "state.json")
                with open(state, "w", encoding="utf-8") as handle:
                    json.dump({"updated_ts": time.time(), "circuit_open": False}, handle)
                env = dict(os.environ, TEST_PING_URL=url)
                done = subprocess.run(
                    [sys.executable, SCRIPT, "--state-file", state, "--env-var", "TEST_PING_URL", "--timeout", "3"],
                    capture_output=True, text=True, env=env, timeout=10, check=False,
                )
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                out = json.loads(done.stdout)
                self.assertEqual(out["decision"], "pinged")
                self.assertEqual(out["http_status"], 200)
                self.assertNotIn(token, done.stdout + done.stderr)

                bad = subprocess.run(
                    [sys.executable, SCRIPT, "--state-file", state, "--env-var", "TEST_PING_URL", "--timeout", "3"],
                    capture_output=True, text=True, env=dict(os.environ, TEST_PING_URL="http://127.0.0.1:%d/other" % port),
                    timeout=10, check=False,
                )
                self.assertEqual(bad.returncode, 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
