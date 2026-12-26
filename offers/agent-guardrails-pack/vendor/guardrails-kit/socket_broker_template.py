#!/usr/bin/env python3
"""Minimal Unix-socket broker for allowlisted privileged actions.

Pattern: an autonomous agent runs as an unprivileged user. A few actions
(restarting one service, reading one directory) need more privilege. Instead
of granting sudo or running the agent as root, a tiny root-owned broker
listens on a Unix socket, authenticates the caller with ``SO_PEERCRED`` and
executes only explicitly registered actions with validated arguments.

This file is a runnable template, not a general-purpose remote shell:

* No ``shell=True`` anywhere; handlers receive validated arguments only.
* Peer credentials come from the kernel (``SO_PEERCRED``), never from JSON.
* Requests are size-limited, one JSON object per connection, socket mode 0660.
* Unknown actions, malformed arguments and unauthorised UIDs fail closed.
* Error replies never include tracebacks or filesystem paths outside the
  configured roots.

The built-in actions are deliberately harmless (``ping`` and ``disk_usage``);
``make_service_restart_action`` shows how to expose one privileged action with
an exact-name allowlist. Register your own handlers with the same care.

Run ``python3 socket_broker_template.py --help`` for CLI usage.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Optional, Sequence, Tuple

__version__ = "0.1.0"

MAX_REQUEST_BYTES = 4096
SOCKET_MODE = 0o660
DEFAULT_TIMEOUT_S = 5.0

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_DENIED = 3


class PolicyError(Exception):
    """Base error with a stable wire code."""

    code = "policy_error"


class UnauthorizedPeer(PolicyError):
    code = "unauthorized"


class BadRequest(PolicyError):
    code = "bad_request"


class UnknownAction(PolicyError):
    code = "unknown_action"


class ActionDenied(PolicyError):
    code = "denied"


class HandlerFailed(PolicyError):
    code = "handler_failed"


Handler = Callable[[Dict[str, Any]], Dict[str, Any]]


@dataclass(frozen=True)
class Action:
    name: str
    handler: Handler
    description: str = ""


class BrokerPolicy:
    """Decides who may call what, independent of the socket transport."""

    def __init__(
        self,
        actions: Iterable[Action] = (),
        allowed_uids: Iterable[int] = (),
        max_request_bytes: int = MAX_REQUEST_BYTES,
    ) -> None:
        self._actions: Dict[str, Action] = {}
        for action in actions:
            self.register(action)
        self.allowed_uids = frozenset(int(uid) for uid in allowed_uids)
        self.max_request_bytes = int(max_request_bytes)

    def register(self, action: Action) -> None:
        if not action.name or not all(ch.isalnum() or ch in "_-" for ch in action.name):
            raise ValueError("invalid action name")
        self._actions[action.name] = action

    @property
    def action_names(self) -> Tuple[str, ...]:
        return tuple(sorted(self._actions))

    def check_peer(self, peer_uid: int) -> None:
        if int(peer_uid) not in self.allowed_uids:
            raise UnauthorizedPeer("uid %d is not allowed" % int(peer_uid))

    def dispatch(self, request: Any, peer_uid: int) -> Dict[str, Any]:
        """Validate and execute a parsed request. Always returns a reply dict."""
        try:
            self.check_peer(peer_uid)
            if not isinstance(request, dict):
                raise BadRequest("request must be a JSON object")
            extra = set(request) - {"action", "args"}
            if extra:
                raise BadRequest("unknown request fields")
            name = request.get("action")
            args = request.get("args", {})
            if not isinstance(name, str) or not name:
                raise BadRequest("action must be a non-empty string")
            if args is None:
                args = {}
            if not isinstance(args, dict):
                raise BadRequest("args must be an object")
            action = self._actions.get(name)
            if action is None:
                raise UnknownAction("action is not registered")
            result = action.handler(dict(args))
            if not isinstance(result, dict):
                raise HandlerFailed("handler returned a non-object")
            return {"ok": True, "result": result}
        except PolicyError as exc:
            return {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
        except Exception:  # noqa: BLE001 - never leak tracebacks to the client
            return {"ok": False, "error": {"code": "handler_failed", "message": "handler error"}}
        finally:
            # Best-effort redaction: replies never echo the request body.
            pass

    def handle_raw(self, raw: bytes, peer_uid: int) -> Dict[str, Any]:
        if len(raw) > self.max_request_bytes:
            return {"ok": False, "error": {"code": "bad_request", "message": "request too large"}}
        try:
            request = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {"ok": False, "error": {"code": "bad_request", "message": "invalid JSON"}}
        return self.dispatch(request, peer_uid)


def peer_uid_from_socket(conn: socket.socket) -> int:
    """Return the kernel-attested UID of the Unix socket peer (Linux)."""
    creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    _pid, uid, _gid = struct.unpack("3i", creds)
    return int(uid)


class BrokerServer:
    """Unix stream socket server; one JSON request/reply per connection."""

    def __init__(
        self,
        socket_path: str,
        policy: BrokerPolicy,
        socket_mode: int = SOCKET_MODE,
        timeout: float = DEFAULT_TIMEOUT_S,
        peer_uid_fn: Callable[[socket.socket], int] = peer_uid_from_socket,
    ) -> None:
        self.socket_path = socket_path
        self.policy = policy
        self.socket_mode = socket_mode
        self.timeout = timeout
        self.peer_uid_fn = peer_uid_fn
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def bind(self) -> None:
        if os.path.exists(self.socket_path):
            os.unlink(self.socket_path)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(self.socket_path)
        os.chmod(self.socket_path, self.socket_mode)
        server.listen(16)
        server.settimeout(0.2)
        self._sock = server

    def _serve_one(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(self.timeout)
            peer_uid = self.peer_uid_fn(conn)
            chunks = []
            total = 0
            while total <= self.policy.max_request_bytes:
                chunk = conn.recv(1024)
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if b"\n" in chunk:
                    break
            raw = b"".join(chunks).split(b"\n", 1)[0]
            reply = self.policy.handle_raw(raw, peer_uid)
            conn.sendall((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
        except (OSError, PolicyError) as exc:
            code = getattr(exc, "code", "bad_request")
            try:
                payload = {"ok": False, "error": {"code": code, "message": "request failed"}}
                conn.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            except OSError:
                pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def serve_forever(self) -> None:
        if self._sock is None:
            self.bind()
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            worker = threading.Thread(target=self._serve_one, args=(conn,), daemon=True)
            worker.start()

    def start_background(self) -> threading.Thread:
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()
        return self._thread

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        try:
            if os.path.exists(self.socket_path):
                os.unlink(self.socket_path)
        except OSError:
            pass


def broker_request(
    socket_path: str,
    action: str,
    args: Optional[Dict[str, Any]] = None,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> Dict[str, Any]:
    """Client helper: send one request and return the parsed reply."""
    payload = {"action": action, "args": args or {}}
    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(socket_path)
        client.sendall(data)
        client.shutdown(socket.SHUT_WR)
        buffer = b""
        while len(buffer) < 65536:
            chunk = client.recv(4096)
            if not chunk:
                break
            buffer += chunk
            if b"\n" in chunk:
                break
    if not buffer.strip():
        raise RuntimeError("empty broker reply")
    return json.loads(buffer.split(b"\n", 1)[0].decode("utf-8"))


# ---------------------------------------------------------------------------
# Built-in safe actions and one privileged-action pattern
# ---------------------------------------------------------------------------


def _action_ping(args: Dict[str, Any]) -> Dict[str, Any]:
    if args:
        raise ActionDenied("ping takes no arguments")
    return {"pong": True, "ts": int(time.time())}


def make_disk_usage_action(allowed_roots: Sequence[str]) -> Action:
    roots = [os.path.realpath(root) for root in allowed_roots]

    def handler(args: Dict[str, Any]) -> Dict[str, Any]:
        raw_path = args.get("path", roots[0] if roots else "")
        if not isinstance(raw_path, str) or not raw_path:
            raise ActionDenied("path must be a non-empty string")
        if ".." in raw_path.split(os.sep):
            raise ActionDenied("path traversal is not allowed")
        real = os.path.realpath(raw_path)
        if not any(real == root or real.startswith(root + os.sep) for root in roots):
            raise ActionDenied("path is outside the allowed roots")
        try:
            usage = shutil.disk_usage(real)
        except OSError as exc:
            raise HandlerFailed("disk usage unavailable") from exc
        return {
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "used_percent": round(usage.used * 100.0 / usage.total, 2) if usage.total else 0.0,
        }

    return Action("disk_usage", handler, "read-only disk usage under allowed roots")


def make_service_restart_action(
    allowed_services: Sequence[str],
    systemctl: str = "systemctl",
    runner: Callable[..., Any] = subprocess.run,
) -> Action:
    """Privileged action pattern: restart an exact allowlisted service name.

    The service is never interpolated into a shell. Keep *allowed_services*
    short and explicit, and audit every change to this list.
    """
    allowed = frozenset(str(name) for name in allowed_services)
    for name in allowed:
        if not name or not all(ch.isalnum() or ch in "@_.-" for ch in name):
            raise ValueError("invalid unit name in allowlist")

    def handler(args: Dict[str, Any]) -> Dict[str, Any]:
        service = args.get("service")
        if not isinstance(service, str) or service not in allowed:
            raise ActionDenied("service is not in the allowlist")
        try:
            completed = runner(
                [systemctl, "restart", service],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HandlerFailed("restart command failed") from exc
        if completed.returncode != 0:
            raise HandlerFailed("restart exited with status %d" % completed.returncode)
        return {"service": service, "restarted": True}

    return Action("restart_service", handler, "restart one allowlisted systemd unit")


def build_default_policy(
    allowed_uids: Sequence[int],
    allowed_roots: Sequence[str] = ("/var/lib/agent",),
    allowed_services: Sequence[str] = (),
) -> BrokerPolicy:
    actions = [
        Action("ping", _action_ping, "liveness check"),
        make_disk_usage_action(allowed_roots),
    ]
    if allowed_services:
        actions.append(make_service_restart_action(allowed_services))
    return BrokerPolicy(actions=actions, allowed_uids=allowed_uids)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="socket_broker_template.py",
        description="Allowlisted privileged-action broker over a Unix socket.",
    )
    parser.add_argument("--version", action="version", version="guardrails-kit " + __version__)
    sub = parser.add_subparsers(dest="mode", required=True)

    serve = sub.add_parser("serve", help="run the broker (normally as root)")
    serve.add_argument("--socket", required=True, help="Unix socket path")
    serve.add_argument("--allow-uid", type=int, action="append", required=True, help="allowed peer UID")
    serve.add_argument("--allow-root", action="append", default=[], help="allowed filesystem root for disk_usage")
    serve.add_argument("--allow-service", action="append", default=[], help="allowlisted systemd unit to restart")
    serve.add_argument("--group", help="optional group name to chown the socket to")

    call = sub.add_parser("call", help="send one request to a running broker")
    call.add_argument("--socket", required=True)
    call.add_argument("--action", required=True)
    call.add_argument("--args", default="{}", help="JSON object of arguments")
    call.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.mode == "call":
        try:
            parsed_args = json.loads(args.args)
        except json.JSONDecodeError:
            print(json.dumps({"ok": False, "error": {"code": "bad_request", "message": "args is not JSON"}}))
            return EXIT_USAGE
        if not isinstance(parsed_args, dict):
            print(json.dumps({"ok": False, "error": {"code": "bad_request", "message": "args must be an object"}}))
            return EXIT_USAGE
        try:
            reply = broker_request(args.socket, args.action, parsed_args, timeout=args.timeout)
        except (OSError, ValueError, RuntimeError) as exc:
            print(json.dumps({"ok": False, "error": {"code": "transport_error", "message": type(exc).__name__}}))
            return EXIT_USAGE
        print(json.dumps(reply, ensure_ascii=False))
        if reply.get("ok"):
            return EXIT_OK
        return EXIT_DENIED if reply.get("error", {}).get("code") in ("unauthorized", "denied") else EXIT_USAGE

    roots = args.allow_root or ["/var/lib/agent"]
    policy = build_default_policy(args.allow_uid, roots, args.allow_service)
    server = BrokerServer(args.socket, policy)
    try:
        server.bind()
        if args.group:
            import grp

            gid = grp.getgrnam(args.group).gr_gid
            os.chown(args.socket, -1, gid)
        os.chmod(args.socket, stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IWGRP)
        print("listening on %s (uids=%s, actions=%s)" % (args.socket, sorted(policy.allowed_uids), policy.action_names), flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        return EXIT_OK
    finally:
        server.stop()
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
