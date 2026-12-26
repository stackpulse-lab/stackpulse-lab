# Vendored guardrails-kit

These files are byte-identical copies of the MIT-licensed open-source
[Guardrails Kit](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit)
in the same repository:

- `budget_watchdog.py`
- `socket_broker_template.py`
- `pulsewatch_deadman.py`
- `systemd/agent-watchdog.service`
- `systemd/agent-broker.service`
- `systemd/agent-deadman.service`
- `systemd/agent-deadman.timer`

They are vendored so the paid pack zip is self-contained on a target host
without network access. `tests/test_pack.py` asserts byte-for-byte equality
with `guardrails-kit/` whenever the repository checkout is present, so any
upstream change must be re-synced in the same commit.
