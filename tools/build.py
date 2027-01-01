#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验词库与平台规则并同步所有生成文件：

1. data/words.json        → index.html 内嵌数据块 + extension/data.js
2. data/platforms.json    → index.html 内嵌平台规则块 + extension/platforms.js
3. src/engine.js          → index.html 内嵌引擎块 + extension/engine.js
4. vendor/opencc-js/      → index.html 内嵌繁简转换 + extension/vendor/opencc-js/（含许可证）
   data/t2s.json 由 node tools/gen_t2s.mjs 生成，供 Python CLI 使用，这里只校验其结构。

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
PLATFORM_PATH = ROOT / "data" / "platforms.json"
INDUSTRY_PATH = ROOT / "data" / "industries.json"
T2S_PATH = ROOT / "data" / "t2s.json"
ENGINE_PATH = ROOT / "src" / "engine.js"
HTML_PATH = ROOT / "index.html"
MANIFEST_PATH = ROOT / "extension" / "manifest.json"
EXT_DATA_PATH = ROOT / "extension" / "data.js"
EXT_PLATFORMS_PATH = ROOT / "extension" / "platforms.js"
EXT_INDUSTRIES_PATH = ROOT / "extension" / "industries.js"
EXT_ENGINE_PATH = ROOT / "extension" / "engine.js"
VENDOR_OPENCC_PATH = ROOT / "vendor" / "opencc-js" / "t2cn.js"
EXT_VENDOR_OPENCC_DIR = ROOT / "extension" / "vendor" / "opencc-js"
EXT_VENDOR_FILES = ("t2cn.js", "LICENSE", "THIRD_PARTY_LICENSES.md", "LICENSES/Apache-2.0.txt")

DATA_START = "/* @adcheck-data:start */"
DATA_END = "/* @adcheck-data:end */"
PLATFORMS_START = "/* @adcheck-platforms:start */"
PLATFORMS_END = "/* @adcheck-platforms:end */"
INDUSTRIES_START = "/* @adcheck-industries:start */"
INDUSTRIES_END = "/* @adcheck-industries:end */"
OPENCC_START = "/* @adcheck-opencc:start */"
OPENCC_END = "/* @adcheck-opencc:end */"
ENGINE_START = "/* @adcheck-engine:start */"
ENGINE_END = "/* @adcheck-engine:end */"

GEN_NOTE = "/* 自动生成文件：源文件见仓库，请勿手改；修改后运行 python tools/build.py 同步。 */\n"


def load_data() -> dict:
    with DATA_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def load_platforms() -> dict:
    with PLATFORM_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def load_industries() -> dict:
    with INDUSTRY_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def load_t2s() -> dict:
    with T2S_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def validate_t2s(payload: dict) -> list[str]:
    errors: list[str] = []
    meta = payload.get("meta", {})
    table = payload.get("map", {})
    if not isinstance(table, dict) or not table:
        errors.append("data/t2s.json 缺少 map 映射表")
        return errors
    if meta.get("entry_count") != len(table):
        errors.append(f"data/t2s.json meta.entry_count={meta.get('entry_count')} 与实际 {len(table)} 不一致")
    if meta.get("source") != "opencc-js" or not meta.get("version") or not meta.get("license"):
        errors.append("data/t2s.json meta 缺少 source/version/license 信息")
    for key in ("藥", "國", "網", "價", "妝"):
        if key not in table:
            errors.append(f"data/t2s.json 缺少预期映射: {key}")
            break
    for k, v in table.items():
        if not isinstance(k, str) or len(k) != 1 or not isinstance(v, str) or not v:
            errors.append(f"data/t2s.json 映射项格式异常: {k!r} -> {v!r}")
            break
    return errors


