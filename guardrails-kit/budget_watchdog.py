#!/usr/bin/env python3
"""Non-LLM budget watchdog for unattended AI agent runs.

The watchdog never calls an LLM. It polls an account balance on a fixed
interval, converts it into "spend since today's baseline", opens a circuit
breaker once the daily cap is reached, and SIGKILLs the supervised child's
whole process group so no helper process can keep spending.

Design notes
------------
* Balance providers are pluggable: built-in DeepSeek (stdlib urllib) or any
  command that prints JSON such as ``{"balance_cny": 36.54}``.
* The daily baseline follows the balance-difference method. A top-up is
  detected when the balance rises; the baseline is shifted so that already
  recorded spend is preserved and only new spend counts against the cap.
* State is written atomically (0600) so a crash mid-write never corrupts the
  ledger. API keys are read from environment variables and never written to
  state, logs or stdout.
* Exit codes: 0 ok, 2 configuration/input error, 3 circuit open (killed or
  currently over budget).

Run ``python3 budget_watchdog.py --help`` for CLI usage.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

__version__ = "0.1.0"

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_CIRCUIT_OPEN = 3

DEFAULT_CAP_CNY = 2.0
DEFAULT_INTERVAL_S = 60.0
DEEPSEEK_BALANCE_URL = "https://api.deepseek.com/user/balance"
DEFAULT_DEEPSEEK_ENV = "DEEPSEEK_API_KEY"


class BalanceError(RuntimeError):
    """Raised when a balance sample cannot be obtained or parsed."""


@dataclass(frozen=True)
class BalanceSample:
    balance_cny: float
    source: str = "unknown"


def _now_iso(ts: Optional[float] = None) -> str:
    moment = _dt.datetime.now().astimezone() if ts is None else _dt.datetime.fromtimestamp(ts).astimezone()
    return moment.isoformat(timespec="seconds")


def _today(ts: Optional[float] = None) -> str:
    moment = _dt.datetime.now() if ts is None else _dt.datetime.fromtimestamp(ts)
    return moment.strftime("%Y-%m-%d")


def redact_url(url: str) -> str:
    """Keep only scheme/host/path prefix; drop userinfo, query and fragment."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    host = parsed.hostname or "<host>"
    if parsed.port:
        host = "%s:%d" % (host, parsed.port)
    path = parsed.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return "%s://%s%s" % (parsed.scheme or "https", host, path)



def parse_balance_payload(payload: Any) -> float:
    """Extract a CNY balance from common JSON shapes.

    Supported shapes::

        {"balance_cny": 36.54}
        {"balance": "36.54"}
        {"total_balance": "36.54"}
        {"balance_infos": [{"currency": "CNY", "total_balance": "36.54"}]}

    DeepSeek returns the last shape. Non-CNY entries are ignored when a CNY
    entry exists; otherwise the first entry is used.
    """
    if not isinstance(payload, dict):
        raise BalanceError("balance payload must be a JSON object")

    infos = payload.get("balance_infos")
    if isinstance(infos, list) and infos:
        chosen = None
        for item in infos:
            if isinstance(item, dict) and str(item.get("currency", "")).upper() == "CNY":
                chosen = item
                break
        if chosen is None:
            chosen = infos[0]
        if not isinstance(chosen, dict):
            raise BalanceError("balance_infos entry is not an object")
        for key in ("total_balance", "balance", "available_balance"):
            if key in chosen:
                return _to_float(chosen[key])

    for key in ("balance_cny", "total_balance", "balance", "available_balance"):
        if key in payload:
            return _to_float(payload[key])

    raise BalanceError("balance payload has no recognised balance field")


def _to_float(value: Any) -> float:
    try:
        result = float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise BalanceError("balance is not a number") from exc
    if result != result or result in (float("inf"), float("-inf")):
        raise BalanceError("balance is not finite")
    return result


