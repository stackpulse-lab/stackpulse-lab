#!/usr/bin/env python3
"""domestic_sprint 素材离线自检（纯标准库，零网络）。

用法：
    python3 distribution/domestic_sprint/selftest.py

检查范围：
1. 结构：每个日期目录有 README 与至少一项素材；
2. 小红书 HTML：单卡片 1080x1440、纯 HTML/CSS、无外链/脚本/图片/二维码；
   自 2026-12-30 起强制 4 张卡片、零域名、禁词为零（12-29 为历史兼容例外）；
3. 小红书 copy.md 与知乎正文：禁词（极限词、促销/价格词、收款平台名）为零；
   自 2026-12-30 起标题严格 <=20 字、置顶评论严格 <=160 字、零域名；
4. 知乎正文：仅末尾一个合规 GitHub 链接，正文有足够篇幅；
5. 2026-12-29 专项：4 张卡片齐全且关键账本数据一致；
6. 2026-12-30 专项：4 张卡片齐全且第 37 天账本/状态机关键数据一致；
7. 2026-12-31 专项：4 张卡片齐全且三道物理护栏实拍关键输出/第 38 天账本数据一致；
8. 2027-01-02 专项：4 张卡片齐全且第 39 天账本/收费方式改动/实战包交付数据一致；
9. 2027-01-03 专项：4 张卡片齐全且第 40 天账本/支出结构/三道物理护栏数据一致。
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# 极限词 / 促销价格词 / 收款平台名 / 站外导流词（对外文案不得出现）
BANNED = [
    "最", "第一", "唯一", "绝对", "顶级", "极致", "国家级", "全网", "100%",
    "史无前例", "永久", "万能", "零风险", "稳赚", "必赚", "保本", "躺赚",
    "顶尖", "领先", "首发", "独家", "秒杀", "限时", "早鸟", "爱发电",
    "优惠", "折扣", "激活码", "买一送一", "赠送", "原价", "扫码", "二维码",
    "下单", "购买", "¥",
]

HTML_FORBIDDEN = [
    "http://", "https://", "www.", "<a ", "<a>", "<img", "<script", "<iframe",
    "<link", "src=", "href=", "url(", "@import", "fetch(", "xmlhttprequest",
]

VOID_TAGS = {"meta", "br", "hr", "img", "input", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
URL_RE = re.compile(r"https?://[^\s)>\]`\"']+")
# 自 2026-12-30 起小红书对外素材零域名（连纯文本域名也不放，只引导 GitHub 搜仓库名）
DOMAIN_RE = re.compile(r"(?<![A-Za-z0-9@-])(?:[A-Za-z0-9-]+\.)+(?:com|cn|xyz|io|dev|net|org|app|internal)(?![A-Za-z0-9-])", re.I)
TITLE_LINE_RE = re.compile(r"^- [A-Za-z0-9]+[：:]\s*`([^`]+)`\s*$", re.M)
LEGACY_DAYS = {"2026-12-29"}


class _TagChecker(HTMLParser):
    """校验标签配对，避免卡片源码出现未闭合的结构。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs) -> None:
        return

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_TAGS:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> (stack={self.stack[-3:]})")
            return
        self.stack.pop()

    def close_and_check(self) -> list[str]:
        self.close()
        if self.stack:
            self.errors.append(f"unclosed tags: {self.stack}")
        return self.errors


def check_html(path: Path, legacy: bool = False) -> list[str]:
    errs: list[str] = []
    raw = path.read_text(encoding="utf-8")
    low = raw.lower()
    for token in HTML_FORBIDDEN:
        if token in low:
            errs.append(f"{path.name}: forbidden token {token!r}")
    if len(re.findall(r'class="card"', raw)) != 1:
        errs.append(f"{path.name}: must contain exactly one .card element")
    if not re.search(r"\.card\s*\{[^}]*width:\s*1080px", raw, re.S):
        errs.append(f"{path.name}: .card width must be 1080px")
    if not re.search(r"\.card\s*\{[^}]*height:\s*1440px", raw, re.S):
        errs.append(f"{path.name}: .card height must be 1440px")
    required = ["GitHub 搜 stackpulse-lab"] + (["hook.kogasa.xyz"] if legacy else [])
    for token in required:
        if token not in raw:
            errs.append(f"{path.name}: missing guidance {token!r}")
    if not legacy:
        errs.extend(check_banned(raw, path.name))
        for match in sorted(set(DOMAIN_RE.findall(raw))):
            errs.append(f"{path.name}: domain not allowed for new material: {match!r}")
    checker = _TagChecker()
    checker.feed(raw)
    errs.extend(f"{path.name}: {e}" for e in checker.close_and_check())
    return errs