def validate_vendor() -> list[str]:
    errors: list[str] = []
    if not VENDOR_OPENCC_PATH.exists():
        errors.append("缺少 vendor/opencc-js/t2cn.js")
    else:
        src = VENDOR_OPENCC_PATH.read_text(encoding="utf-8")
        if "OpenCC" not in src or "Converter" not in src:
            errors.append("vendor/opencc-js/t2cn.js 内容异常（未找到 OpenCC/Converter）")
        if "</script" in src.lower() or "<!--" in src:
            errors.append("vendor/opencc-js/t2cn.js 含有会破坏 index.html 内嵌的标签")
    for rel in ("LICENSE", "THIRD_PARTY_LICENSES.md", "LICENSES/Apache-2.0.txt"):
        if not (ROOT / "vendor" / "opencc-js" / rel).exists():
            errors.append(f"缺少 vendor/opencc-js/{rel}")
    return errors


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
            scripts = []
            for cs in manifest.get("content_scripts", []):
                scripts.extend(cs.get("js", []))
            expected_scripts = ["vendor/opencc-js/t2cn.js", "engine.js", "data.js", "platforms.js", "industries.js", "content.js"]
            if scripts != expected_scripts:
                errors.append(
                    f"extension/manifest.json 的 content_scripts 应为 {expected_scripts}，实际 {scripts}"
                )
        except json.JSONDecodeError as exc:
            errors.append(f"extension/manifest.json 解析失败: {exc}")
    return errors


def validate_platforms(data: dict, pdata: dict) -> list[str]:
    errors: list[str] = []
    meta = data.get("meta", {})
    pmeta = pdata.get("meta", {})
    if not pdata.get("platforms"):
        errors.append("平台规则缺少 platforms 定义")
        return errors
    if pmeta.get("version") != meta.get("version"):
        errors.append(f"platforms.json 版本 {pmeta.get('version')} 与 words.json 版本 {meta.get('version')} 不一致")

    national_levels = {l["id"] for l in data.get("levels", [])}
    p_levels = {l["id"] for l in pdata.get("levels", [])}
    if p_levels != national_levels:
        errors.append(f"platforms.json levels 与 words.json 不一致: {sorted(p_levels)}")

    national_source_ids = {s.get("id") for s in meta.get("sources", []) if isinstance(s, dict)}
    p_source_ids: set[str] = set()
    for s in pdata.get("sources", []):
        sid = s.get("id")
        if not sid:
            errors.append(f"平台来源缺少 id: {s.get('name')}")
            continue
        if sid in p_source_ids or sid in national_source_ids:
            errors.append(f"平台来源 id 重复或与法源冲突: {sid}")
        p_source_ids.add(sid)
        for key in ("short", "name", "authority", "published", "url", "note"):
            if not s.get(key):
                errors.append(f"平台来源 {sid} 缺少 {key}")
        if s.get("url") and not str(s["url"]).startswith(("http://", "https://")):
            errors.append(f"平台来源 {sid} 的 url 不是 http(s) 链接")

    platform_ids: set[str] = set()
    for p in pdata.get("platforms", []):
        pid = p.get("id")
        if not pid:
            errors.append(f"平台缺少 id: {p.get('name')}")
            continue
        if pid in platform_ids:
            errors.append(f"平台 id 重复: {pid}")
        platform_ids.add(pid)
        for key in ("id", "name", "short", "group", "scope", "note", "source_ids"):
            if not p.get(key):
                errors.append(f"平台 {pid} 缺少 {key}")
        for sid in p.get("source_ids", []):
            if sid not in p_source_ids:
                errors.append(f"平台 {pid} 引用了未知来源: {sid}")

    cat_ids = set()
    for c in pdata.get("categories", []):
        cid = c.get("id")
        if not cid:
            errors.append(f"平台类目缺少 id: {c.get('name')}")
            continue
        if cid in cat_ids:
            errors.append(f"平台类目 id 重复: {cid}")
        cat_ids.add(cid)
        for key in ("id", "name", "advice", "basis", "exemption"):
            if not c.get(key):
                errors.append(f"平台类目 {cid} 缺少 {key}")

    rules = pdata.get("rules", [])
    ids = set()
    platform_rule_counts: Counter = Counter()
    category_rule_counts: Counter = Counter()
    for r in rules:
        for key in ("id", "term", "category", "level", "platforms", "basis", "source_ids"):
            if not r.get(key):
                errors.append(f"平台规则缺少字段 {key}: {r}")
        rid = r.get("id")
        if rid in ids:
            errors.append(f"平台规则重复 id: {rid}")
        ids.add(rid)
        plats = r.get("platforms") or []
        if not isinstance(plats, list) or not plats:
            errors.append(f"{rid} 的 platforms 必须是非空数组")
        for pid in plats:
            if pid not in platform_ids:
                errors.append(f"{rid} 引用了未知平台: {pid}")
            platform_rule_counts[pid] += 1
        if r.get("category") not in cat_ids:
            errors.append(f"{rid} 的平台类目无效: {r.get('category')}")
        category_rule_counts[r.get("category")] += 1
        if r.get("level") not in national_levels:
            errors.append(f"{rid} 的 level 无效: {r.get('level')}")
        if r.get("pattern") is not None and not r.get("pattern"):
            errors.append(f"{rid} 的 pattern 为空")
        for key in ("pattern", "exclude"):
            if r.get(key):
                try:
                    re.compile(r[key])
                except re.error as exc:  # noqa: PERF203
                    errors.append(f"{rid} 的 {key} 不是合法正则: {exc}")
                if key == "pattern" and "(?<" in r[key]:
                    errors.append(f"{rid} 的 pattern 使用了 lookbehind（浏览器兼容性要求禁止）")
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
        for sid in r.get("source_ids", []):
            if sid not in p_source_ids:
                errors.append(f"{rid} 引用了未知平台来源: {sid}")

    for pid in platform_ids:
        if platform_rule_counts[pid] == 0:
            errors.append(f"平台 {pid} 没有任何平台规则")
    for cid in cat_ids:
        if category_rule_counts[cid] == 0:
            errors.append(f"平台类目 {cid} 没有规则")

    if pmeta.get("platform_rule_count") != len(rules):
        errors.append(f"platforms.meta.platform_rule_count={pmeta.get('platform_rule_count')} 与实际 {len(rules)} 不一致")
    if pmeta.get("platform_count") != len(platform_ids):
        errors.append(f"platforms.meta.platform_count={pmeta.get('platform_count')} 与实际 {len(platform_ids)} 不一致")
    if not pmeta.get("disclaimer"):
        errors.append("platforms.meta.disclaimer 不能为空")
    return errors


