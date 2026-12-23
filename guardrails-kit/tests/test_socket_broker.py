import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

import socket_broker_template as sb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "socket_broker_template.py")


class FakeCompleted:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class PolicyTests(unittest.TestCase):
    def make_policy(self):
        return sb.BrokerPolicy(actions=[sb.Action("ping", sb._action_ping)], allowed_uids=[1000])

    def test_dispatch_ping_allowed(self):
        reply = self.make_policy().dispatch({"action": "ping"}, 1000)
        self.assertTrue(reply["ok"])
        self.assertTrue(reply["result"]["pong"])

    def test_unauthorized_uid_fails_closed(self):
        reply = self.make_policy().dispatch({"action": "ping"}, 4242)
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "unauthorized")

    def test_unknown_action_and_fields(self):
        policy = self.make_policy()
        self.assertEqual(policy.dispatch({"action": "nope"}, 1000)["error"]["code"], "unknown_action")
        self.assertEqual(policy.dispatch({"action": "ping", "extra": 1}, 1000)["error"]["code"], "bad_request")
        self.assertEqual(policy.dispatch({"action": ""}, 1000)["error"]["code"], "bad_request")
        self.assertEqual(policy.dispatch({"action": "ping", "args": []}, 1000)["error"]["code"], "bad_request")
        self.assertEqual(policy.dispatch(["ping"], 1000)["error"]["code"], "bad_request")

    def test_ping_rejects_arguments(self):
        reply = self.make_policy().dispatch({"action": "ping", "args": {"x": 1}}, 1000)
        self.assertEqual(reply["error"]["code"], "denied")

    def test_bad_json_and_oversize(self):
        policy = self.make_policy()
        self.assertEqual(policy.handle_raw(b"{not json", 1000)["error"]["code"], "bad_request")
        self.assertEqual(policy.handle_raw(b"x" * (sb.MAX_REQUEST_BYTES + 1), 1000)["error"]["code"], "bad_request")

    def test_handler_exception_is_redacted(self):
        def boom(args):
            raise RuntimeError("secret internal detail")

        policy = sb.BrokerPolicy(actions=[sb.Action("boom", boom)], allowed_uids=[1000])
        reply = policy.dispatch({"action": "boom"}, 1000)
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"], {"code": "handler_failed", "message": "handler error"})
        self.assertNotIn("secret internal detail", json.dumps(reply))

    def test_registration_validates_names(self):
        policy = self.make_policy()
        with self.assertRaises(ValueError):
            policy.register(sb.Action("bad name; rm", sb._action_ping))

    def test_disk_usage_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            action = sb.make_disk_usage_action([tmp])
            ok = action.handler({"path": tmp})
            self.assertGreater(ok["total_bytes"], 0)
            with self.assertRaises(sb.ActionDenied):
                action.handler({"path": os.path.join(tmp, "..", "etc")})
            with self.assertRaises(sb.ActionDenied):
                action.handler({"path": "/etc"})
            with self.assertRaises(sb.ActionDenied):
                action.handler({"path": 123})

    def test_service_restart_allowlist_without_shell(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))
            return FakeCompleted(0)

        action = sb.make_service_restart_action(["backup.service"], runner=runner)
        self.assertEqual(action.handler({"service": "backup.service"}), {"service": "backup.service", "restarted": True})
        self.assertEqual(calls[0][0], ["systemctl", "restart", "backup.service"])
        self.assertFalse(calls[0][1].get("shell", False))
        for bad in ("backup.service; id", "ssh.service", "", None):
            with self.assertRaises(sb.ActionDenied):
                action.handler({"service": bad})
        failing = sb.make_service_restart_action(["backup.service"], runner=lambda argv, **kw: FakeCompleted(5))
        with self.assertRaises(sb.HandlerFailed):
            failing.handler({"service": "backup.service"})
        with self.assertRaises(ValueError):
            sb.make_service_restart_action(["bad name"])


class SocketTests(unittest.TestCase):
    def test_end_to_end_with_peercred(self):
        uid = os.getuid()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "broker.sock")
            policy = sb.build_default_policy([uid], allowed_roots=[tmp])
            server = sb.BrokerServer(path, policy)
            server.bind()
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o660)
            server.start_background()
            try:
                reply = sb.broker_request(path, "ping")
                self.assertTrue(reply["ok"], reply)
                denied = sb.broker_request(path, "rm_rf", {})
                self.assertEqual(denied["error"]["code"], "unknown_action")
                disk = sb.broker_request(path, "disk_usage", {"path": tmp})
                self.assertTrue(disk["ok"], disk)
            finally:
                server.stop()
            self.assertFalse(os.path.exists(path))

    def test_socket_rejects_other_uid(self):
        uid = os.getuid()
        other = uid + 1
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "broker.sock")
            policy = sb.build_default_policy([other], allowed_roots=[tmp])
            server = sb.BrokerServer(path, policy)
            server.bind()
            server.start_background()
            try:
                reply = sb.broker_request(path, "ping")
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["error"]["code"], "unauthorized")
            finally:
                server.stop()

    def test_cli_call_and_serve(self):
        uid = os.getuid()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "broker.sock")
            serve = subprocess.Popen(
                [sys.executable, SCRIPT, "serve", "--socket", path, "--allow-uid", str(uid), "--allow-root", tmp],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            try:
                for _ in range(100):
                    if os.path.exists(path):
                        break
                    import time

                    time.sleep(0.02)
                done = subprocess.run(
                    [sys.executable, SCRIPT, "call", "--socket", path, "--action", "ping"],
                    capture_output=True, text=True, timeout=10, check=False,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn('"pong": true', done.stdout)
                bad = subprocess.run(
                    [sys.executable, SCRIPT, "call", "--socket", path, "--action", "restart_service", "--args", '{"service":"sshd"}'],
                    capture_output=True, text=True, timeout=10, check=False,
                )
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn("unknown_action", bad.stdout)
            finally:
                serve.terminate()
                serve.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