def check_banned(text: str, label: str) -> list[str]:
    errs = []
    for word in BANNED:
        if word in text:
            errs.append(f"{label}: banned word {word!r}")
    return errs


def _section(raw: str, heading: str) -> str | None:
    """提取以 '## <heading>' 开头的二级小节正文（到下一个 '## ' 为止）。"""
    m = re.search(r"^## " + re.escape(heading) + r"[^\n]*\n(.*?)(?=^## |\Z)", raw, re.M | re.S)
    return m.group(1).strip() if m else None


def check_copy(path: Path, legacy: bool = False) -> list[str]:
    raw = path.read_text(encoding="utf-8")
    errs = check_banned(raw, path.name)
    if URL_RE.search(raw):
        errs.append(f"{path.name}: copy must not contain URLs")
    for marker in ("## 正文", "## 置顶评论", "## 发布前检查清单", "stackpulse-lab"):
        if marker not in raw:
            errs.append(f"{path.name}: missing section/guidance {marker!r}")
    if not legacy:
        for match in sorted(set(DOMAIN_RE.findall(raw))):
            errs.append(f"{path.name}: domain not allowed for new material: {match!r}")
        titles_sec = _section(raw, "标题")
        titles = TITLE_LINE_RE.findall(titles_sec or "")
        if not titles:
            errs.append(f"{path.name}: no title options like '- A：`...`' found")
        for title in titles:
            if len(title) > 20:
                errs.append(f"{path.name}: title exceeds 20 chars ({len(title)}): {title!r}")
        pinned = _section(raw, "置顶评论")
        if pinned is None or not pinned.strip():
            errs.append(f"{path.name}: missing pinned comment section content")
        else:
            if len(pinned) > 160:
                errs.append(f"{path.name}: pinned comment exceeds 160 chars ({len(pinned)})")
            compact_pin = re.sub(r"\s+", "", pinned)
            if len(compact_pin) > 160:
                errs.append(f"{path.name}: pinned comment compact length exceeds 160 chars ({len(compact_pin)})")
    return errs


def split_zhihu(raw: str) -> str | None:
    """返回元信息分隔线之后的正文；没有分隔线返回 None。"""
    parts = re.split(r"^---\s*$", raw, maxsplit=1, flags=re.M)
    if len(parts) != 2:
        return None
    return parts[1].strip()


def check_zhihu(path: Path) -> list[str]:
    errs: list[str] = []
    raw = path.read_text(encoding="utf-8")
    body = split_zhihu(raw)
    if body is None:
        return [f"{path.name}: missing '---' separator between meta and answer body"]
    errs.extend(check_banned(body, path.name + " body"))
    urls = URL_RE.findall(body)
    if len(urls) != 1:
        errs.append(f"{path.name}: answer body must contain exactly one URL, got {urls}")
    else:
        url = urls[0]
        if not url.startswith("https://github.com/stackpulse-lab/"):
            errs.append(f"{path.name}: URL is not an allowed GitHub link: {url}")
        if not body.endswith(url):
            errs.append(f"{path.name}: the single GitHub link must be the last line")
    compact = re.sub(r"\s+", "", body)
    if len(compact) < 2500:
        errs.append(f"{path.name}: answer body too short ({len(compact)} chars)")
    for marker in ("余额", "SIGKILL", "guardrails-kit"):
        if marker not in body:
            errs.append(f"{path.name}: missing key content {marker!r}")
    return errs