def validate_industries(data: dict, industries: dict) -> list[str]:
    errors: list[str] = []
    meta = data.get("meta", {})
    imeta = industries.get("meta", {})
    if imeta.get("version") != meta.get("version"):
        errors.append(f"industries.json 版本 {imeta.get('version')} 与 words.json 版本 {meta.get('version')} 不一致")
    levels = {l["id"] for l in data.get("levels", [])}
    cats = {c["id"] for c in data.get("categories", [])}
    source_ids = {s.get("id") for s in meta.get("sources", []) if isinstance(s, dict)}
    base_ids = {r.get("id") for r in data.get("rules", []) if isinstance(r, dict)}
    base_terms = {r.get("term") for r in data.get("rules", []) if isinstance(r, dict)}
    profiles = industries.get("industries", [])
    if not isinstance(profiles, list) or not profiles:
        errors.append("industries.json 缺少 industries 数组")
        return errors
    if imeta.get("industry_count") != len(profiles):
        errors.append(f"industries.json meta.industry_count={imeta.get('industry_count')} 与实际 {len(profiles)} 不一致")
    ids, extra_ids, extra_terms = set(), set(), set()
    extra_total = 0
    for p in profiles:
        if not isinstance(p, dict):
            errors.append("industries.json 存在非对象行业配置")
            continue
        pid = p.get("id")
        for key in ("id", "name", "short", "description", "categories"):
            if not p.get(key):
                errors.append(f"行业 {pid or '?'} 缺少 {key}")
        if pid:
            if pid in ids:
                errors.append(f"行业 id 重复: {pid}")
            ids.add(pid)
        pcats = p.get("categories", [])
        if not isinstance(pcats, list) or not pcats:
            errors.append(f"行业 {pid} 的 categories 必须是非空数组")
        else:
            for c in pcats:
                if c not in cats:
                    errors.append(f"行业 {pid} 引用了未知类目: {c}")
        extras = p.get("extra_rules", [])
        if not isinstance(extras, list):
            errors.append(f"行业 {pid} 的 extra_rules 必须是数组")
            continue
        extra_total += len(extras)
        for r in extras:
            rid = r.get("id")
            for key in ("id", "term", "category", "level", "advice", "basis", "source_ids"):
                if not r.get(key):
                    errors.append(f"行业 {pid} 的专项规则缺少 {key}: {rid or r.get('term')}")
            if rid in extra_ids or rid in base_ids:
                errors.append(f"行业专项规则重复 id: {rid}")
            extra_ids.add(rid)
            term = r.get("term")
            if term in extra_terms or term in base_terms:
                errors.append(f"行业专项规则词条与现有规则重复: {term}")
            extra_terms.add(term)
            if r.get("category") not in cats:
                errors.append(f"{rid} 的行业专项类目无效: {r.get('category')}")
            if r.get("level") not in levels:
                errors.append(f"{rid} 的行业专项等级无效: {r.get('level')}")
            for sid in r.get("source_ids", []):
                if sid not in source_ids:
                    errors.append(f"{rid} 引用了未知来源: {sid}")
            for key in ("pattern", "exclude"):
                if r.get(key):
                    try:
                        re.compile(r[key])
                    except re.error as exc:  # noqa: PERF203
                        errors.append(f"{rid} 的 {key} 不是合法正则: {exc}")
                    if key == "pattern" and "(?<" in r[key]:
                        errors.append(f"{rid} 的 pattern 使用了 lookbehind（浏览器兼容性要求禁止）")
            if "rewrite" in r:
                rw = r["rewrite"]
                if not isinstance(rw, str) or not rw.strip():
                    errors.append(f"{rid} 的 rewrite 必须是非空字符串")
                elif "\n" in rw:
                    errors.append(f"{rid} 的 rewrite 不能包含换行")
                elif "$" in rw and not r.get("pattern"):
                    errors.append(f"{rid} 的 rewrite 使用了 $ 占位符但不是正则规则")
    if imeta.get("extra_rule_count") != extra_total:
        errors.append(f"industries.json meta.extra_rule_count={imeta.get('extra_rule_count')} 与实际 {extra_total} 不一致")
    if not imeta.get("disclaimer"):
        errors.append("industries.json meta.disclaimer 不能为空")
    return errors