class DeepSeekBalanceProvider:
    """Fetch the CNY balance from DeepSeek's read-only balance endpoint."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        env_var: str = DEFAULT_DEEPSEEK_ENV,
        url: str = DEEPSEEK_BALANCE_URL,
        timeout: float = 10.0,
    ) -> None:
        self._api_key = api_key
        self.env_var = env_var
        self.url = url
        self.timeout = timeout

    def _key(self) -> str:
        key = self._api_key if self._api_key is not None else os.environ.get(self.env_var, "")
        if not key.strip():
            raise BalanceError("environment variable %s is empty" % self.env_var)
        return key.strip()

    def fetch(self) -> BalanceSample:
        request = urllib.request.Request(
            self.url,
            headers={
                "Authorization": "Bearer " + self._key(),
                "Accept": "application/json",
                "User-Agent": "guardrails-kit/%s" % __version__,
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read(65536)
        except Exception as exc:  # noqa: BLE001 - surface a redacted error
            raise BalanceError("balance request failed: %s" % type(exc).__name__) from exc
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BalanceError("balance response is not valid JSON") from exc
        return BalanceSample(parse_balance_payload(payload), source="deepseek")


class CommandBalanceProvider:
    """Run a local command that prints a JSON balance object on stdout."""

    def __init__(self, command: str | Sequence[str], timeout: float = 10.0) -> None:
        self.args = shlex.split(command) if isinstance(command, str) else list(command)
        if not self.args:
            raise ValueError("balance command is empty")
        self.timeout = timeout

    def fetch(self) -> BalanceSample:
        try:
            completed = subprocess.run(
                self.args,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise BalanceError("balance command failed: %s" % type(exc).__name__) from exc
        if completed.returncode != 0:
            raise BalanceError("balance command exited %d" % completed.returncode)
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        if not lines:
            raise BalanceError("balance command printed nothing")
        try:
            payload = json.loads(lines[-1])
        except json.JSONDecodeError as exc:
            raise BalanceError("balance command output is not valid JSON") from exc
        return BalanceSample(parse_balance_payload(payload), source="command")


def compute_ledger(
    previous: Optional[Dict[str, Any]],
    balance_cny: float,
    today: str,
    cap_cny: float,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Return a new ledger state using the balance-difference method."""
    balance = round(float(balance_cny), 6)
    cap = round(float(cap_cny), 6)
    if cap <= 0:
        raise ValueError("cap_cny must be positive")

    prev = previous if isinstance(previous, dict) else {}
    same_day = prev.get("date") == today and isinstance(prev.get("baseline_cny"), (int, float))

    if same_day:
        baseline = float(prev["baseline_cny"])
        previous_spent = max(0.0, float(prev.get("spent_cny", 0.0)))
        if balance > baseline:
            # Top-up detected: shift the baseline so already recorded spend
            # is preserved (spent = baseline - balance) and only future spend
            # counts against the cap.
            baseline = balance + previous_spent
    else:
        baseline = balance

    spent = max(0.0, round(baseline - balance, 6))
    circuit_open = spent >= cap - 1e-9
    state = {
        "date": today,
        "baseline_cny": round(baseline, 6),
        "balance_cny": balance,
        "spent_cny": spent,
        "cap_cny": cap,
        "remaining_cny": round(max(0.0, cap - spent), 6),
        "circuit_open": bool(circuit_open),
        "updated_ts": time.time() if now_ts is None else float(now_ts),
        "updated_at": _now_iso(now_ts),
        "polls": int(prev.get("polls", 0)) + 1 if same_day else 1,
    }
    return state