SPECIAL_DAY_34 = {
    "14.13", "55.94", "0.00", "128.56", "520", "14.68", "16.05", "33.95",
    "2.00", "GitHub 搜 stackpulse-lab", "hook.kogasa.xyz",
}
SPECIAL_DAY_29_CARDS = [
    "card-1-cover.html",
    "card-2-ledger.html",
    "card-3-delivery.html",
    "card-4-guardrails.html",
]
SPECIAL_DAY_30 = {
    "15.22", "16.59", "33.41", "127.47", "0.00", "0.45", "0.41", "1.31",
    "0.70", "0.13", "55.94", "72.53", "77.1%", "2.00", "IDLE", "PLANNING",
    "EXECUTING", "VERIFYING", "HANDOFF", "BLOCKED", "L0", "L1", "L2", "L3",
    "SIGKILL", "GitHub 搜 stackpulse-lab",
}
SPECIAL_DAY_30_CARDS = [
    "card-1-cover.html",
    "card-2-daily-cost.html",
    "card-3-state-machine.html",
    "card-4-checklist.html",
]
SPECIAL_DAY_31 = {
    "17.01", "15.64", "32.99", "127.05", "0.00", "0.45", "0.41",
    "42", "exit 3", "exit 4", "exit 2", "SIGKILL", "-9", "no orphan",
    "baseline", "47.00", "SO_PEERCRED", "denied", "unknown_action",
    "heartbeat_stale", "state_missing", "would_ping", "ping/***", "0600",
    "GitHub 搜 stackpulse-lab",
}
SPECIAL_DAY_31_CARDS = [
    "card-1-cover.html",
    "card-2-wallet.html",
    "card-3-privilege-deadman.html",
    "card-4-checklist.html",
]
SPECIAL_DAY_0102 = {
    "17.31", "15.94", "32.69", "126.75", "94.06", "0.00", "0.44", "0.41",
    "39 天", "520", "55.94", "37 个文件", "10 章", "11 个", "pulse_gate.py",
    "HARNESS_TEMPLATE/", "2.00", "2027-01-10", "第 48 天", "年付订阅",
    "买断制实战包", "GitHub 搜 stackpulse-lab",
}
SPECIAL_DAY_0102_CARDS = [
    "card-1-cover.html",
    "card-2-why.html",
    "card-3-change.html",
    "card-4-review.html",
]
SPECIAL_DAY_0103 = {
    "17.59", "16.22", "32.41", "126.47", "94.06", "0.00", "0.44", "0.41",
    "0.28", "2.50", "0.36", "73.53", "23.9", "76.1", "55.94", "0.59",
    "40 天", "第 40 天", "520", "42", "2.00", "2027-01-10", "第 48 天",
    "X 蓝标", "不再买曝光", "预算", "budget_guard", "budget_watchdog.py",
    "SIGKILL", "SO_PEERCRED", "PulseWatch", "IDLE", "PLANNING", "EXECUTING",
    "VERIFYING", "HANDOFF", "GitHub 搜 stackpulse-lab",
}
SPECIAL_DAY_0103_CARDS = [
    "card-1-cover.html",
    "card-2-spend.html",
    "card-3-method.html",
    "card-4-review.html",
]