def _check_context_regex(label: str, pattern: str) -> list[str]:
    errors: list[str] = []
    try:
        re.compile(pattern)
    except re.error as exc:  # noqa: PERF203
        errors.append(f"{label} 不是合法正则: {exc}")
    if "(?<" in pattern:
        errors.append(f"{label} 使用了 lookbehind（浏览器兼容性要求禁止）")
    if "\n" in pattern:
        errors.append(f"{label} 不能包含换行")
    return errors


def validate_aliases(data: dict) -> list[str]:
    errors = []
    seen = {r["term"].lower() for r in data["rules"] if isinstance(r.get("term"), str)}
    for rule in data["rules"]:
        aliases = rule.get("aliases", [])
        if not isinstance(aliases, list) or (aliases and rule.get("pattern")):
            errors.append(f"{rule.get('id')}：aliases 仅限字面量规则的数组")
            continue
        for alias in aliases:
            if (not isinstance(alias, str) or not re.fullmatch(r"[a-z\u3400-\u9fff]{2,32}", alias)
                    or (not alias[-1].isascii() and any(c.isascii() for c in alias)) or alias in seen):
                errors.append(f"{rule.get('id')}：无效或重复的别名 {alias!r}")
            else:
                seen.add(alias)
    return errors


def validate_context(data: dict) -> list[str]:
    """校验句子级语境识别配置（data.context，可选）。"""
    errors: list[str] = []
    ctx = data.get("context")
    if ctx is None:
        return errors
    if not isinstance(ctx, dict):
        return ["context 必须是对象"]
    cat_ids = {c["id"] for c in data.get("categories", [])}
    cats = ctx.get("categories")
    if not isinstance(cats, list) or not cats:
        errors.append("context.categories 必须是非空数组")
    else:
        for c in cats:
            if c not in cat_ids:
                errors.append(f"context.categories 引用了未知类目: {c}")
    known = {r.get("id") for r in data["rules"]}
    local = ctx.get("local", [])
    if not isinstance(local, list):
        return errors + ["context.local 必须是数组"]
    for entry in local:
        if not isinstance(entry, dict) or not all(entry.get(k) for k in ("id", "label", "before")):
            errors.append("context.local 缺少 id、label 或 before")
            continue
        if not isinstance(entry.get("ids", []), list) or any(i not in known for i in entry.get("ids", [])):
            errors.append("context.local.ids 必须引用已有规则")
        for field in ("before", "after"):
            if field in entry:
                if not isinstance(entry[field], str) or not entry[field].strip():
                    errors.append("context.local." + field + " 必须是非空正则字符串")
                else:
                    errors.extend(_check_context_regex("context.local." + field, entry[field]))
    guard = ctx.get("guard")
    if not isinstance(guard, str) or not guard.strip():
        errors.append("context.guard 必须是非空正则字符串")
    else:
        errors.extend(_check_context_regex("context.guard", guard))
    signals = ctx.get("signals")
    if not isinstance(signals, list) or not signals:
        errors.append("context.signals 必须是非空数组")
        return errors
    seen: set[str] = set()
    for idx, sig in enumerate(signals):
        if not isinstance(sig, dict):
            errors.append(f"context.signals[{idx}] 必须是对象")
            continue
        sid = sig.get("id")
        if not isinstance(sid, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", sid):
            errors.append(f"context.signals[{idx}].id 必须形如 narrative / citation（小写字母开头，仅含小写字母、数字、下划线）")
        elif sid in seen:
            errors.append(f"context.signals id 重复: {sid}")
        else:
            seen.add(sid)
        if not str(sig.get("label") or "").strip():
            errors.append(f"context.signals[{idx}] 缺少 label")
        conditions = 0
        for key in ("sentence_all", "sentence_any"):
            pats = sig.get(key)
            if pats is None:
                continue
            if not isinstance(pats, list) or not all(isinstance(p, str) and p for p in pats):
                errors.append(f"context.signals[{idx}].{key} 必须是非空正则字符串数组")
                continue
            conditions += len(pats)
            for p in pats:
                errors.extend(_check_context_regex(f"context.signals[{idx}].{key}", p))
        before = sig.get("near_before")
        if before is not None:
            if not isinstance(before, str) or not before:
                errors.append(f"context.signals[{idx}].near_before 必须是非空正则字符串")
            else:
                conditions += 1
                errors.extend(_check_context_regex(f"context.signals[{idx}].near_before", before))
        if conditions == 0:
            errors.append(f"context.signals[{idx}] 至少要有一个条件（sentence_all / sentence_any / near_before）")
    return errors


def stats(data: dict, pdata: dict | None = None, idata: dict | None = None) -> str:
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
    if pdata:
        p_by_platform = Counter(p for r in pdata["rules"] for p in r.get("platforms", []))
        p_regex = sum(1 for r in pdata["rules"] if r.get("pattern"))
        p_rewrite = sum(1 for r in pdata["rules"] if r.get("rewrite"))
        lines.append(
            f"平台规则 v{pdata['meta']['version']} · 共 {len(pdata['rules'])} 条（正则 {p_regex} · 改写建议 {p_rewrite}）"
            f" · 覆盖 {len(pdata['platforms'])} 个平台 · 平台来源 {len(pdata.get('sources', []))} 项"
        )
        for p in pdata["platforms"]:
            lines.append(f"  - {p['name']}: {p_by_platform[p['id']]}")
    if idata:
        extra_total = sum(len(p.get("extra_rules", [])) for p in idata.get("industries", []))
        lines.append(
            f"行业模式 v{idata.get('meta', {}).get('version', '?')} · {len(idata.get('industries', []))} 个行业"
            f" · 专项规则 {extra_total} 条（仅在对应行业模式下启用，不改变基础词库数量）"
        )
    return "\n".join(lines)


def payload(data: dict, var_name: str = "ADCHECK_DATA") -> str:
    # 防止 JSON 中出现 </script> 提前闭合
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    raw = raw.replace("</", "<\\/")
    return f"window.{var_name} = {raw};"


def block_pattern(start: str, end: str) -> re.Pattern[str]:
    return re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)


