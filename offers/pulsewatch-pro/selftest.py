#!/usr/bin/env python3
"""Self-test for the PulseWatch Pro offer package (stdlib only, no network).

Checks required files, pricing statements, FAQ coverage, relative links and
that no real-looking credential or full license key is committed.

Run from this directory::

    python3 selftest.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

REQUIRED = [
    "README.md",
    "selftest.py",
    "issue_license.py",
    "templates/license-request.md",
    "templates/license-delivery.md",
    "tests/test_issue_license.py",
]

PRICING = ("9.9 CNY / 月", "49 CNY / 年", "50 个监控位", "免费 3 个")
STORE = "https://afdian.com/a/stackpulse-lab"
STALE_PURCHASE = ("商品页需管理员完成上架后生效", "商品页暂不可用", "once published")
FAQ = ("到期后监控会被删除吗", "退款", "换邮箱", "自部署", "离线", "发票")
SUSPICIOUS = [
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[0-9a-f-]{20,}"),
]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
REAL_KEY = re.compile(r"pw1\.([A-Za-z0-9_-]{16,})\.([A-Za-z0-9_-]{16,})")


def main() -> int:
    errors: list[str] = []
    notes: list[str] = []

    for rel in REQUIRED:
        if not (ROOT / rel).is_file():
            errors.append(f"missing file: {rel}")
    if errors:
        for err in errors:
            print(f"FAIL {err}")
        return 1

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in PRICING:
        if needle not in readme:
            errors.append(f"README.md missing pricing/quota statement: {needle}")
    if STORE not in readme:
        errors.append("README.md missing live Afdian store link")
    for stale in STALE_PURCHASE:
        if stale in readme:
            errors.append(f"README.md still says the store is unavailable: {stale}")
    for needle in FAQ:
        if needle not in readme:
            errors.append(f"README.md missing FAQ topic: {needle}")
    notes.append("README.md: pricing, quota, FAQ and live purchase path present")

    template = (ROOT / "templates/license-delivery.md").read_text(encoding="utf-8")
    for match in REAL_KEY.finditer(template):
        if set(match.group(1)) != {"x"} or set(match.group(2)) != {"x"}:
            errors.append("templates/license-delivery.md contains a non-placeholder license key")
    notes.append("templates: placeholder key only")

    broken = []
    for md in ROOT.rglob("*.md"):
        if "__pycache__" in md.parts:
            continue
        for target in LINK.findall(md.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            if not (md.parent / target.split("#", 1)[0]).resolve().exists():
                broken.append(f"{md.relative_to(ROOT)} -> {target}")
    if broken:
        errors.extend(f"broken link: {item}" for item in broken)
    else:
        notes.append("relative links: all resolve")

    hits = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in SUSPICIOUS:
            if pattern.search(text):
                hits.append(f"{path.relative_to(ROOT)}: {pattern.pattern}")
    if hits:
        errors.extend(f"suspicious secret: {item}" for item in hits)
    else:
        notes.append("secret scan: 0 findings")

    for note in notes:
        print(f"ok   {note}")
    if errors:
        for err in errors:
            print(f"FAIL {err}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
