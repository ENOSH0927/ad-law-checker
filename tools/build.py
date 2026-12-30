#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验词库并同步所有生成文件：

1. data/words.json        → index.html 内嵌数据块 + extension/data.js
2. src/engine.js          → index.html 内嵌引擎块 + extension/engine.js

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
ENGINE_PATH = ROOT / "src" / "engine.js"
HTML_PATH = ROOT / "index.html"
MANIFEST_PATH = ROOT / "extension" / "manifest.json"
EXT_DATA_PATH = ROOT / "extension" / "data.js"
EXT_ENGINE_PATH = ROOT / "extension" / "engine.js"

DATA_START = "/* @adcheck-data:start */"
DATA_END = "/* @adcheck-data:end */"
ENGINE_START = "/* @adcheck-engine:start */"
ENGINE_END = "/* @adcheck-engine:end */"

GEN_NOTE = "/* 自动生成文件：源文件见仓库，请勿手改；修改后运行 python tools/build.py 同步。 */\n"


def load_data() -> dict:
    with DATA_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def validate(data: dict) -> list[str]:
    errors: list[str] = []
    levels = {l["id"] for l in data.get("levels", [])}
    cats = {c["id"] for c in data.get("categories", [])}
    rules = data.get("rules", [])
    meta = data.get("meta", {})
    sources = meta.get("sources", [])

    if levels != {"high", "medium", "low"}:
        errors.append(f"levels 定义异常: {sorted(levels)}")
    if len(cats) < 5:
        errors.append("categories 少于 5 个")

    # 来源
    source_ids: set[str] = set()
    for s in sources:
        sid = s.get("id")
        if not sid:
            errors.append(f"来源缺少 id: {s.get('name')}")
            continue
        if sid in source_ids:
            errors.append(f"来源 id 重复: {sid}")
        source_ids.add(sid)
        if not s.get("name"):
            errors.append(f"来源 {sid} 缺少 name")
        if s.get("url") and not str(s["url"]).startswith(("http://", "https://")):
            errors.append(f"来源 {sid} 的 url 不是 http(s) 链接")

    # 类目
    for c in data.get("categories", []):
        for key in ("id", "name", "basis", "advice", "exemption"):
            if not c.get(key):
                errors.append(f"类目缺少字段 {key}: {c.get('id')}")
        sids = c.get("source_ids")
        if not isinstance(sids, list) or not sids:
            errors.append(f"类目 {c.get('id')} 缺少 source_ids")
        else:
            for sid in sids:
                if sid not in source_ids:
                    errors.append(f"类目 {c.get('id')} 引用了未知来源: {sid}")

    # 规则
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
        if "rewrite" in r:
            rw = r["rewrite"]
            if not isinstance(rw, str) or not rw.strip():
                errors.append(f"{rid} 的 rewrite 必须是非空字符串")
            elif "\n" in rw:
                errors.append(f"{rid} 的 rewrite 不能包含换行")
            elif "$" in rw and not r.get("pattern"):
                errors.append(f"{rid} 的 rewrite 使用了 $ 占位符但不是正则规则")
            elif "$" in rw and not re.search(r"\$\d", rw):
                errors.append(f"{rid} 的 rewrite 占位符应形如 $1")

    # 正则规则必须带 pattern，字面规则不应带 pattern
    for r in rules:
        if r.get("pattern") is not None and not r.get("pattern"):
            errors.append(f"{r.get('id')} 的 pattern 为空")
    if not any(r.get("pattern") for r in rules):
        errors.append("没有任何正则规则")

    if meta.get("rule_count") != len(rules):
        errors.append(f"meta.rule_count={meta.get('rule_count')} 与实际 {len(rules)} 不一致")
    if not meta.get("disclaimer"):
        errors.append("meta.disclaimer 不能为空")
    if not meta.get("version"):
        errors.append("meta.version 不能为空")

    # 版本一致性：extension/manifest.json（若存在）
    if MANIFEST_PATH.exists():
        try:
            manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            if manifest.get("version") != meta.get("version"):
                errors.append(
                    f"extension/manifest.json 版本 {manifest.get('version')} 与词库 meta.version {meta.get('version')} 不一致"
                )
        except json.JSONDecodeError as exc:
            errors.append(f"extension/manifest.json 解析失败: {exc}")
    return errors


def stats(data: dict) -> str:
    by_cat = Counter(r["category"] for r in data["rules"])
    by_level = Counter(r["level"] for r in data["rules"])
    regex_count = sum(1 for r in data["rules"] if r.get("pattern"))
    rewrite_count = sum(1 for r in data["rules"] if r.get("rewrite"))
    lines = [
        f"词库版本 v{data['meta']['version']} · 更新于 {data['meta']['updated']} · 共 {len(data['rules'])} 条规则"
        f"（正则 {regex_count} · 改写建议 {rewrite_count}） · 来源 {len(data['meta'].get('sources', []))} 项"
    ]
    for c in data["categories"]:
        lines.append(f"  - {c['name']}: {by_cat[c['id']]}")
    lines.append(f"  级别: 高风险 {by_level['high']} / 中风险 {by_level['medium']} / 提示 {by_level['low']}")
    return "\n".join(lines)


def payload(data: dict) -> str:
    # 防止 JSON 中出现 </script> 提前闭合
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    raw = raw.replace("</", "<\\/")
    return f"window.ADCHECK_DATA = {raw};"


def block_pattern(start: str, end: str) -> re.Pattern[str]:
    return re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)


def expected_block(start: str, end: str, content: str) -> str:
    return f"{start}\n{content}\n{end}"


def render_html(html: str, data: dict, engine_src: str) -> str:
    out = html
    for start, end, content in (
        (DATA_START, DATA_END, payload(data)),
        (ENGINE_START, ENGINE_END, engine_src.strip()),
    ):
        pat = block_pattern(start, end)
        if not pat.search(out):
            raise SystemExit(f"index.html 中找不到标记 {start} ... {end}")
        out = pat.sub(lambda _m, b=expected_block(start, end, content): b, out, count=1)
    return out


def expected_ext_files(data: dict, engine_src: str) -> dict[Path, str]:
    return {
        EXT_DATA_PATH: GEN_NOTE + payload(data) + "\n",
        EXT_ENGINE_PATH: GEN_NOTE + engine_src,
    }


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

    engine_src = ENGINE_PATH.read_text(encoding="utf-8")
    html = HTML_PATH.read_text(encoding="utf-8")
    new_html = render_html(html, data, engine_src)
    ext_files = expected_ext_files(data, engine_src)

    if args.check:
        print(stats(data))
        stale: list[str] = []
        if new_html != html:
            stale.append("index.html（内嵌数据或引擎与源文件不一致）")
        for path, content in ext_files.items():
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(str(path.relative_to(ROOT)))
        if stale:
            for item in stale:
                print(f"✗ 未同步: {item}")
            print("请运行 python tools/build.py 后提交")
            return 1
        print("✓ 校验通过，index.html 与 extension 生成文件均已同步")
        return 0

    changed: list[str] = []
    if new_html != html:
        HTML_PATH.write_text(new_html, encoding="utf-8", newline="\n")
        changed.append("index.html")
    for path, content in ext_files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8") if path.exists() else None
        if old != content:
            path.write_text(content, encoding="utf-8", newline="\n")
            changed.append(str(path.relative_to(ROOT)))

    print(stats(data))
    if changed:
        print("✓ 校验通过，已同步: " + ", ".join(changed))
    else:
        print("✓ 校验通过，所有生成文件已是最新")
    return 0


if __name__ == "__main__":
    sys.exit(main())