def write_state_atomic(path: str, state: Dict[str, Any]) -> None:
    """Write JSON state with 0600 permissions using replace-on-rename."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".budget-", suffix=".tmp", dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


class BudgetWatchdog:
    """Poll a balance provider and persist a daily-cap ledger."""

    def __init__(
        self,
        state_file: str,
        provider: Any,
        cap_cny: float = DEFAULT_CAP_CNY,
        clock: Callable[[], float] = time.time,
        today_fn: Optional[Callable[[float], str]] = None,
    ) -> None:
        self.state_file = state_file
        self.provider = provider
        self.cap_cny = float(cap_cny)
        self.clock = clock
        self.today_fn = today_fn or _today

    def load_state(self) -> Optional[Dict[str, Any]]:
        try:
            with open(self.state_file, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return None
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def poll(self) -> Dict[str, Any]:
        sample = self.provider.fetch()
        now = self.clock()
        state = compute_ledger(
            self.load_state(),
            sample.balance_cny,
            self.today_fn(now),
            self.cap_cny,
            now_ts=now,
        )
        state["source"] = sample.source
        write_state_atomic(self.state_file, state)
        return state


def kill_process_group(child: subprocess.Popen, sig: int = signal.SIGKILL) -> bool:
    """Send *sig* to the child's process group; return True if signalled."""
    if child.poll() is not None:
        return False
    try:
        os.killpg(child.pid, sig)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        try:
            child.kill()
            return True
        except OSError:
            return False


