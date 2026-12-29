#!/usr/bin/env python3
"""domestic_sprint 素材离线自检（纯标准库，零网络）。

用法：
    python3 distribution/domestic_sprint/selftest.py

检查范围：
1. 结构：每个日期目录有 README 与至少一项素材；
2. 小红书 HTML：单卡片 1080x1440、纯 HTML/CSS、无外链/脚本/图片/二维码；
3. 小红书 copy.md 与知乎正文：禁词（极限词、促销/价格词、收款平台名）为零；
4. 知乎正文：仅末尾一个合规 GitHub 链接，正文有足够篇幅；
5. 2026-12-29 专项：4 张卡片齐全且关键账本数据一致。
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


def check_html(path: Path) -> list[str]:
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
    for token in ("GitHub 搜 stackpulse-lab", "hook.kogasa.xyz"):
        if token not in raw:
            errs.append(f"{path.name}: missing guidance {token!r}")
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


def check_copy(path: Path) -> list[str]:
    raw = path.read_text(encoding="utf-8")
    errs = check_banned(raw, path.name)
    if URL_RE.search(raw):
        errs.append(f"{path.name}: copy must not contain URLs")
    for marker in ("## 正文", "## 置顶评论", "## 发布前检查清单", "stackpulse-lab"):
        if marker not in raw:
            errs.append(f"{path.name}: missing section/guidance {marker!r}")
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

        if xhs.is_dir():
            copy = xhs / "copy.md"
            if not copy.is_file():
                errors.append(f"{day.name}/xiaohongshu: missing copy.md")
            else:
                errors += check_copy(copy)
                checked += 1
            cards = sorted(xhs.glob("*.html"))
            if not cards:
                errors.append(f"{day.name}/xiaohongshu: no card HTML found")
            for card in cards:
                errors += check_html(card)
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

    if errors:
        print("domestic_sprint selftest FAILED:")
        for err in errors:
            print(" -", err)
        return 1
    print(f"domestic_sprint selftest: all checks passed ({checked} material files, {len(day_dirs)} day dirs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