def expected_block(start: str, end: str, content: str) -> str:
    return f"{start}\n{content}\n{end}"


def render_html(html: str, data: dict, engine_src: str, pdata: dict, industries: dict, opencc_src: str) -> str:
    out = html
    for start, end, content in (
        (DATA_START, DATA_END, payload(data, "ADCHECK_DATA")),
        (PLATFORMS_START, PLATFORMS_END, payload(pdata, "ADCHECK_PLATFORMS")),
        (INDUSTRIES_START, INDUSTRIES_END, payload(industries, "ADCHECK_INDUSTRIES")),
        (OPENCC_START, OPENCC_END, opencc_src.strip()),
        (ENGINE_START, ENGINE_END, engine_src.strip()),
    ):
        pat = block_pattern(start, end)
        if not pat.search(out):
            raise SystemExit(f"index.html 中找不到标记 {start} ... {end}")
        out = pat.sub(lambda _m, b=expected_block(start, end, content): b, out, count=1)
    return out


def expected_ext_files(data: dict, engine_src: str, pdata: dict, industries: dict, opencc_src: str) -> dict[Path, str]:
    files = {
        EXT_DATA_PATH: GEN_NOTE + payload(data, "ADCHECK_DATA") + "\n",
        EXT_PLATFORMS_PATH: GEN_NOTE + payload(pdata, "ADCHECK_PLATFORMS") + "\n",
        EXT_INDUSTRIES_PATH: GEN_NOTE + payload(industries, "ADCHECK_INDUSTRIES") + "\n",
        EXT_ENGINE_PATH: GEN_NOTE + engine_src,
        EXT_VENDOR_OPENCC_DIR / "t2cn.js": GEN_NOTE + opencc_src,
    }
    for rel in EXT_VENDOR_FILES:
        if rel == "t2cn.js":
            continue
        files[EXT_VENDOR_OPENCC_DIR / rel] = (ROOT / "vendor" / "opencc-js" / rel).read_text(encoding="utf-8")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只校验与检查同步状态，不改文件")
    args = parser.parse_args()

    data = load_data()
    pdata = load_platforms()
    idata = load_industries()
    t2s = load_t2s()
    errors = (
        validate(data)
        + validate_platforms(data, pdata)
        + validate_industries(data, idata)
        + validate_t2s(t2s)
        + validate_vendor()
        + validate_aliases(data)
        + validate_context(data)
    )
    if errors:
        print("✗ 校验失败：")
        for e in errors[:30]:
            print("  -", e)
        if len(errors) > 30:
            print(f"  ... 另有 {len(errors) - 30} 条")
        return 1

    engine_src = ENGINE_PATH.read_text(encoding="utf-8")
    opencc_src = VENDOR_OPENCC_PATH.read_text(encoding="utf-8")
    html = HTML_PATH.read_text(encoding="utf-8")
    new_html = render_html(html, data, engine_src, pdata, idata, opencc_src)
    ext_files = expected_ext_files(data, engine_src, pdata, idata, opencc_src)

    if args.check:
        print(stats(data, pdata, idata))
        stale: list[str] = []
        if new_html != html:
            stale.append("index.html（内嵌数据、平台规则或引擎与源文件不一致）")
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

    print(stats(data, pdata, idata))
    if changed:
        print("✓ 校验通过，已同步: " + ", ".join(changed))
    else:
        print("✓ 校验通过，所有生成文件已是最新")
    return 0


if __name__ == "__main__":
    sys.exit(main())