def run_supervised(
    child_cmd: Sequence[str],
    watchdog: BudgetWatchdog,
    interval_s: float = DEFAULT_INTERVAL_S,
    max_polls: Optional[int] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    kill_signal: int = signal.SIGKILL,
    poll_immediately: bool = True,
    on_poll: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Tuple[int, Optional[int], Optional[Dict[str, Any]]]:
    """Run *child_cmd* in its own process group and stop it once over cap.

    Returns ``(status, child_returncode, last_state)`` where status is one of
    ``"child_exited"``, ``"circuit_open"``, ``"budget_error"``, ``"max_polls"``.
    """
    if not child_cmd:
        raise ValueError("child command is empty")
    if interval_s <= 0:
        raise ValueError("interval_s must be positive")

    child = subprocess.Popen(list(child_cmd), start_new_session=True)
    last_state: Optional[Dict[str, Any]] = None
    polls = 0
    try:
        while True:
            if poll_immediately or polls > 0:
                polls += 1
                try:
                    last_state = watchdog.poll()
                except BalanceError as exc:
                    kill_process_group(child, kill_signal)
                    child.wait(timeout=10)
                    return "budget_error", child.returncode, last_state
                if on_poll is not None:
                    on_poll(last_state)
                if last_state.get("circuit_open"):
                    kill_process_group(child, kill_signal)
                    child.wait(timeout=10)
                    return "circuit_open", child.returncode, last_state
                if max_polls is not None and polls >= max_polls:
                    kill_process_group(child, kill_signal)
                    child.wait(timeout=10)
                    return "max_polls", child.returncode, last_state
            returncode = child.poll()
            if returncode is not None:
                return "child_exited", returncode, last_state
            sleep_fn(interval_s)
    finally:
        if child.poll() is None:
            kill_process_group(child, kill_signal)
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass


def _build_provider(args: argparse.Namespace) -> Any:
    if args.provider == "deepseek":
        return DeepSeekBalanceProvider(env_var=args.api_key_env, timeout=args.timeout)
    if args.provider == "command":
        if not args.balance_cmd:
            raise SystemExit("--balance-cmd is required with --provider command")
        return CommandBalanceProvider(args.balance_cmd, timeout=args.timeout)
    raise SystemExit("unknown provider: %s" % args.provider)


def _common_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--state-file", required=True, help="path to the JSON ledger")
    parser.add_argument("--cap-cny", type=float, default=DEFAULT_CAP_CNY, help="daily hard cap (default 2.0)")
    parser.add_argument(
        "--provider",
        choices=("deepseek", "command"),
        default="deepseek",
        help="balance source (default: deepseek)",
    )
    parser.add_argument("--balance-cmd", help="command printing a JSON balance object (provider=command)")
    parser.add_argument(
        "--api-key-env",
        default=DEFAULT_DEEPSEEK_ENV,
        help="environment variable holding the DeepSeek API key",
    )
    parser.add_argument("--timeout", type=float, default=10.0, help="network/command timeout in seconds")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="budget_watchdog.py",
        description="Non-LLM balance poller + daily hard budget circuit breaker.",
    )
    parser.add_argument("--version", action="version", version="guardrails-kit " + __version__)
    sub = parser.add_subparsers(dest="command_name", required=True)

    poll = sub.add_parser("poll", help="poll once, update state and exit 3 if over cap")
    _common_parser(poll)

    sup = sub.add_parser("supervise", help="run a child in its own process group and kill it on breach")
    _common_parser(sup)
    sup.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_S, help="poll interval in seconds")
    sup.add_argument("--max-polls", type=int, default=None, help="stop after N polls (for tests/cron)")
    sup.add_argument(
        "--no-immediate-poll",
        action="store_true",
        help="wait one interval before the first balance poll",
    )
    sup.add_argument("child", nargs=argparse.REMAINDER, help="-- command to supervise")

    check = sub.add_parser("check", help="read persisted state without network access")
    check.add_argument("--state-file", required=True)
    check.add_argument("--max-age", type=float, default=None, help="treat state older than N seconds as stale")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command_name == "check":
        try:
            with open(args.state_file, "r", encoding="utf-8") as handle:
                state = json.load(handle)
        except (OSError, json.JSONDecodeError):
            print(json.dumps({"ok": False, "reason": "state_unreadable"}), file=sys.stderr)
            return EXIT_USAGE
        stale = args.max_age is not None and (time.time() - float(state.get("updated_ts", 0))) > args.max_age
        if state.get("circuit_open"):
            print(json.dumps(state, ensure_ascii=False), file=sys.stderr)
            return EXIT_CIRCUIT_OPEN
        if stale:
            print(json.dumps({"ok": False, "reason": "state_stale"}), file=sys.stderr)
            return EXIT_USAGE
        print(json.dumps(state, ensure_ascii=False))
        return EXIT_OK

    try:
        provider = _build_provider(args)
        watchdog = BudgetWatchdog(args.state_file, provider, cap_cny=args.cap_cny)
    except (ValueError, SystemExit) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return EXIT_USAGE

    if args.command_name == "poll":
        try:
            state = watchdog.poll()
        except BalanceError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return EXIT_USAGE
        print(json.dumps(state, ensure_ascii=False))
        return EXIT_CIRCUIT_OPEN if state["circuit_open"] else EXIT_OK

    child_cmd = list(args.child)
    if child_cmd and child_cmd[0] == "--":
        child_cmd = child_cmd[1:]
    if not child_cmd:
        print("error: supervise requires a child command after --", file=sys.stderr)
        return EXIT_USAGE

    def log_poll(state: Dict[str, Any]) -> None:
        print(
            json.dumps(
                {
                    "event": "poll",
                    "date": state["date"],
                    "balance_cny": state["balance_cny"],
                    "spent_cny": state["spent_cny"],
                    "cap_cny": state["cap_cny"],
                    "circuit_open": state["circuit_open"],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

    status, returncode, last_state = run_supervised(
        child_cmd,
        watchdog,
        interval_s=args.interval,
        max_polls=args.max_polls,
        poll_immediately=not args.no_immediate_poll,
        on_poll=log_poll,
    )
    event = {"event": "finished", "status": status, "child_returncode": returncode}
    if last_state is not None:
        event["circuit_open"] = bool(last_state.get("circuit_open"))
        event["spent_cny"] = last_state.get("spent_cny")
    print(json.dumps(event, ensure_ascii=False), flush=True)
    if status == "circuit_open":
        return EXIT_CIRCUIT_OPEN
    if status == "budget_error":
        return EXIT_USAGE
    return int(returncode or 0)


if __name__ == "__main__":
    raise SystemExit(main())
