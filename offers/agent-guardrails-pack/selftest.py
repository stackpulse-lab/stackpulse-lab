#!/usr/bin/env python3
"""Static self-test for the Agent Guardrails Pack (stdlib only, no network).

Checks required files, JSON validity, alert template rendering, relative
Markdown links inside the pack, shell/Python syntax, and that no real-looking
credential, production path or personal email leaked into the pack.

Run from this directory::

    python3 selftest.py
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, List, Tuple

ROOT = Path(__file__).resolve().parent

REQUIRED = [
    "README.md",
    "LICENSE",
    "PACK_MANIFEST.json",
    "build_pack_zip.py",
    "selftest.py",
    "manual/playbook-0.45-cny-agent.zh.md",
    "manual/preview-1page.zh.md",
    "setup/install-agent-guardrails.sh",
    "setup/run-watchdog.py",
    "setup/templates/agent-watchdog.service.in",
    "setup/templates/agent-deadman.service.in",
    "setup/templates/agent-deadman.timer",
    "setup/templates/agent-broker.service.in",
    "alerts/README.md",
    "alerts/notify_circuit.py",
    "alerts/templates/feishu_card.json",
    "alerts/templates/dingtalk_markdown.json",
    "alerts/templates/wecom_markdown.json",
    "HARNESS_TEMPLATE/README.md",
    "HARNESS_TEMPLATE/STATE.json",
    "HARNESS_TEMPLATE/HANDOFF.md",
    "HARNESS_TEMPLATE/PROMPT_TEMPLATE.md",
    "HARNESS_TEMPLATE/CHECKLIST.md",
    "HARNESS_TEMPLATE/config/caps.json",
    "HARNESS_TEMPLATE/scripts/pulse_gate.py",
    "vendor/guardrails-kit/VENDORED.md",
    "vendor/guardrails-kit/budget_watchdog.py",
    "vendor/guardrails-kit/socket_broker_template.py",
    "vendor/guardrails-kit/pulsewatch_deadman.py",
    "vendor/guardrails-kit/systemd/agent-watchdog.service",
    "vendor/guardrails-kit/systemd/agent-broker.service",
    "vendor/guardrails-kit/systemd/agent-deadman.service",
    "vendor/guardrails-kit/systemd/agent-deadman.timer",
    "tests/__init__.py",
    "tests/test_pack.py",
]

SKIP_PARTS = {"dist", "__pycache__", ".git"}
SUSPICIOUS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("api-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("cloud-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("feishu-webhook", re.compile(r"open\.feishu\.cn/open-apis/bot/v2/hook/[0-9A-Za-z-]{20,}")),
    ("dingtalk-webhook", re.compile(r"oapi\.dingtalk\.com/robot/send\?access_token=[0-9A-Za-z]{20,}")),
    ("wecom-webhook", re.compile(r"qyapi\.weixin\.qq\.com/cgi-bin/webhook/send\?key=[0-9A-Za-z-]{20,}")),
    ("real-path", re.compile("/" + "opt/" + "auto_biz|" + "/" + "root/|/" + "home/[a-z][a-z0-9_-]+/")),
]
EMAIL = re.compile(r"(?<![:/\w.+-])[\w.+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
ALLOWED_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "example.invalid", "users.noreply.github.com"}
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def iter_files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(ROOT).parts
        if any(part in SKIP_PARTS for part in rel_parts):
            continue
        if path.suffix in {".pyc", ".zip", ".sha256"}:
            continue
        yield path


def check_required() -> List[str]:
    errors = []
    for rel in REQUIRED:
        if not (ROOT / rel).is_file():
            errors.append("missing required file: " + rel)
    return errors


def check_json() -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    notes: List[str] = []
    manifest_path = ROOT / "PACK_MANIFEST.json"
    if not manifest_path.is_file():
        return ["PACK_MANIFEST.json is missing"], notes
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return ["PACK_MANIFEST.json invalid JSON: %s" % exc], notes
    for key in ("name", "version", "display_name", "entrypoints", "required_files"):
        if key not in manifest:
            errors.append("PACK_MANIFEST.json missing key: %s" % key)
    if manifest.get("name") != "agent-guardrails-pack":
        errors.append("PACK_MANIFEST.json name must be agent-guardrails-pack")
    listed = manifest.get("required_files")
    if isinstance(listed, list):
        if set(listed) != set(REQUIRED):
            errors.append("PACK_MANIFEST.json required_files is out of sync with selftest.py REQUIRED")
        for rel in listed:
            if not (ROOT / rel).is_file():
                errors.append("manifest required file missing: %s" % rel)
    entrypoints = manifest.get("entrypoints")
    if isinstance(entrypoints, dict):
        for name, target in entrypoints.items():
            if name == "tests":
                continue
            if not (ROOT / str(target)).exists():
                errors.append("manifest entrypoint %s points to missing path: %s" % (name, target))
    notes.append("PACK_MANIFEST.json: version %s, %d required files" % (manifest.get("version"), len(REQUIRED)))

    for rel in (
        "alerts/templates/feishu_card.json",
        "alerts/templates/dingtalk_markdown.json",
        "alerts/templates/wecom_markdown.json",
        "HARNESS_TEMPLATE/STATE.json",
        "HARNESS_TEMPLATE/config/caps.json",
    ):
        path = ROOT / rel
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append("%s invalid JSON: %s" % (rel, exc))
            continue
        if not isinstance(data, dict) or not data:
            errors.append("%s must be a non-empty JSON object" % rel)
    notes.append("alerts/HARNESS JSON files parse")
    return errors, notes


def _load_notify() -> Any:
    path = ROOT / "alerts" / "notify_circuit.py"
    spec = importlib.util.spec_from_file_location("pack_notify_circuit", str(path))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load notify_circuit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_alerts() -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    notes: List[str] = []
    try:
        notify = _load_notify()
    except Exception as exc:  # noqa: BLE001
        return ["cannot import alerts/notify_circuit.py: %s" % exc], notes
    state = {
        "date": "2026-01-01",
        "baseline_cny": 36.5,
        "balance_cny": 34.1,
        "spent_cny": 2.4,
        "cap_cny": 2.0,
        "remaining_cny": 0.0,
        "circuit_open": True,
    }
    for platform in ("feishu", "dingtalk", "wecom"):
        for event in ("circuit_open", "budget_error", "recovered"):
            try:
                payload = notify.render_alert(platform, event, state)
            except ValueError as exc:
                errors.append("render_alert(%s, %s) failed: %s" % (platform, event, exc))
                continue
            text = json.dumps(payload, ensure_ascii=False)
            if "2.40" not in text or "2.00" not in text:
                errors.append("render_alert(%s, %s) missing spend/cap numbers" % (platform, event))
            if "{{" in text:
                errors.append("render_alert(%s, %s) has unresolved placeholders" % (platform, event))
        good = "https://open.feishu.cn/open-apis/bot/v2/hook/" + "x" * 16
        bad = [
            "http://open.feishu.cn/open-apis/bot/v2/hook/" + "x" * 16,
            "https://open.feishu.cn.evil.example/open-apis/bot/v2/hook/" + "x" * 16,
            "https://user@open.feishu.cn/open-apis/bot/v2/hook/" + "x" * 16,
            "https://open.feishu.cn:8443/open-apis/bot/v2/hook/" + "x" * 16,
            "https://evil.example/hook/" + "x" * 16,
        ]
        if not notify.validate_webhook_url("feishu", good):
            errors.append("validate_webhook_url rejected the official canary URL")
        for url in bad:
            try:
                notify.validate_webhook_url("feishu", url)
                errors.append("validate_webhook_url accepted a non-allowlisted URL")
            except ValueError:
                pass
    notes.append("alert templates render on 3 platforms; webhook allowlist enforced")
    return errors, notes


def check_links() -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    checked = 0
    root_resolved = ROOT.resolve()
    for path in sorted(ROOT.rglob("*.md")):
        rel_parts = path.relative_to(ROOT).parts
        if any(part in SKIP_PARTS for part in rel_parts):
            continue
        text = path.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            clean = target.split("#", 1)[0]
            if not clean:
                continue
            checked += 1
            resolved = (path.parent / clean).resolve()
            if not resolved.exists():
                errors.append("broken relative link in %s: %s" % (path.relative_to(ROOT), target))
            elif root_resolved not in resolved.parents and resolved != root_resolved:
                errors.append("relative link escapes the pack in %s: %s" % (path.relative_to(ROOT), target))
    if checked < 3:
        errors.append("expected at least 3 relative Markdown links to verify, found %d" % checked)
    return errors, ["relative Markdown links checked: %d" % checked]


def check_syntax() -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    py_count = 0
    sh_count = 0
    for path in iter_files():
        if path.suffix == ".py":
            py_count += 1
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except SyntaxError as exc:
                errors.append("python syntax error in %s: %s" % (path.relative_to(ROOT), exc))
        elif path.suffix == ".sh":
            sh_count += 1
            proc = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode != 0:
                errors.append("bash syntax error in %s: %s" % (path.relative_to(ROOT), proc.stderr.strip()))
    return errors, ["syntax checked: %d python files, %d shell scripts" % (py_count, sh_count)]


def check_content() -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    notes: List[str] = []
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("¥9.9", "¥49", "激活码", "Ubuntu", "Rocky", "飞书", "钉钉", "企业微信", "manual/preview-1page.zh.md", "HARNESS_TEMPLATE"):
        if needle not in readme:
            errors.append("README.md missing: %s" % needle)
    manual = (ROOT / "manual/playbook-0.45-cny-agent.zh.md").read_text(encoding="utf-8")
    for needle in ("14.40", "0.45", "178", "余额差值", "pulse_gate.py", "HANDOFF.md", "notify_circuit.py", "install-agent-guardrails.sh"):
        if needle not in manual:
            errors.append("manual missing: %s" % needle)
    preview = (ROOT / "manual/preview-1page.zh.md").read_text(encoding="utf-8")
    preview_lines = len(preview.splitlines())
    if not 30 <= preview_lines <= 110:
        errors.append("preview-1page.zh.md should stay a 1-page preview (30-110 lines), found %d" % preview_lines)
    notes.append("content checks: README/manual/preview (%d lines)" % preview_lines)
    return errors, notes


def check_hygiene() -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    count = 0
    for path in iter_files():
        count += 1
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append("non-UTF-8 file: %s" % path.relative_to(ROOT))
            continue
        for name, pattern in SUSPICIOUS:
            if pattern.search(text):
                errors.append("suspicious %s pattern in %s" % (name, path.relative_to(ROOT)))
        for match in EMAIL.finditer(text):
            domain = match.group(1).lower()
            if domain not in ALLOWED_EMAIL_DOMAINS:
                errors.append("non-placeholder email domain in %s: @%s" % (path.relative_to(ROOT), domain))
    if (ROOT / ".env").exists():
        errors.append("pack must not contain a .env file")
    return errors, ["hygiene: %d files scanned, 0 suspicious patterns, 0 personal emails" % count]


def main() -> int:
    errors: List[str] = []
    notes: List[str] = []
    errors.extend(check_required())
    for check in (check_json, check_alerts, check_links, check_syntax, check_content, check_hygiene):
        found, found_notes = check()
        errors.extend(found)
        notes.extend(found_notes)
    if errors:
        for err in errors:
            print("FAIL:", err)
        return 1
    for note in notes:
        print("ok  ", note)
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