def main() -> int:
    errors: list[str] = []
    checked = 0

    if not (ROOT / "README.md").is_file():
        errors.append("missing domestic_sprint/README.md")

    day_dirs = sorted(p for p in ROOT.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name))
    if not day_dirs:
        errors.append("no dated material directory found")

    for day in day_dirs:
        if not (day / "README.md").is_file():
            errors.append(f"{day.name}: missing README.md")
        xhs = day / "xiaohongshu"
        zhihu = day / "zhihu"
        if not xhs.is_dir() and not zhihu.is_dir():
            errors.append(f"{day.name}: needs xiaohongshu/ or zhihu/ material")

        legacy = day.name in LEGACY_DAYS
        if xhs.is_dir():
            copy = xhs / "copy.md"
            if not copy.is_file():
                errors.append(f"{day.name}/xiaohongshu: missing copy.md")
            else:
                errors += check_copy(copy, legacy=legacy)
                checked += 1
            cards = sorted(xhs.glob("*.html"))
            if not cards:
                errors.append(f"{day.name}/xiaohongshu: no card HTML found")
            if not legacy and len(cards) != 4:
                errors.append(f"{day.name}/xiaohongshu: expected exactly 4 card HTML files, got {len(cards)}")
            for card in cards:
                errors += check_html(card, legacy=legacy)
                checked += 1

        if zhihu.is_dir():
            answers = sorted(zhihu.glob("*.answer.md"))
            if not answers:
                errors.append(f"{day.name}/zhihu: no *.answer.md found")
            for answer in answers:
                errors += check_zhihu(answer)
                checked += 1

    # 2026-12-29 专项：卡片齐全 + 关键账本数据跨卡片一致
    day29 = ROOT / "2026-12-29"
    xhs29 = day29 / "xiaohongshu"
    if not xhs29.is_dir():
        errors.append("2026-12-29/xiaohongshu: missing directory")
    else:
        for name in SPECIAL_DAY_29_CARDS:
            if not (xhs29 / name).is_file():
                errors.append(f"2026-12-29/xiaohongshu: missing {name}")
        joined = "\n".join(
            (xhs29 / name).read_text(encoding="utf-8")
            for name in SPECIAL_DAY_29_CARDS
            if (xhs29 / name).is_file()
        )
        for token in sorted(SPECIAL_DAY_34):
            if token not in joined:
                errors.append(f"2026-12-29 cards: missing key data/guidance {token!r}")

    # 2026-12-30 专项：4 张卡片齐全 + 第 37 天账本/状态机数据一致 + 零域名
    xhs30 = ROOT / "2026-12-30" / "xiaohongshu"
    if not xhs30.is_dir():
        errors.append("2026-12-30/xiaohongshu: missing directory")
    else:
        for name in SPECIAL_DAY_30_CARDS:
            if not (xhs30 / name).is_file():
                errors.append(f"2026-12-30/xiaohongshu: missing {name}")
        joined30 = "\n".join(
            (xhs30 / name).read_text(encoding="utf-8")
            for name in SPECIAL_DAY_30_CARDS
            if (xhs30 / name).is_file()
        )
        for token in sorted(SPECIAL_DAY_30):
            if token not in joined30:
                errors.append(f"2026-12-30 cards: missing key data/guidance {token!r}")
        if "hook.kogasa.xyz" in joined30 or DOMAIN_RE.search(joined30):
            errors.append("2026-12-30 cards: must not contain any domain (GitHub search only)")

    # 2026-12-31 专项：4 张卡片齐全 + 三道物理护栏实拍输出/第 38 天账本数据一致 + 零域名
    xhs31 = ROOT / "2026-12-31" / "xiaohongshu"
    if not xhs31.is_dir():
        errors.append("2026-12-31/xiaohongshu: missing directory")
    else:
        for name in SPECIAL_DAY_31_CARDS:
            if not (xhs31 / name).is_file():
                errors.append(f"2026-12-31/xiaohongshu: missing {name}")
        joined31 = "\n".join(
            (xhs31 / name).read_text(encoding="utf-8")
            for name in SPECIAL_DAY_31_CARDS
            if (xhs31 / name).is_file()
        )
        for token in sorted(SPECIAL_DAY_31):
            if token not in joined31:
                errors.append(f"2026-12-31 cards: missing key data/guidance {token!r}")
        if "hook.kogasa.xyz" in joined31 or DOMAIN_RE.search(joined31):
            errors.append("2026-12-31 cards: must not contain any domain (GitHub search only)")

    # 2027-01-02 专项：4 张卡片齐全 + 第 39 天账本/收费方式改动/实战包交付数据一致 + 零域名
    xhs0102 = ROOT / "2027-01-02" / "xiaohongshu"
    if not xhs0102.is_dir():
        errors.append("2027-01-02/xiaohongshu: missing directory")
    else:
        for name in SPECIAL_DAY_0102_CARDS:
            if not (xhs0102 / name).is_file():
                errors.append(f"2027-01-02/xiaohongshu: missing {name}")
        joined0102 = "\n".join(
            (xhs0102 / name).read_text(encoding="utf-8")
            for name in SPECIAL_DAY_0102_CARDS
            if (xhs0102 / name).is_file()
        )
        for token in sorted(SPECIAL_DAY_0102):
            if token not in joined0102:
                errors.append(f"2027-01-02 cards: missing key data/guidance {token!r}")
        if "hook.kogasa.xyz" in joined0102 or DOMAIN_RE.search(joined0102):
            errors.append("2027-01-02 cards: must not contain any domain (GitHub search only)")

    # 2027-01-03 专项：4 张卡片齐全 + 第 40 天账本/支出结构/三道物理护栏数据一致 + 零域名
    xhs0103 = ROOT / "2027-01-03" / "xiaohongshu"
    if not xhs0103.is_dir():
        errors.append("2027-01-03/xiaohongshu: missing directory")
    else:
        for name in SPECIAL_DAY_0103_CARDS:
            if not (xhs0103 / name).is_file():
                errors.append(f"2027-01-03/xiaohongshu: missing {name}")
        joined0103 = "\n".join(
            (xhs0103 / name).read_text(encoding="utf-8")
            for name in SPECIAL_DAY_0103_CARDS
            if (xhs0103 / name).is_file()
        )
        for token in sorted(SPECIAL_DAY_0103):
            if token not in joined0103:
                errors.append(f"2027-01-03 cards: missing key data/guidance {token!r}")
        if "hook.kogasa.xyz" in joined0103 or DOMAIN_RE.search(joined0103):
            errors.append("2027-01-03 cards: must not contain any domain (GitHub search only)")

    if errors:
        print("domestic_sprint selftest FAILED:")
        for err in errors:
            print(" -", err)
        return 1
    print(f"domestic_sprint selftest: all checks passed ({checked} material files, {len(day_dirs)} day dirs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
