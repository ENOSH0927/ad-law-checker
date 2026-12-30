#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验词库并把 data/words.json 内嵌进 index.html（让网页可离线单文件运行）。

用法：
    python tools/build.py            # 校验 + 同步
    python tools/build.py --check    # 只校验并检查是否已同步（CI 用）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "words.json"
HTML_PATH = ROOT / "index.html"

START = "/* @adcheck-data:start */"
END = "/* @adcheck-data:end */"


def load_data() -> dict:
    with DATA_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def validate(data: dict) -> list[str]:
    errors: list[str] = []
    levels = {l["id"] for l in data.get("levels", [])}
    cats = {c["id"] for c in data.get("categories", [])}
    rules = data.get("rules", [])

    if levels != {"high", "medium", "low"}:
        errors.append(f"levels 定义异常: {sorted(levels)}")
    if len(cats) < 5:
        errors.append("categories 少于 5 个")

    ids, terms = set(), set()
    for r in rules:
        for key in ("id", "term", "category", "level"):
            if not r.get(key):
                errors.append(f"规则缺少字段 {key}: {r}")
        rid, term = r.get("id"), r.get("term")
        if rid in ids:
            errors.append(f"重复 id: {rid}")
        if term in terms:
            errors.append(f"重复词条: {term}")
        ids.add(rid)
        terms.add(term)
        if r.get("category") not in cats:
            errors.append(f"{rid} 的 category 无效: {r.get('category')}")
        if r.get("level") not in levels:
            errors.append(f"{rid} 的 level 无效: {r.get('level')}")
        for key in ("pattern", "exclude"):
            if r.get(key):
                try:
                    re.compile(r[key])
                except re.error as exc:  # noqa: PERF203
                    errors.append(f"{rid} 的 {key} 不是合法正则: {exc}")

    # 正则规则必须带 pattern，字面规则不应带 pattern
    for r in rules:
        if r.get("pattern") is not None and not r.get("pattern"):
            errors.append(f"{r.get('id')} 的 pattern 为空")
    # 置信度：正则规则至少 1 条
    if not any(r.get("pattern") for r in rules):
        errors.append("没有任何正则规则")

    meta = data.get("meta", {})
    if meta.get("rule_count") != len(rules):
        errors.append(f"meta.rule_count={meta.get('rule_count')} 与实际 {len(rules)} 不一致")
    if not meta.get("disclaimer"):
        errors.append("meta.disclaimer 不能为空")
    return errors


def stats(data: dict) -> str:
    by_cat = Counter(r["category"] for r in data["rules"])
    by_level = Counter(r["level"] for r in data["rules"])
    lines = [f"词库版本 v{data['meta']['version']} · 更新于 {data['meta']['updated']} · 共 {len(data['rules'])} 条规则"]
    for c in data["categories"]:
        lines.append(f"  - {c['name']}: {by_cat[c['id']]}")
    lines.append(f"  级别: 高风险 {by_level['high']} / 中风险 {by_level['medium']} / 提示 {by_level['low']}")
    return "\n".join(lines)


def payload(data: dict) -> str:
    # 防止 JSON 中出现 </script> 提前闭合
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    raw = raw.replace("</", "<\\/")
    return f"window.ADCHECK_DATA = {raw};"


def sync_html(data: dict) -> bool:
    html = HTML_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        re.escape(START) + r".*?" + re.escape(END),
        re.S,
    )
    if not pattern.search(html):
        raise SystemExit(f"index.html 中找不到数据标记 {START} ... {END}")
    new_block = f"{START}\n{payload(data)}\n{END}"
    new_html = pattern.sub(lambda _: new_block, html, count=1)
    if new_html != html:
        HTML_PATH.write_text(new_html, encoding="utf-8", newline="\n")
        return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只校验与检查同步状态，不改文件")
    args = parser.parse_args()

    data = load_data()
    errors = validate(data)
    if errors:
        print("✗ 词库校验失败：")
        for e in errors[:30]:
            print("  -", e)
        if len(errors) > 30:
            print(f"  ... 另有 {len(errors) - 30} 条")
        return 1

    html = HTML_PATH.read_text(encoding="utf-8")
    current = payload(data)
    in_sync = current in html

    if args.check:
        print(stats(data))
        if not in_sync:
            print("✗ index.html 中的内嵌数据与 data/words.json 不一致，请运行 python tools/build.py")
            return 1
        print("✓ 校验通过，index.html 已同步")
        return 0

    changed = sync_html(data)
    print(stats(data))
    print("✓ 校验通过" + ("，已同步 index.html" if changed else "，index.html 已是最新"))
    return 0


if __name__ == "__main__":
    sys.exit(main())