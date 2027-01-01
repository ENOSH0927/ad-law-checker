#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广告法违禁词检测器 · 命令行版（纯 Python 标准库，不联网；繁简映射表随仓库分发）。

用法示例：
    python cli/adcheck.py "这款面霜全网最好用，7天见效！"
    python cli/adcheck.py --file 文案.txt
    type 文案.txt | python cli/adcheck.py
    python cli/adcheck.py --file 文案.txt --format json --min-level high
    python cli/adcheck.py --file 文案.txt --rewrite     # 附自动改写稿（机器建议，需人工复核）
    python cli/adcheck.py --file 文案.txt --fail-on high   # CI 用：命中高风险返回退出码 1

词库：data/words.json（与网页版 index.html 共用同一份数据与同一套匹配逻辑）。
"""
from __future__ import annotations

import argparse
import bisect
import csv
import glob
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data" / "words.json"
DEFAULT_PLATFORMS = ROOT / "data" / "platforms.json"
DEFAULT_T2S = ROOT / "data" / "t2s.json"
DEFAULT_INDUSTRIES = ROOT / "data" / "industries.json"

LEVEL_WEIGHT = {"high": 3, "medium": 2, "low": 1}
LEVEL_COLOR = {"high": "\x1b[1;97;41m", "medium": "\x1b[1;30;43m", "low": "\x1b[1;30;46m"}
LEVEL_BADGE_COLOR = {"high": "\x1b[1;31m", "medium": "\x1b[33m", "low": "\x1b[36m"}
EXPLAIN_SCHEMA_VERSION = "1.1"
EXPLAIN_LIMIT = 200  # --explain 中 dropped 明细的最大条数（超出只计数，summary.truncated=true）
SENTENCE_DELIMS = "。！？!?；;\n\r"
CLAUSE_DELIMS = "，,"  # guard 与 near_before 以逗号分句为界（句级标记仍看整句）
CONTEXT_PREFIX_WINDOW = 32  # near_before 只匹配候选之前至多 32 个字符（不跨分句）


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """按句末标点 / 换行切分 text，返回各句 [start, end) 列表（标点归入前一句，覆盖全文）。"""
    spans: list[tuple[int, int]] = []
    start = 0
    for i, ch in enumerate(text):
        if ch in SENTENCE_DELIMS:
            spans.append((start, i + 1))
            start = i + 1
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def _clause_spans(text: str, s_start: int, s_end: int) -> list[tuple[int, int]]:
    """把句子 [s_start, s_end) 按中英文逗号切分为分句，返回各分句 [start, end)（不含逗号本身）。"""
    spans: list[tuple[int, int]] = []
    start = s_start
    for i in range(s_start, s_end):
        if text[i] in CLAUSE_DELIMS:
            spans.append((start, i))
            start = i + 1
    spans.append((start, s_end))
    return spans

CUSTOM_CATEGORY = {
    "id": "custom",
    "name": "自定义词库",
    "advice": "请结合内部合规规范改写。",
    "basis": "用户自定义规则（非官方词库），请自行核实依据。",
    "exemption": "自定义规则由用户自行维护，仅作内部自查参考。",
    "source_ids": [],
}

BATCH_DEFAULT_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm",
    ".srt", ".vtt", ".docx", ".xlsx", ".xml", ".yaml", ".yml",
}
BATCH_SKIP_DIRS = {".git", "node_modules", "vendor", "__pycache__", ".venv", "venv", "dist", "build"}


def _normalize_custom_level(value) -> str:
    s = str(value or "").strip().lower()
    if not s:
        return "medium"
    if s in ("high", "高", "高风险"):
        return "high"
    if s in ("medium", "中", "中风险"):
        return "medium"
    if s in ("low", "低", "提示", "低风险"):
        return "low"
    return ""


CUSTOM_HEADER_ALIASES = {
    "term": {"term", "word", "词条", "词语", "关键词"},
    "level": {"level", "等级", "风险等级"},
    "category": {"category", "类目", "分类"},
    "advice": {"advice", "建议", "改写建议"},
    "rewrite": {"rewrite", "replace", "替换", "建议替换"},
    "basis": {"basis", "依据"},
    "pattern": {"pattern", "regex", "正则"},
    "exclude": {"exclude", "排除", "语境豁免"},
    "id": {"id", "编号"},
}


def _header_field_of(cell: str) -> str:
    c = str(cell or "").strip().lower()
    for field, aliases in CUSTOM_HEADER_ALIASES.items():
        if c in aliases:
            return field
    return ""


def _normalize_custom_rule(raw, label: str, errors: list[str]) -> dict | None:
    if not isinstance(raw, dict):
        errors.append(f"{label}：不是有效的规则对象")
        return None
    term = str(raw.get("term") or raw.get("word") or raw.get("词条") or "").strip()
    pattern = str(raw.get("pattern") or "").strip()
    if not term and not pattern:
        errors.append(f"{label}：缺少词条（term）或正则（pattern）")
        return None
    level = _normalize_custom_level(raw.get("level", raw.get("等级")))
    if not level:
        errors.append(f"{label}：等级只能是 high / medium / low（或 高风险 / 中风险 / 提示）")
        return None
    category = str(raw.get("category") or raw.get("类目") or "custom").strip() or "custom"
    advice = str(raw.get("advice") if raw.get("advice") is not None else raw.get("改写建议") or "").strip()
    rewrite_raw = raw.get("rewrite") if raw.get("rewrite") is not None else raw.get("建议替换")
    rewrite = str(rewrite_raw or "").strip()
    basis = str(raw.get("basis") if raw.get("basis") is not None else raw.get("依据") or "").strip()
    exclude_raw = raw.get("exclude") if raw.get("exclude") is not None else raw.get("语境豁免")
    exclude = str(exclude_raw or "").strip()
    if "\n" in rewrite or "\r" in rewrite:
        errors.append(f"{label}：改写建议不能包含换行")
        return None
    if pattern:
        if "(?<" in pattern:
            errors.append(f"{label}：正则不支持 lookbehind（避免跨浏览器不兼容）")
            return None
        try:
            re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            errors.append(f"{label}：正则格式错误（{exc}）")
            return None
    if exclude:
        try:
            re.compile(exclude, re.IGNORECASE)
        except re.error as exc:
            errors.append(f"{label}：语境豁免正则格式错误（{exc}）")
            return None
    rule = {
        "term": term or pattern,
        "category": category,
        "level": level,
        "advice": advice or CUSTOM_CATEGORY["advice"],
        "basis": basis or CUSTOM_CATEGORY["basis"],
    }
    if raw.get("id"):
        rule["id"] = str(raw.get("id")).strip()
    if pattern:
        rule["pattern"] = pattern
    if exclude:
        rule["exclude"] = exclude
    if rewrite:
        rule["rewrite"] = rewrite
    return rule


def parse_custom_rules_text(text: str) -> tuple[list[dict], list[str]]:
    """解析自定义词库：JSON 数组 / {rules:[...]}、CSV/TSV/竖线分隔（可带表头）或每行一个词条。"""
    errors: list[str] = []
    raw_items: list[tuple[object, str]] = []
    rules: list[dict] = []
    s = str(text or "").lstrip("\ufeff").strip()
    if not s:
        return rules, errors
    if s[0] in "[{":
        try:
            return parse_custom_rules_obj(json.loads(s))
        except json.JSONDecodeError as exc:
            return [], [f"JSON 解析失败：{exc}"]
    lines = [ln.strip() for ln in s.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return rules, errors
    probe = lines[0]
    delim = "\t" if "\t" in probe else ("," if "," in probe else ("|" if "|" in probe else ""))
    if not delim:
        for idx, line in enumerate(lines, 1):
            raw_items.append(({"term": line}, f"第 {idx} 行"))
    else:
        rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim))
        header_map = None
        if rows:
            fields = [_header_field_of(c) for c in rows[0]]
            if "term" in fields:
                header_map = fields
                rows = rows[1:]
                start_row = 2
            else:
                start_row = 1
        else:
            start_row = 1
        order = ["term", "level", "rewrite", "category", "advice", "basis", "pattern", "exclude"]
        for i, cells in enumerate(rows):
            if not any(str(c).strip() for c in cells):
                continue
            obj = {}
            if header_map:
                for idx, field in enumerate(header_map):
                    if field and idx < len(cells):
                        obj[field] = cells[idx]
            else:
                for idx, field in enumerate(order):
                    if idx < len(cells):
                        obj[field] = cells[idx]
            raw_items.append((obj, f"第 {i + start_row} 行"))
    seen_terms: set[str] = set()
    for item, label in raw_items:
        clean = _normalize_custom_rule(item, label, errors)
        if not clean:
            continue
        if not clean.get("pattern"):
            key = clean["term"].lower()
            if key in seen_terms:
                errors.append(f"{label}：词条重复「{clean['term']}」，已跳过")
                continue
            seen_terms.add(key)
        rules.append(clean)
    return rules, errors


def parse_custom_rules_obj(obj) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    raw_items: list[tuple[object, str]] = []
    if isinstance(obj, list):
        raw_items = [(item, f"第 {i + 1} 条") for i, item in enumerate(obj)]
    elif isinstance(obj, dict) and isinstance(obj.get("rules"), list):
        raw_items = [(item, f"第 {i + 1} 条") for i, item in enumerate(obj["rules"])]
    elif isinstance(obj, dict):
        raw_items = [(obj, "第 1 条")]
    else:
        return [], ["自定义词库格式不正确：应为 JSON 数组、{ rules: [...] }、CSV 或每行一个词条"]
    rules: list[dict] = []
    seen_terms: set[str] = set()
    for item, label in raw_items:
        clean = _normalize_custom_rule(item, label, errors)
        if not clean:
            continue
        if not clean.get("pattern"):
            key = clean["term"].lower()
            if key in seen_terms:
                errors.append(f"{label}：词条重复「{clean['term']}」，已跳过")
                continue
            seen_terms.add(key)
        rules.append(clean)
    return rules, errors


def read_document(path: Path) -> str:
    """读取待检测文件：文本编码自动回退 UTF-8 / GB18030；.docx / .xlsx 用标准库解析。"""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
        root = ET.fromstring(xml)
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs: list[str] = []
        for p in root.iter(ns + "p"):
            texts = [t.text or "" for t in p.iter(ns + "t")]
            if texts:
                paragraphs.append("".join(texts))
        return "\n".join(paragraphs)
    if suffix == ".xlsx":
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
                for si in root.iter(ns + "si"):
                    shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
            rows_out: list[str] = []
            sheet_files = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            for sheet in sheet_files:
                root = ET.fromstring(zf.read(sheet))
                for row in root.iter(ns + "row"):
                    vals: list[str] = []
                    for cell in row.iter(ns + "c"):
                        ctype = cell.get("t", "")
                        if ctype == "inlineStr":
                            val = "".join(t.text or "" for t in cell.iter(ns + "t"))
                        else:
                            v_el = cell.find(ns + "v")
                            val = v_el.text if v_el is not None and v_el.text else ""
                            if ctype == "s" and val.isdigit() and int(val) < len(shared):
                                val = shared[int(val)]
                        vals.append(str(val))
                    if any(v.strip() for v in vals):
                        rows_out.append("\t".join(vals))
            return "\n".join(rows_out)
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw.decode("gb18030")
        except UnicodeDecodeError:
            return raw.decode("utf-8", errors="replace")


def load_custom_rules(paths: list[str] | None) -> tuple[list[dict], list[str]]:
    rules: list[dict] = []
    errors: list[str] = []
    for raw_path in paths or []:
        p = Path(raw_path)
        if not p.exists():
            errors.append(f"找不到自定义词库文件：{raw_path}")
            continue
        try:
            text = read_document(p)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"读取自定义词库失败：{raw_path}（{exc}）")
            continue
        parsed, errs = parse_custom_rules_text(text)
        rules.extend(parsed)
        errors.extend(f"{raw_path}：{e}" for e in errs)
    seen: set[str] = set()
    unique: list[dict] = []
    for r in rules:
        key = ("p:" + r["pattern"]) if r.get("pattern") else ("t:" + r["term"].lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(r)
    return unique, errors



def enable_windows_ansi() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        pass


# 全角字母 / 数字 / 常见符号 → 半角；保留中文全角标点（，。！？：；（）等），避免改变正则规则的排除语境
FULLWIDTH_MAP = {
    "％": "%", "＋": "+", "－": "-", "．": ".", "／": "/",
    "＝": "=", "＄": "$", "＆": "&", "＜": "<", "＞": ">",
    "＠": "@", "＿": "_", "　": " ",
}


def normalize_width_char(ch: str) -> str:
    cp = ord(ch)
    if 0xFF10 <= cp <= 0xFF19 or 0xFF21 <= cp <= 0xFF3A or 0xFF41 <= cp <= 0xFF5A:
        return chr(cp - 0xFEE0)
    return FULLWIDTH_MAP.get(ch, ch)


class TextNormalizer:
    """文本归一化：繁体/异体字 → 简体（data/t2s.json，由 opencc-js 生成）+ 全角字母数字/符号 → 半角。

    只使用 Python 标准库，不引入第三方包。返回归一化文本以及每个字符对应的原文起止下标，
    用于把匹配位置映射回原文（高亮、改写稿都基于原文下标）。
    """

    def __init__(self, map_path: Path | None = None, enabled: bool = True):
        self.enabled = bool(enabled)
        self.t2s: dict[str, str] = {}
        self.has_t2s = False
        if not self.enabled:
            return
        path = map_path or DEFAULT_T2S
        try:
            with open(path, encoding="utf-8") as f:
                payload = json.load(f)
            data = payload.get("map", {})
            if isinstance(data, dict):
                self.t2s = {str(k): str(v) for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}
                self.has_t2s = bool(self.t2s)
        except (OSError, json.JSONDecodeError):
            self.t2s = {}

    @property
    def method(self) -> str:
        if self.has_t2s:
            return "opencc-js 繁简单字表 + 全角转半角"
        return "全角转半角归一化"

    def normalize(self, text: str) -> tuple[str, list[int], list[int]]:
        if not self.enabled:
            return text, list(range(len(text))), list(range(1, len(text) + 1))
        out: list[str] = []
        starts: list[int] = []
        ends: list[int] = []
        table = self.t2s
        for i, ch in enumerate(text):
            mapped = normalize_width_char(table.get(ch, ch))
            for c in mapped:
                out.append(c)
                starts.append(i)
                ends.append(i + 1)
        return "".join(out), starts, ends


class Engine:
    """加载词库并执行匹配。规则与网页版保持一致（法源规则 + 平台规则 + v0.4 归一化 + v0.5 行业/自定义）。"""

    def __init__(
        self,
        data: dict,
        platform_data: dict | None = None,
        normalize: bool = True,
        t2s_path: Path | None = None,
        industries_data: dict | None = None,
        custom_rules: list[dict] | None = None,
    ):
        self.meta = data.get("meta", {})
        self.levels = {l["id"]: l for l in data.get("levels", [])}
        self.categories = {c["id"]: c for c in data.get("categories", [])}
        self.rules = data.get("rules", [])
        self.compiled = self._compile(self.rules)
        self.by_id = {r["id"]: r for r in self.rules}
        self.context = self._compile_context(data.get("context"))
        self.normalizer = TextNormalizer(t2s_path, enabled=normalize) if normalize else None

        platform_data = platform_data or {}
        self.platform_meta = platform_data.get("meta", {})
        self.platforms = {p["id"]: p for p in platform_data.get("platforms", [])}
        self.platform_categories = {c["id"]: c for c in platform_data.get("categories", [])}
        self.platform_rules = platform_data.get("rules", [])
        self.platform_sources = [s for s in platform_data.get("sources", []) if isinstance(s, dict)]
        self.platform_compiled = self._compile(self.platform_rules)
        self.platform_by_id = {r["id"]: r for r in self.platform_rules}

        # v0.5 行业模式
        industries_data = industries_data or {}
        profiles = industries_data.get("industries", []) if isinstance(industries_data, dict) else []
        self.industries: dict[str, dict] = {}
        self.industry_rules: dict[str, list[dict]] = {}
        self.industry_compiled: dict[str, list[dict]] = {}
        used_ids = set(self.by_id) | set(self.platform_by_id)
        for profile in profiles:
            if not isinstance(profile, dict) or not profile.get("id"):
                continue
            pid = profile["id"]
            self.industries[pid] = profile
            extras: list[dict] = []
            for r in profile.get("extra_rules", []) or []:
                if not isinstance(r, dict):
                    continue
                rr = dict(r)
                rr["industry"] = pid
                rr["industry_name"] = profile.get("name") or profile.get("short") or pid
                extras.append(rr)
                if rr.get("id"):
                    used_ids.add(rr["id"])
            self.industry_rules[pid] = extras
            cats = set(profile.get("categories", []) or [])
            base = [r for r in self.rules if r.get("category") in cats]
            self.industry_compiled[pid] = self._compile(extras) + self._compile(base)
            for r in extras:
                if r.get("id"):
                    self.by_id[r["id"]] = r

        # v0.5 自定义词库（始终参与检测；同位置命中优先于基础词库）
        self.custom_rules: list[dict] = []
        seq = 0
        for idx, raw in enumerate(custom_rules or []):
            errors: list[str] = []
            clean = _normalize_custom_rule(raw, f"自定义规则 {idx + 1}", errors)
            if not clean:
                continue
            rid = clean.get("id") or ""
            if not rid or rid in used_ids:
                while True:
                    seq += 1
                    rid = f"custom-{seq:03d}"
                    if rid not in used_ids:
                        break
            used_ids.add(rid)
            clean["id"] = rid
            clean["custom"] = True
            clean["category"] = clean.get("category") or "custom"
            clean["source_ids"] = []
            self.custom_rules.append(clean)
            self.by_id[rid] = clean
        self.custom_compiled = self._compile(self.custom_rules)

    @staticmethod
    def _compile(rules: list[dict]) -> list[dict]:
        compiled = []
        for rule in rules:
            pattern = rule.get("pattern")
            compiled.append(
                {
                    "rule": rule,
                    "regex": re.compile(pattern, re.IGNORECASE) if pattern else None,
                    "lower": None if pattern else rule["term"].replace("İ", "I").lower(),
                    "exclude": re.compile(rule["exclude"], re.IGNORECASE) if rule.get("exclude") else None,
                }
            )
        return compiled

    @staticmethod
    def _compile_context(config: dict | None) -> dict | None:
        """编译 data/words.json 的 context 配置（句子级语境识别）；缺省或空信号时关闭。"""
        if not isinstance(config, dict):
            return None
        signals = []
        for item in config.get("signals") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            signals.append(
                {
                    "id": item["id"],
                    "label": item.get("label") or item["id"],
                    "all": [re.compile(p, re.IGNORECASE) for p in (item.get("sentence_all") or [])],
                    "any": [re.compile(p, re.IGNORECASE) for p in (item.get("sentence_any") or [])],
                    "before": re.compile(item["near_before"], re.IGNORECASE) if item.get("near_before") else None,
                }
            )
        if not signals:
            return None
        return {
            "categories": set(config.get("categories") or []),
            "guard": re.compile(config["guard"], re.IGNORECASE) if config.get("guard") else None,
            "local": [dict(s, before=re.compile(s["before"]), after=re.compile(s.get("after", "")))
                      for s in config.get("local", [])],
            "signals": signals,
        }

    def _context_sentence(
        self,
        scan_text: str,
        s_start: int,
        s_end: int,
        cache: dict[tuple[int, int], tuple[list[dict], list[tuple[int, int]]]],
    ) -> tuple[list[dict], list[tuple[int, int]]]:
        """按句子缓存：返回句子级条件满足的信号列表与该句的逗号分句列表（不含 guard 判断）。"""
        key = (s_start, s_end)
        if key in cache:
            return cache[key]
        ctx = self.context
        sentence = scan_text[s_start:s_end]
        matched = [
            sig
            for sig in ctx["signals"]
            if all(rx.search(sentence) is not None for rx in sig["all"])
            and (not sig["any"] or any(rx.search(sentence) for rx in sig["any"]))
        ]
        entry = (matched, _clause_spans(scan_text, s_start, s_end))
        cache[key] = entry
        return entry

    def _context_signal(
        self,
        rule: dict,
        scan_text: str,
        start: int,
        end: int,
        spans: list[tuple[int, int]],
        cache: dict[tuple[int, int], tuple[list[dict], list[tuple[int, int]]]],
    ) -> tuple[dict, int, int] | None:
        """判断候选所在句子是否属于非广告语境；命中则返回 (信号, 句子起, 句子止)，否则 None。"""
        ctx = self.context
        if ctx is None:
            return None
        idx = bisect.bisect_right(spans, (start, len(scan_text) + 1)) - 1
        s_start, s_end = spans[max(idx, 0)]
        fallback = None
        if not rule.get("custom") and not rule.get("platforms"):
            for local in ctx["local"]:
                if "ids" in local and rule["id"] not in local["ids"]:
                    continue
                if (local["before"].search(scan_text[max(s_start, start - 64):start])
                        and local["after"].search(scan_text[end:end + 16])):
                    fallback = local, s_start, s_end
                    break
        if rule["category"] not in ctx["categories"]:
            return fallback
        signals, clauses = self._context_sentence(scan_text, s_start, s_end, cache)
        if not signals:
            return fallback
        cidx = bisect.bisect_right(clauses, (start, len(scan_text) + 1)) - 1
        c_start, c_end = clauses[max(cidx, 0)]
        clause = scan_text[c_start:c_end]
        if ctx["guard"] is not None and ctx["guard"].search(clause):
            return fallback
        prefix = scan_text[max(c_start, start - CONTEXT_PREFIX_WINDOW):start]
        for sig in signals:
            if sig["before"] is not None and not sig["before"].search(prefix):
                continue
            return sig, s_start, s_end
        return fallback

    @classmethod
    def from_file(
        cls,
        path: Path,
        platform_path: Path | None = None,
        normalize: bool = True,
        t2s_path: Path | None = None,
        industries_path: Path | None = DEFAULT_INDUSTRIES,
        custom_rules: list[dict] | None = None,
    ) -> "Engine":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        pdata = None
        if platform_path is not None and platform_path.exists():
            with open(platform_path, encoding="utf-8") as f:
                pdata = json.load(f)
        idata = None
        if industries_path is not None and Path(industries_path).exists():
            try:
                with open(industries_path, encoding="utf-8") as f:
                    idata = json.load(f)
            except (OSError, json.JSONDecodeError):
                idata = None
        return cls(data, pdata, normalize=normalize, t2s_path=t2s_path, industries_data=idata, custom_rules=custom_rules)

    def category_of(self, rule: dict) -> dict:
        if rule.get("category") == "custom" and "custom" not in self.categories and "custom" not in self.platform_categories:
            return dict(CUSTOM_CATEGORY)
        return (
            self.categories.get(rule["category"])
            or self.platform_categories.get(rule["category"])
            or (dict(CUSTOM_CATEGORY) if rule.get("custom") else {})
        )

    def advice_of(self, rule: dict) -> str:
        return rule.get("advice") or self.category_of(rule).get("advice", "")

    def basis_of(self, rule: dict) -> str:
        return rule.get("basis") or self.category_of(rule).get("basis", "")

    def exemption_of(self, rule: dict) -> str:
        return self.category_of(rule).get("exemption", "")

    def platforms_of(self, rule: dict) -> list[dict]:
        return [self.platforms[pid] for pid in rule.get("platforms", []) if pid in self.platforms]

    def rewrite_of(self, rule: dict) -> str:
        val = rule.get("rewrite")
        return val if isinstance(val, str) else ""

    def expand_rewrite(self, rule: dict, matched_text: str) -> str:
        """展开 rewrite 模板中的 $1…$9（从正则规则命中文本中取捕获组）。"""
        tpl = self.rewrite_of(rule)
        if not tpl or not rule.get("pattern") or "$" not in tpl:
            return tpl
        try:
            m = re.search(rule["pattern"], matched_text or "", re.IGNORECASE)
            if m:
                tpl = re.sub(r"\$(\d)", lambda mm: (m.group(int(mm.group(1))) or "") if int(mm.group(1)) <= (m.lastindex or 0) else "", tpl)
        except re.error:
            pass
        return tpl

    def build_rewrite(self, text: str, matches: list[dict]) -> dict:
        """按命中位置把文案中的违禁词替换为建议表述，未覆盖处原样保留。"""
        segments: list[dict] = []
        out: list[str] = []
        pos = 0
        replaced = 0
        unresolved = 0
        for m in matches:
            if m["start"] < pos:
                continue
            if m["start"] > pos:
                plain = text[pos: m["start"]]
                segments.append({"kind": "plain", "text": plain})
                out.append(plain)
            rw = self.expand_rewrite(m["rule"], m.get("matched_text") or m["text"])
            if rw:
                segments.append({"kind": "replaced", "text": rw, "original": m["text"], "rule_id": m["rule"]["id"]})
                out.append(rw)
                replaced += 1
            else:
                segments.append({"kind": "unresolved", "text": m["text"], "original": m["text"], "rule_id": m["rule"]["id"]})
                out.append(m["text"])
                unresolved += 1
            pos = m["end"]
        if pos < len(text):
            tail = text[pos:]
            segments.append({"kind": "plain", "text": tail})
            out.append(tail)
        return {
            "text": "".join(out),
            "replaced": replaced,
            "unresolved": unresolved,
            "segments": segments,
        }

    def sources_for_rule(self, rule: dict) -> list[dict]:
        if rule.get("custom"):
            return []
        if rule.get("source_ids"):
            wanted = set(rule.get("source_ids") or [])
        else:
            wanted = set(self.category_of(rule).get("source_ids", []) or [])
        if not wanted:
            return []
        pool = list(self.meta.get("sources", [])) + self.platform_sources
        out = []
        seen = set()
        for s in pool:
            if isinstance(s, dict) and s.get("id") in wanted and s.get("id") not in seen:
                seen.add(s["id"])
                out.append(s)
        return out

    def source_by_id(self, sid: str) -> dict | None:
        for s in list(self.meta.get("sources", [])) + self.platform_sources:
            if isinstance(s, dict) and s.get("id") == sid:
                return s
        return None

    def _scan(
        self,
        text: str,
        min_level: str,
        categories: list[str] | None,
        compiled: list[dict],
        platforms: set[str] | None = None,
        trace: dict | None = None,
    ) -> list[dict]:
        if not text:
            return []
        use_norm = self.normalizer is not None and self.normalizer.enabled
        if use_norm:
            scan_text, starts, ends = self.normalizer.normalize(text)
        else:
            scan_text, starts, ends = text, None, None
        if not scan_text:
            return []
        min_w = LEVEL_WEIGHT[min_level]
        cat_set = set(categories) if categories else None
        # 补充扫描保留原文坐标，正则和含空格词条仍按原文匹配。
        gap = re.compile(r"[a-zA-Z\u3400-\u9fff](?:[\u200b-\u200d\u2060\ufeff]+|[ \u3000\u00a0·*_\-\u200b-\u200d\u2060\ufeff]{1,3})(?=[a-zA-Z\u3400-\u9fff])")
        offsets = []
        cursor = 0
        compact = ""
        if use_norm:
            for hit in gap.finditer(scan_text):
                offsets.extend(range(cursor, hit.start() + 1))
                cursor = hit.end()
            if cursor:
                offsets.extend(range(cursor, len(scan_text)))
                compact = "".join(scan_text[i] for i in offsets)
        alias_text = (compact or scan_text).translate(
            str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
        ) if use_norm else ""
        boundary = re.compile(r"[a-zA-Z0-9_./@-]")
        cut = re.compile(r"[，,。！？!?；;\r\n]")
        promo = re.compile(r"本品|这款|限时|抢购|下单|促销|到手|优惠|特惠|全网|热卖|承诺|保证")

        def valid_code(alias, a, b):
            if alias[0].isascii() and a and boundary.match(scan_text[a - 1]):
                return False
            if boundary.match(scan_text[b:b + 1]):
                return False
            before = cut.split(scan_text[max(0, a - 12):a])[-1]
            after = cut.split(scan_text[b:b + 12])[0]
            if (re.search(r'(?:型号|编号|代号|编码|货号|文件名|变量名|项目名)(?:为|是|叫|[:：])?[ “「"]*$', before)
                    or re.match(r'[ ”」"]*(?:是|为|作为)?(?:项目|产品|内部)?(?:代号|型号|编号|编码|文件名)', after)):
                return False
            return len(alias) > 3 or promo.search(before) or promo.search(after)

        # Keep offsets stable when lowercasing U+0130.
        lower_text = scan_text.replace("İ", "I").lower()
        candidates = []

        def orig_span(ns: int, ne: int) -> tuple[int, int]:
            if starts is not None and ends is not None and ne > ns:
                return starts[ns], ends[ne - 1]
            return ns, ne

        def record_dropped(entry: dict) -> None:
            if trace is not None and len(trace["dropped"]) < EXPLAIN_LIMIT:
                trace["dropped"].append(entry)

        skipped = trace["skipped"] if trace is not None else None
        for item in compiled:
            rule = item["rule"]
            if LEVEL_WEIGHT[rule["level"]] < min_w:
                if skipped is not None:
                    skipped["level"] += 1
                continue
            if cat_set is not None and rule["category"] not in cat_set:
                if skipped is not None:
                    skipped["category"] += 1
                continue
            if platforms is not None and rule.get("platforms") and not (set(rule["platforms"]) & platforms):
                if skipped is not None:
                    skipped["platform"] += 1
                continue
            if item["regex"] is None:
                term = item["lower"]
                if not term:
                    continue
                if use_norm:
                    for alias in rule.get("aliases", []):
                        pos = alias_text.find(alias)
                        while pos >= 0:
                            last = pos + len(alias) - 1
                            a = offsets[pos] if compact else pos
                            b = offsets[last] + 1 if compact else last + 1
                            if not (alias == "木艮治" and scan_text[b:b+1] == "疗") and (
                                    not alias[-1].isascii() or valid_code(alias, a, b)):
                                candidates.append({"start": a, "end": b, "rule": rule,
                                                   "exclude": item["exclude"], "compact_term": rule["term"],
                                                   "confidence": "low" if alias[-1].isascii() else "medium"})
                            pos = alias_text.find(alias, pos + 1)
                if compact and re.fullmatch(r"[\u3400-\u9fff]{2,}", term):
                    pos = compact.find(term)
                    while pos >= 0:
                        left, right = offsets[pos], offsets[pos + len(term) - 1] + 1
                        if right - left > len(term):
                            candidates.append({"start": left, "end": right, "rule": rule,
                                               "exclude": item["exclude"], "compact_term": term})
                        pos = compact.find(term, pos + 1)
                start = 0
                while True:
                    idx = lower_text.find(term, start)
                    if idx == -1:
                        break
                    candidates.append(
                        {"start": idx, "end": idx + len(term), "rule": rule, "exclude": item["exclude"]}
                    )
                    start = idx + len(term)
            else:
                for m in item["regex"].finditer(scan_text):
                    if m.end() == m.start():
                        continue
                    candidates.append(
                        {"start": m.start(), "end": m.end(), "rule": rule, "exclude": item["exclude"]}
                    )
        if trace is not None:
            trace["candidates"] += len(candidates)

        # 语境豁免（exclude）与句子级语境识别（context）
        ctx_spans = _sentence_spans(scan_text) if self.context is not None else None
        ctx_cache: dict[tuple[int, int], tuple[list[dict], list[tuple[int, int]]]] = {}
        kept = []
        for cand in candidates:
            ex = cand["exclude"]
            if ex is not None:
                ctx_start = max(0, cand["start"] - 10)
                ctx_end = min(len(scan_text), cand["end"] + 12)
                ctx = scan_text[ctx_start:ctx_end]
                if ex.search(ctx) or (compact and ex.search(gap.sub(lambda m: m[0][0], ctx))):
                    if trace is not None:
                        trace["dropped_exclude"] += 1
                        os_, oe = orig_span(cand["start"], cand["end"])
                        cs, ce = orig_span(ctx_start, ctx_end)
                        record_dropped(
                            {
                                "rule_id": cand["rule"]["id"],
                                "term": cand["rule"]["term"],
                                "start": os_,
                                "end": oe,
                                "text": text[os_:oe],
                                "reason": "exclude",
                                "exclude_pattern": ex.pattern,
                                "context": text[cs:ce],
                                "context_start": cs,
                                "context_end": ce,
                            }
                        )
                    continue
            sig_info = (
                self._context_signal(cand["rule"], scan_text, cand["start"], cand["end"], ctx_spans, ctx_cache)
                if ctx_spans is not None
                else None
            )
            if sig_info is not None:
                sig, s_start, s_end = sig_info
                if trace is not None:
                    trace["dropped_context"] += 1
                    os_, oe = orig_span(cand["start"], cand["end"])
                    cs, ce = orig_span(s_start, s_end)
                    record_dropped(
                        {
                            "rule_id": cand["rule"]["id"],
                            "term": cand["rule"]["term"],
                            "start": os_,
                            "end": oe,
                            "text": text[os_:oe],
                            "reason": "context",
                            "signal": sig["id"],
                            "signal_label": sig["label"],
                            "sentence": text[cs:ce],
                            "sentence_start": cs,
                            "sentence_end": ce,
                        }
                    )
                continue
            kept.append(cand)

        # 重叠消解：更长、等级更高、更靠前优先
        kept.sort(
            key=lambda c: (
                -(c["end"] - c["start"]),
                -LEVEL_WEIGHT[c["rule"]["level"]],
                c["start"],
            )
        )
        chosen: list[dict] = []
        for cand in kept:
            winner = None
            for c in chosen:
                if cand["end"] <= c["start"] or cand["start"] >= c["end"]:
                    continue
                winner = c
                break
            if winner is None:
                chosen.append(cand)
                continue
            if trace is not None:
                trace["dropped_overlap"] += 1
                os_, oe = orig_span(cand["start"], cand["end"])
                record_dropped(
                    {
                        "rule_id": cand["rule"]["id"],
                        "term": cand["rule"]["term"],
                        "start": os_,
                        "end": oe,
                        "text": text[os_:oe],
                        "reason": "overlap",
                        "winner": winner["rule"]["id"],
                    }
                )

        chosen.sort(key=lambda c: c["start"])
        for m in chosen:
            ns, ne = m["start"], m["end"]
            matched = m.pop("compact_term", None) or scan_text[ns:ne]
            if starts is not None and ends is not None:
                m["start"], m["end"] = starts[ns], ends[ne - 1]
            m["text"] = text[m["start"]: m["end"]]
            m["matched_text"] = matched
            left = scan_text[max(0, ns - 64):ns]
            right = scan_text[ne:ne + 64]
            if (re.search(r'(?:不|未|无|无法|不能|不会|并非|禁止|不得|拒绝)(?:保证|承诺|宣称|提供|是|能|可)?[ 　]*$', left) or re.search(r'^[^。！？?!；;\r\n]{0,48}[？?]', right)
                    or (re.search(r'[“「『"‘][^”」』"’\r\n]*$', left) and re.search(r'^[^“「『"‘\r\n]*[”」』"’]', right))
                    or (matched == "最好" and re.match(r"^ *的? *(?:朋友|同学|伙伴)", right))):
                m.setdefault("confidence", "medium")
            m.setdefault("confidence", "high")
            m["review_required"] = m["confidence"] != "high"
            if m["review_required"]:
                label = "低" if m["confidence"] == "low" else "中"
                advice = f"识别可信度{label}，保留原文，请人工复核。" + m["rule"].get("advice", "")
                m["rule"] = dict(m["rule"], rewrite="", review_required=True, advice=advice)
            if matched != m["text"]:
                m["normalized"] = True
        if trace is not None:
            trace["kept"] += len(chosen)
        return chosen

    def find_matches(
        self,
        text: str,
        min_level: str = "low",
        categories: list[str] | None = None,
        industry: str | None = None,
    ) -> list[dict]:
        base = self.industry_compiled.get(industry, self.compiled) if industry else self.compiled
        return self._scan(text, min_level, categories, self.custom_compiled + list(base))

    def find_platform_matches(
        self,
        text: str,
        min_level: str = "low",
        categories: list[str] | None = None,
        platforms: list[str] | None = None,
        industry: str | None = None,
    ) -> list[dict]:
        platform_set = set(platforms) if platforms else None
        compiled = self.platform_compiled
        profile = self.industries.get(industry) if industry else None
        if profile and profile.get("platform_categories"):
            allowed = set(profile["platform_categories"])
            compiled = [c for c in compiled if c["rule"].get("category") in allowed]
        return self._scan(text, min_level, categories, compiled, platform_set)

    @staticmethod
    def _new_trace() -> dict:
        return {
            "candidates": 0,
            "kept": 0,
            "dropped_exclude": 0,
            "dropped_context": 0,
            "dropped_overlap": 0,
            "skipped": {"level": 0, "category": 0, "platform": 0},
            "dropped": [],
        }

    def explain(
        self,
        text: str,
        min_level: str = "low",
        categories: list[str] | None = None,
        platforms: list[str] | None = None,
        platform_categories: list[str] | None = None,
        industry: str | None = None,
    ) -> dict:
        """返回匹配过程的解释（诊断视图，不构成法律结论）。

        platforms 为 None 或空列表时不检测平台规则（对应 CLI 的 --no-platform）；
        非空时只检测这些平台，platform_categories 用于过滤平台规则类目（与 CLI 行为一致）。
        """
        text = text or ""
        nat_trace = self._new_trace()
        plat_trace = self._new_trace()
        base = self.industry_compiled.get(industry, self.compiled) if industry else self.compiled
        nat_matches = self._scan(
            text, min_level, categories, self.custom_compiled + list(base), trace=nat_trace
        )
        plat_matches: list[dict] = []
        if platforms and self.platform_compiled:
            pcompiled = self.platform_compiled
            profile = self.industries.get(industry) if industry else None
            if profile and profile.get("platform_categories"):
                allowed = set(profile["platform_categories"])
                pcompiled = [c for c in pcompiled if c["rule"].get("category") in allowed]
            plat_matches = self._scan(
                text, min_level, platform_categories, pcompiled, set(platforms), trace=plat_trace
            )
        kept = [
            {
                "rule_id": m["rule"]["id"],
                "term": m["rule"]["term"],
                "start": m["start"],
                "end": m["end"],
                "text": m["text"],
                "scope": "national",
            }
            for m in nat_matches
        ] + [
            {
                "rule_id": m["rule"]["id"],
                "term": m["rule"]["term"],
                "start": m["start"],
                "end": m["end"],
                "text": m["text"],
                "scope": "platform",
            }
            for m in plat_matches
        ]
        kept.sort(key=lambda x: (x["start"], 0 if x["scope"] == "national" else 1, x["end"], x["rule_id"]))
        dropped: list[dict] = []
        for scope, tr in (("national", nat_trace), ("platform", plat_trace)):
            for item in tr["dropped"]:
                item["scope"] = scope
                dropped.append(item)
        dropped.sort(key=lambda d: (d["start"], d["end"], d["rule_id"], d["reason"]))
        total_dropped = (
            nat_trace["dropped_exclude"] + plat_trace["dropped_exclude"]
            + nat_trace["dropped_context"] + plat_trace["dropped_context"]
            + nat_trace["dropped_overlap"] + plat_trace["dropped_overlap"]
        )
        if len(dropped) > EXPLAIN_LIMIT:
            dropped = dropped[:EXPLAIN_LIMIT]
        return {
            "schema_version": EXPLAIN_SCHEMA_VERSION,
            "summary": {
                "candidates": nat_trace["candidates"] + plat_trace["candidates"],
                "kept": len(kept),
                "dropped_exclude": nat_trace["dropped_exclude"] + plat_trace["dropped_exclude"],
                "dropped_context": nat_trace["dropped_context"] + plat_trace["dropped_context"],
                "dropped_overlap": nat_trace["dropped_overlap"] + plat_trace["dropped_overlap"],
                "skipped": {
                    key: nat_trace["skipped"][key] + plat_trace["skipped"][key]
                    for key in ("level", "category", "platform")
                },
                "truncated": total_dropped > len(dropped),
            },
            "kept": kept,
            "dropped": dropped,
        }

    def summarize(self, matches: list[dict]) -> dict:
        by_level = {"high": 0, "medium": 0, "low": 0}
        by_category: Counter = Counter()
        for m in matches:
            by_level[m["rule"]["level"]] = by_level.get(m["rule"]["level"], 0) + 1
            by_category[m["rule"]["category"]] += 1
        return {
            "total": len(matches),
            "unique_rules": len({m["rule"]["id"] for m in matches}),
            "category_count": len(by_category),
            "by_level": by_level,
            "by_category": dict(sorted(by_category.items(), key=lambda kv: -kv[1])),
        }


def _decode_text(raw: bytes) -> str:
    """把字节解码为文本：UTF-16（带 BOM）→ UTF-8（含 BOM）→ GB18030，均失败时用替换符兜底。

    Windows 管道里中文的编码取决于调用方（cmd 透传文件原始字节、PowerShell 7 默认 UTF-8、
    PowerShell 5.1 取决于 $OutputEncoding），不能依赖随控制台代码页变化的 sys.stdin 默认编码。
    """
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_stdin_text() -> str:
    """按原始字节读取标准输入并自行解码；测试替身等没有 .buffer 的文本流退回 sys.stdin.read()。"""
    stream = sys.stdin
    try:
        buf = getattr(stream, "buffer", None)
        if buf is not None:
            return _decode_text(buf.read())
        return stream.read() if stream is not None else ""
    except (OSError, ValueError):
        return ""


def _warn_if_ascii_mangled(text: str) -> str:
    """PowerShell 5.1 默认管道编码为 ASCII，中文在进入本进程前就被替换成 '?'，无法还原，只能提示改用 --file 或先设 $OutputEncoding。"""
    if "??" in text and not any("\u4e00" <= ch <= "\u9fff" for ch in text):
        print(
            "⚠ 输入不含中文却含连续 '?'：可能是 Windows PowerShell 5.1 默认管道编码（ASCII）在传入前把中文替换成了 '?'。"
            "请改用 python cli/adcheck.py --file 文案.txt，或先执行 $OutputEncoding = [System.Text.UTF8Encoding]::new() 再管道输入。",
            file=sys.stderr,
        )
    return text


class InputFileError(Exception):
    """输入文件不存在或无法读取（main 捕获后输出提示并以退出码 2 结束）。"""


def _read_input_file(path_str: str) -> str:
    path = Path(path_str)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise InputFileError(f"找不到输入文件：{path}") from None
    except OSError as exc:  # 目录、无权限等（Windows 对目录抛 PermissionError）
        raise InputFileError(f"无法读取输入文件：{path}（{exc.strerror or exc}）") from None
    return _decode_text(raw)


def read_text(args: argparse.Namespace) -> str:
    if args.text is not None and args.text != "":
        return args.text
    if args.file:
        if args.file == "-":
            return _warn_if_ascii_mangled(_read_stdin_text())
        path = Path(args.file)
        if path.suffix.lower() in (".docx", ".xlsx"):
            try:
                if not path.exists():
                    raise InputFileError(f"找不到输入文件：{path}")
                return read_document(path)
            except InputFileError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise InputFileError(f"无法读取输入文件：{path}（{exc}）") from None
        return _read_input_file(args.file)
    if sys.stdin is None or not sys.stdin.isatty():
        return _warn_if_ascii_mangled(_read_stdin_text())
    return ""


def render_annotated(text: str, matches: list[dict], color: bool) -> str:
    out = []
    pos = 0
    for m in matches:
        if m["start"] > pos:
            out.append(text[pos: m["start"]])
        seg = text[m["start"]: m["end"]]
        if color:
            out.append(f"{LEVEL_COLOR[m['rule']['level']]}{seg}\x1b[0m")
        else:
            out.append(f"⟦{seg}⟧")
        pos = m["end"]
    out.append(text[pos:])
    return "".join(out)


def group_matches(matches: list[dict], engine: Engine) -> list[dict]:
    groups: dict[str, dict] = {}
    for idx, m in enumerate(matches):
        rid = m["rule"]["id"]
        if rid not in groups:
            groups[rid] = {
                "rule": m["rule"],
                "count": 0,
                "first_index": idx,
                "first_text": m["text"],
                "first_matched": m.get("matched_text", m["text"]),
            }
        if m.get("review_required"):
            groups[rid]["rule"] = m["rule"]
        groups[rid]["count"] += 1
    grouped = list(groups.values())
    grouped.sort(key=lambda g: (-LEVEL_WEIGHT[g["rule"]["level"]], g["first_index"]))
    return grouped


def _format_group_lines(
    groups: list[dict], engine: Engine, color: bool, reset: str, bold: str, scope: str
) -> list[str]:
    lines: list[str] = []
    for g in groups:
        r = g["rule"]
        cat = engine.category_of(r)
        lv = engine.levels[r["level"]]["name"]
        badge = f"{LEVEL_BADGE_COLOR[r['level']]}{bold}[{lv}]{reset}" if color else f"[{lv}]"
        suffix = ""
        if scope == "platform":
            names = [str(p.get("short") or p.get("name") or p.get("id") or "") for p in engine.platforms_of(r)]
            if len(names) > 3:
                names = names[:3] + [f"等{len(names)}个平台"]
            suffix = f"（{'、'.join(names)}）" if names else ""
        elif r.get("custom"):
            suffix = "（自定义规则）"
        elif r.get("industry"):
            suffix = f"（{r.get('industry_name', '行业专项')}）"
        lines.append(f"{badge} {bold}{r['term']}{reset}  ·  {cat.get('name', r['category'])}  ×{g['count']}{suffix}")
        if r.get("pattern"):
            lines.append(f"       命中示例：{g['first_text']}")
        rw = engine.expand_rewrite(r, g.get("first_matched") or g["first_text"])
        if rw:
            lines.append(f"       建议替换：{rw}")
        lines.append(f"       改写建议：{engine.advice_of(r)}")
        if scope == "platform":
            lines.append(f"       规则依据：{engine.basis_of(r)}")
        else:
            lines.append(f"       法律依据：{engine.basis_of(r)}")
        srcs = engine.sources_for_rule(r)
        if srcs:
            short = "、".join(str(x.get("short") or x.get("name")) for x in srcs)
            lines.append(f"       依据来源：{short}")
        lines.append("")
    return lines


def format_text(
    text: str,
    matches: list[dict],
    engine: Engine,
    color: bool,
    show_preview: bool = True,
    show_rewrite: bool = False,
    platform_matches: list[dict] | None = None,
    platforms_checked: list[dict] | None = None,
    industry_info: dict | None = None,
    custom_count: int = 0,
) -> str:
    reset = "\x1b[0m" if color else ""
    bold = "\x1b[1m" if color else ""
    dim = "\x1b[2m" if color else ""
    meta = engine.meta
    s = engine.summarize(matches)
    has_platform = platform_matches is not None
    ps = engine.summarize(platform_matches) if has_platform else None
    platform_note = ""
    if has_platform:
        count = len(platforms_checked) if platforms_checked is not None else len(engine.platforms)
        platform_note = f" · 平台规则 {count} 个"
    industry_note = f" · 行业模式 {industry_info.get('name', industry_info.get('id', ''))}" if industry_info else ""
    custom_note = f" · 自定义词库 {custom_count} 条" if custom_count else ""
    norm_note = f" · {engine.normalizer.method}" if engine.normalizer is not None and engine.normalizer.enabled else ""
    lines = [f"{bold}广告法违禁词检测器{reset} v{meta.get('version', '?')}{platform_note}{industry_note}{custom_note}{norm_note} · 本地运行，文案不上传", ""]

    if show_preview and text.strip():
        preview_text = text.strip() if text.strip() == text else text
        lines.append(f"{dim}── 广告法标注预览 {'─' * 44}{reset}")
        lines.append(render_annotated(preview_text, [m for m in matches if m["start"] < len(preview_text)], color)
                     if preview_text == text else render_annotated(text, matches, color))
        if has_platform and platform_matches:
            lines.append(f"{dim}── 平台规则标注预览 {'─' * 42}{reset}")
            lines.append(render_annotated(text, platform_matches, color))
        lines.append("")

    if s["total"] == 0:
        lines.append("【广告法】✓ 未发现命中词条。")
    else:
        lines.append(f"── 广告法命中明细 {'─' * 44}")
        lines.append(
            f"共 {s['total']} 处 · 高风险 {s['by_level']['high']} / 中风险 {s['by_level']['medium']} / 提示 {s['by_level']['low']}"
            f" · 涉及 {s['unique_rules']} 个词条、{s['category_count']} 个类目"
        )
        lines.append("")
        lines.extend(_format_group_lines(group_matches(matches, engine), engine, color, reset, bold, "national"))

    if has_platform:
        assert ps is not None
        lines.append("")
        if platforms_checked is not None and len(platforms_checked) == len(engine.platforms):
            names = "全部平台"
        else:
            names = "、".join(str(p.get("short") or p.get("name", p.get("id", ""))) for p in (platforms_checked or []))
        scope_label = f"（{names}）" if names else ""
        if ps["total"] == 0:
            lines.append(f"【平台规则】✓ 未发现平台规则命中词条{scope_label}。")
            lines.append(f"{dim}提示：平台规则持续调整，未命中不代表一定合规，请以平台最新公示为准。{reset}")
        else:
            lines.append(f"── 平台规则命中明细 {scope_label} {'─' * 26}")
            lines.append(
                f"共 {ps['total']} 处 · 高风险 {ps['by_level']['high']} / 中风险 {ps['by_level']['medium']} / 提示 {ps['by_level']['low']}"
                f" · 涉及 {ps['unique_rules']} 个平台规则、{ps['category_count']} 个平台类目"
            )
            lines.append("")
            lines.extend(
                _format_group_lines(group_matches(platform_matches or [], engine), engine, color, reset, bold, "platform")
            )

    if show_rewrite:
        if s["total"] > 0:
            draft = engine.build_rewrite(text, matches)
            lines.append(f"── 广告法自动改写稿（机器建议，仍需人工复核）{'─' * 8}")
            lines.append(draft["text"])
            lines.append(f"{dim}已替换 {draft['replaced']} 处，仍有 {draft['unresolved']} 处需人工改写。{reset}")
            lines.append("")
        if has_platform and platform_matches:
            pdraft = engine.build_rewrite(text, platform_matches)
            lines.append(f"── 平台规则自动改写稿（机器建议，仍需人工复核）{'─' * 6}")
            lines.append(pdraft["text"])
            lines.append(f"{dim}已替换 {pdraft['replaced']} 处，仍有 {pdraft['unresolved']} 处需人工改写。{reset}")
            lines.append("")

    if s["total"] == 0 and (not has_platform or (ps and ps["total"] == 0)):
        lines.append(f"{dim}提示：未命中不代表一定合规，请结合商品类别、资质与语境自查。{reset}")
        lines.append("")

    lines.append(f"{dim}{'─' * 56}{reset}")
    lines.append(f"{dim}{meta.get('disclaimer', '')}{reset}")
    if has_platform and engine.platform_meta.get("disclaimer"):
        lines.append(f"{dim}{engine.platform_meta.get('disclaimer', '')}{reset}")
    return "\n".join(lines)


def format_explain_text(explain: dict) -> str:
    """把 Engine.explain() 的结果渲染为终端文本（诊断视图，不构成法律结论）。"""
    s = explain["summary"]
    skipped = s["skipped"]
    lines = [
        "── 解释（--explain · 诊断视图，不构成法律结论） " + "─" * 10,
        (
            f"候选 {s['candidates']} · 保留 {s['kept']} · 语境豁免 {s['dropped_exclude']} · 句子语境 {s['dropped_context']}"
            f" · 重叠消解 {s['dropped_overlap']}"
            f" · 过滤跳过：等级 {skipped['level']} / 类目 {skipped['category']} / 平台 {skipped['platform']}"
        ),
    ]
    if not explain["kept"] and not explain["dropped"]:
        lines.append("没有候选命中，也没有被语境豁免、句子语境剔除或重叠消解的候选。")
    if explain["kept"]:
        lines.append("保留：")
        for item in explain["kept"]:
            lines.append(
                f"  [{item['scope']}] {item['rule_id']} {item['term']}  @{item['start']}-{item['end']}「{item['text']}」"
            )
    if explain["dropped"]:
        lines.append("被排除 / 消解：")
        for item in explain["dropped"]:
            pos = f"@{item['start']}-{item['end']}「{item['text']}」"
            if item["reason"] == "exclude":
                lines.append(
                    f"  [{item['scope']}] {item['rule_id']} {item['term']}  {pos}"
                    f"  语境豁免 /{item['exclude_pattern']}/  上下文：「{item['context']}」"
                )
            elif item["reason"] == "context":
                lines.append(
                    f"  [{item['scope']}] {item['rule_id']} {item['term']}  {pos}"
                    f"  句子语境·{item.get('signal_label') or item.get('signal', '')}：「{item['sentence']}」"
                )
            else:
                lines.append(
                    f"  [{item['scope']}] {item['rule_id']} {item['term']}  {pos}  被 {item['winner']} 重叠消解"
                )
    if s["truncated"]:
        lines.append(f"（明细仅列出前 {EXPLAIN_LIMIT} 条，完整计数见上）")
    return "\n".join(lines)


def _json_matches(matches: list[dict], engine: Engine, scope: str) -> list[dict]:
    out = []
    for m in matches:
        rule = m["rule"]
        cat = engine.category_of(rule)
        item = {
            "scope": scope,
            "start": m["start"],
            "end": m["end"],
            "text": m["text"],
            "rule_id": rule["id"],
            "term": rule["term"],
            "category": rule["category"],
            "category_name": cat.get("name", rule["category"]),
            "level": rule["level"],
            "level_name": engine.levels[rule["level"]]["name"],
            "advice": engine.advice_of(rule),
            "basis": engine.basis_of(rule),
            "confidence": m["confidence"],
            "review_required": m["review_required"],
            "rewrite": engine.expand_rewrite(rule, m.get("matched_text") or m["text"]),
            "exemption": cat.get("exemption", ""),
            "sources": [
                {"id": src.get("id"), "short": src.get("short"), "name": src.get("name"), "url": src.get("url")}
                for src in engine.sources_for_rule(rule)
            ],
        }
        if m.get("normalized"):
            item["normalized_text"] = m.get("matched_text", m["text"])
        if rule.get("custom"):
            item["custom"] = True
        if rule.get("industry"):
            item["industry"] = rule.get("industry")
            item["industry_name"] = rule.get("industry_name", "")
        if scope == "platform":
            item["platforms"] = [p.get("id") for p in engine.platforms_of(rule)]
            item["platform_names"] = [p.get("name") for p in engine.platforms_of(rule)]
        out.append(item)
    return out


def format_json(
    text: str,
    matches: list[dict],
    engine: Engine,
    platform_matches: list[dict] | None = None,
    platforms_checked: list[dict] | None = None,
    industry_info: dict | None = None,
    custom_count: int = 0,
    explain: dict | None = None,
) -> str:
    meta = engine.meta
    s = engine.summarize(matches)
    draft = engine.build_rewrite(text, matches)
    payload = {
        "tool": {"name": meta.get("name"), "version": meta.get("version"), "repo": meta.get("repo")},
        "input": {"chars": len(text)},
        "industry": (
            {"id": industry_info.get("id"), "name": industry_info.get("name")} if industry_info else None
        ),
        "custom_rules_count": custom_count,
        "normalization": {
            "enabled": bool(engine.normalizer is not None and engine.normalizer.enabled),
            "method": engine.normalizer.method if engine.normalizer is not None and engine.normalizer.enabled else "",
        },
        "summary": s,
        "matches": _json_matches(matches, engine, "national"),
        "rewrite": {
            "text": draft["text"],
            "replaced": draft["replaced"],
            "unresolved": draft["unresolved"],
        },
        "disclaimer": meta.get("disclaimer", ""),
    }
    if platform_matches is not None:
        ps = engine.summarize(platform_matches)
        pdraft = engine.build_rewrite(text, platform_matches)
        payload["platforms_checked"] = [
            {"id": p.get("id"), "name": p.get("name")} for p in (platforms_checked or [])
        ]
        payload["platform_summary"] = ps
        payload["platform_matches"] = _json_matches(platform_matches, engine, "platform")
        payload["platform_rewrite"] = {
            "text": pdraft["text"],
            "replaced": pdraft["replaced"],
            "unresolved": pdraft["unresolved"],
        }
        payload["platform_disclaimer"] = engine.platform_meta.get("disclaimer", "")
    if explain is not None:
        payload["explain"] = explain
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _md_escape(value: str) -> str:
    return str(value or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def format_md(
    text: str,
    matches: list[dict],
    engine: Engine,
    include_rewrite: bool = True,
    platform_matches: list[dict] | None = None,
    platforms_checked: list[dict] | None = None,
    industry_info: dict | None = None,
    custom_count: int = 0,
) -> str:
    meta = engine.meta
    s = engine.summarize(matches)
    has_platform = platform_matches is not None
    ps = engine.summarize(platform_matches) if has_platform else None
    lines = [
        "# 广告法违禁词检测报告",
        "",
        f"- 原文：{len(text)} 字",
        f"- 广告法命中：{s['total']} 处（高风险 {s['by_level']['high']} / 中风险 {s['by_level']['medium']} / 提示 {s['by_level']['low']}）",
    ]
    if industry_info:
        lines.append(f"- 行业模式：{industry_info.get('name', industry_info.get('id', ''))}")
    if custom_count:
        lines.append(f"- 自定义词库：{custom_count} 条（用户自定义规则，非官方词库）")
    if has_platform:
        assert ps is not None
        lines.append(
            f"- 平台规则命中：{ps['total']} 处（高风险 {ps['by_level']['high']} / 中风险 {ps['by_level']['medium']} / 提示 {ps['by_level']['low']}）"
        )
        if platforms_checked:
            lines.append("- 检测平台：" + "、".join(str(p.get("name", p.get("id"))) for p in platforms_checked))
    lines += [
        f"- 工具：广告法违禁词检测器 v{meta.get('version', '?')}（本地离线运行，文案不上传）",
        "",
        "## 命中明细",
        "",
    ]
    groups = group_matches(matches, engine)
    used_sources: list[dict] = []
    seen_src: set[str] = set()

    def _collect_sources(rule: dict) -> None:
        for src in engine.sources_for_rule(rule):
            sid = src.get("id")
            if sid and sid not in seen_src:
                seen_src.add(sid)
                used_sources.append(src)

    if not groups:
        lines.append("未发现命中词条。未命中不代表一定合规，请结合商品类别、资质与语境复核。")
    else:
        lines.append("| 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 法律依据 |")
        lines.append("|---|---|---|---|---|---|---|")
        for g in groups:
            r = g["rule"]
            rw = engine.expand_rewrite(r, g.get("first_matched") or g["first_text"])
            cat = engine.category_of(r)
            lines.append(
                "| "
                + " | ".join(
                    [
                        engine.levels[r["level"]]["name"],
                        _md_escape(r["term"]),
                        _md_escape(cat.get("name", r["category"])),
                        f"×{g['count']}",
                        _md_escape(rw) if rw else "—",
                        _md_escape(engine.advice_of(r)),
                        _md_escape(engine.basis_of(r)),
                    ]
                )
                + " |"
            )
            _collect_sources(r)
        if include_rewrite:
            draft = engine.build_rewrite(text, matches)
            lines += [
                "",
                "## 改写稿（机器建议）",
                "",
                f"> 自动替换 {draft['replaced']} 处，仍有 {draft['unresolved']} 处需人工改写；自动替换仅供参考，请务必人工复核语义与事实依据。",
                "",
                "```text",
                draft["text"],
                "```",
            ]

    pgroups = group_matches(platform_matches, engine) if has_platform else []
    if has_platform:
        lines += ["", "## 平台规则命中", ""]
        if not pgroups:
            lines.append("未发现平台规则命中词条。平台规则持续调整，请以平台最新公示为准。")
        else:
            lines.append("| 平台 | 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 规则依据 |")
            lines.append("|---|---|---|---|---|---|---|---|")
            for g in pgroups:
                r = g["rule"]
                rw = engine.expand_rewrite(r, g.get("first_matched") or g["first_text"])
                cat = engine.category_of(r)
                plats = " / ".join(str(p.get("name", p.get("id"))) for p in engine.platforms_of(r))
                lines.append(
                    "| "
                    + " | ".join(
                        [
                            _md_escape(plats or "通用"),
                            engine.levels[r["level"]]["name"],
                            _md_escape(r["term"]),
                            _md_escape(cat.get("name", r["category"])),
                            f"×{g['count']}",
                            _md_escape(rw) if rw else "—",
                            _md_escape(engine.advice_of(r)),
                            _md_escape(engine.basis_of(r)),
                        ]
                    )
                    + " |"
                )
                _collect_sources(r)
            if include_rewrite:
                pdraft = engine.build_rewrite(text, platform_matches or [])
                lines += [
                    "",
                    "## 平台规则改写稿（机器建议）",
                    "",
                    f"> 自动替换 {pdraft['replaced']} 处，仍有 {pdraft['unresolved']} 处需人工改写；平台规则改写稿仅处理平台规则命中，请与广告法改写稿结合并人工复核。",
                    "",
                    "```text",
                    pdraft["text"],
                    "```",
                ]

    has_any = bool(groups or pgroups)
    if has_any:
        sources = used_sources
    else:
        sources = [x for x in meta.get("sources", []) if isinstance(x, dict)]
    if sources:
        lines += ["", "## 依据来源", ""]
        for src in sources:
            bits = []
            if src.get("authority"):
                bits.append(str(src["authority"]))
            if src.get("published"):
                bits.append("发布 " + str(src["published"]))
            if src.get("effective"):
                bits.append("施行 " + str(src["effective"]))
            line = f"- {src.get('name', '')}" + (f"（{'；'.join(bits)}）" if bits else "")
            if src.get("url"):
                line += f" {src['url']}"
            if src.get("note"):
                line += f" — {src['note']}"
            lines.append(line)
    lines += ["", "## 免责声明", "", f"> {meta.get('disclaimer', '')}"]
    if has_platform and engine.platform_meta.get("disclaimer"):
        lines += ["", f"> 平台规则部分：{engine.platform_meta.get('disclaimer', '')}"]
    lines += ["", "由「广告法违禁词检测器」本地离线生成。", ""]
    return "\n".join(lines)


def _display_path(path: Path, cwd: Path) -> str:
    try:
        return path.resolve().relative_to(cwd.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _parse_extensions(raw: str | None) -> set[str]:
    if not raw:
        return set(BATCH_DEFAULT_EXTS)
    exts = set()
    for part in raw.replace(";", ",").split(","):
        p = part.strip().lower()
        if not p:
            continue
        exts.add(p if p.startswith(".") else "." + p)
    return exts or set(BATCH_DEFAULT_EXTS)


def expand_batch_paths(
    raw_paths: list[str] | None,
    extensions: set[str],
    out_dir: Path | None = None,
) -> tuple[list[Path], list[str], list[str]]:
    """展开 --batch 参数：文件、目录、glob 模式；按扩展名过滤并跳过依赖/构建目录。"""
    cwd = Path.cwd()
    files: list[Path] = []
    missing: list[str] = []
    skipped: list[str] = []
    seen: set[str] = set()
    skip_resolved = out_dir.resolve() if out_dir is not None else None

    def add_file(p: Path) -> None:
        if p.name.lower().endswith(".adcheck.md"):
            return
        if p.suffix.lower() not in extensions:
            skipped.append(_display_path(p, cwd) + f"（不支持扩展名 {p.suffix or '无'}）")
            return
        rp = p.resolve()
        if skip_resolved is not None and (rp == skip_resolved or skip_resolved in rp.parents):
            return
        key = str(rp)
        if key in seen:
            return
        seen.add(key)
        files.append(p)

    def walk_dir(d: Path) -> None:
        for child in sorted(d.rglob("*")):
            if not child.is_file():
                continue
            rel_parts = child.relative_to(d).parts
            if any(part in BATCH_SKIP_DIRS for part in rel_parts):
                continue
            rp = child.resolve()
            if skip_resolved is not None and (rp == skip_resolved or skip_resolved in rp.parents):
                continue
            add_file(child)

    for raw in raw_paths or []:
        for piece in str(raw).splitlines():
            p_str = piece.strip()
            if not p_str:
                continue
            if any(ch in p_str for ch in "*?["):
                matches = glob.glob(p_str, recursive=True)
                if not matches:
                    missing.append(p_str)
                    continue
                for m in sorted(matches):
                    mp = Path(m)
                    if mp.is_dir():
                        walk_dir(mp)
                    elif mp.is_file():
                        add_file(mp)
            else:
                pp = Path(p_str)
                if not pp.exists():
                    missing.append(p_str)
                elif pp.is_dir():
                    walk_dir(pp)
                else:
                    add_file(pp)
    return files, missing, skipped


def analyze_text(
    engine: Engine,
    text: str,
    args: argparse.Namespace,
    platform_ids: list[str] | None,
) -> tuple[list[dict], list[dict] | None]:
    industry = getattr(args, "industry", None) or None
    matches = engine.find_matches(text, min_level=args.min_level, categories=args.category, industry=industry)
    platform_matches = None
    if platform_ids is not None:
        platform_cats = [c for c in (args.category or []) if c in engine.platform_categories]
        platform_matches = engine.find_platform_matches(
            text,
            min_level=args.min_level,
            categories=platform_cats or None,
            platforms=platform_ids,
            industry=industry,
        )
    return matches, platform_matches


def analyze_file(
    path: Path,
    display: str,
    engine: Engine,
    args: argparse.Namespace,
    platform_ids: list[str] | None,
) -> dict:
    try:
        text = read_document(path)
    except Exception as exc:  # noqa: BLE001
        return {"path": display, "error": f"读取失败：{exc}"}
    matches, platform_matches = analyze_text(engine, text, args, platform_ids)
    return {
        "path": display,
        "text": text,
        "chars": len(text),
        "matches": matches,
        "platform_matches": platform_matches,
        "summary": engine.summarize(matches),
        "platform_summary": engine.summarize(platform_matches) if platform_matches is not None else None,
    }


def _result_total(r: dict) -> int:
    return r["summary"]["total"] + (r["platform_summary"]["total"] if r.get("platform_summary") else 0)


def _result_max_level(r: dict) -> str:
    levels = [m["rule"]["level"] for m in r.get("matches", [])]
    levels += [m["rule"]["level"] for m in (r.get("platform_matches") or [])]
    if "high" in levels:
        return "high"
    if "medium" in levels:
        return "medium"
    if "low" in levels:
        return "low"
    return "clean"


def _batch_totals(results: list[dict]) -> dict:
    ok = [r for r in results if not r.get("error")]
    totals = {
        "files": len(results),
        "errors": sum(1 for r in results if r.get("error")),
        "files_with_hits": 0,
        "files_with_high": 0,
        "national_total": 0,
        "platform_total": 0,
        "national_by_level": {"high": 0, "medium": 0, "low": 0},
        "platform_by_level": {"high": 0, "medium": 0, "low": 0},
    }
    for r in ok:
        s = r["summary"]
        ps = r.get("platform_summary")
        if s["total"] + (ps["total"] if ps else 0) > 0:
            totals["files_with_hits"] += 1
        if _result_max_level(r) == "high":
            totals["files_with_high"] += 1
        totals["national_total"] += s["total"]
        if ps:
            totals["platform_total"] += ps["total"]
        for lv in ("high", "medium", "low"):
            totals["national_by_level"][lv] += s["by_level"].get(lv, 0)
            if ps:
                totals["platform_by_level"][lv] += ps["by_level"].get(lv, 0)
    return totals


def _top_terms(matches: list[dict], engine: Engine, limit: int = 3) -> str:
    groups = sorted(group_matches(matches, engine), key=lambda g: (-LEVEL_WEIGHT[g["rule"]["level"]], -g["count"], g["first_index"]))
    return "、".join(g["rule"]["term"] for g in groups[:limit])


def format_batch_text(
    results: list[dict],
    engine: Engine,
    args: argparse.Namespace,
    industry_info: dict | None = None,
    custom_count: int = 0,
) -> str:
    t = _batch_totals(results)
    meta = engine.meta
    industry_note = f" · 行业模式 {industry_info.get('name')}" if industry_info else ""
    custom_note = f" · 自定义词库 {custom_count} 条" if custom_count else ""
    lines = [
        f"广告法违禁词检测器 v{meta.get('version', '?')} · 批量检测{industry_note}{custom_note}",
        f"扫描文件 {t['files']} 个（读取失败 {t['errors']} 个）· 有命中 {t['files_with_hits']} 个 · 高风险文件 {t['files_with_high']} 个",
        f"命中合计：广告法 {t['national_total']} 处（高风险 {t['national_by_level']['high']} / 中风险 {t['national_by_level']['medium']} / 提示 {t['national_by_level']['low']}）· 平台规则 {t['platform_total']} 处",
        "",
    ]
    for r in results:
        if r.get("error"):
            lines.append(f"[读取失败] {r['path']} · {r['error']}")
            continue
        s = r["summary"]
        ps = r.get("platform_summary")
        lv = _result_max_level(r)
        tag = {"high": "高风险", "medium": "中风险", "low": "提示", "clean": "未命中"}[lv]
        counts = f"广告法 {s['total']}（高{s['by_level']['high']}/中{s['by_level']['medium']}/低{s['by_level']['low']}）"
        if ps:
            counts += f" · 平台 {ps['total']}"
        top = _top_terms(r["matches"], engine)
        if not top and r.get("platform_matches"):
            top = _top_terms(r["platform_matches"], engine)
        top_note = f" · 主要：{top}" if top else ""
        lines.append(f"[{tag}] {r['path']} · {r['chars']} 字 · {counts}{top_note}")
    lines.append("")
    lines.append(f"声明：{meta.get('disclaimer', '')}")
    lines.append("由「广告法违禁词检测器」本地离线生成。")
    return "\n".join(lines)


def _batch_config_lines(
    engine: Engine,
    args: argparse.Namespace,
    industry_info: dict | None,
    custom_count: int,
    platforms_checked: list[dict] | None,
) -> list[str]:
    lines = []
    if industry_info:
        lines.append(f"- 行业模式：{industry_info.get('name', industry_info.get('id', ''))}")
    if platforms_checked is not None:
        lines.append(
            "- 检测平台：" + ("全部平台" if len(platforms_checked) == len(engine.platforms) else "、".join(
                str(p.get("name", p.get("id"))) for p in platforms_checked
            ))
        )
    if custom_count:
        lines.append(f"- 自定义词库：{custom_count} 条（用户自定义规则，非官方词库）")
    if engine.normalizer is not None and engine.normalizer.enabled:
        lines.append(f"- 文本归一化：{engine.normalizer.method}")
    lines.append(f"- 最低检测等级：{args.min_level}")
    lines.append(f"- 工具：广告法违禁词检测器 v{engine.meta.get('version', '?')}（本地离线运行，文案不上传）")
    return lines


def _batch_source_list(results: list[dict], engine: Engine) -> list[dict]:
    used_ids: set[str] = set()
    for r in results:
        for m in list(r.get("matches", [])) + list(r.get("platform_matches") or []):
            for src in engine.sources_for_rule(m["rule"]):
                if src.get("id"):
                    used_ids.add(str(src["id"]))
    if not used_ids:
        return [s for s in engine.meta.get("sources", []) if isinstance(s, dict)]
    pool = list(engine.meta.get("sources", [])) + engine.platform_sources
    out, seen = [], set()
    for s in pool:
        if isinstance(s, dict) and s.get("id") in used_ids and s.get("id") not in seen:
            seen.add(s["id"])
            out.append(s)
    return out


def _batch_group_table(groups: list[dict], engine: Engine, scope: str) -> list[str]:
    lines = []
    if scope == "platform":
        lines.append("| 平台 | 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 规则依据 |")
        lines.append("|---|---|---|---|---|---|---|---|")
    else:
        lines.append("| 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 依据 |")
        lines.append("|---|---|---|---|---|---|---|")
    for g in groups:
        r = g["rule"]
        rw = engine.expand_rewrite(r, g.get("first_matched") or g["first_text"])
        cat = engine.category_of(r)
        if scope == "platform":
            plats = " / ".join(str(p.get("name", p.get("id"))) for p in engine.platforms_of(r))
            lines.append(
                "| " + " | ".join([
                    _md_escape(plats or "通用"),
                    engine.levels[r["level"]]["name"],
                    _md_escape(r["term"]),
                    _md_escape(cat.get("name", r["category"])),
                    f"×{g['count']}",
                    _md_escape(rw) if rw else "—",
                    _md_escape(engine.advice_of(r)),
                    _md_escape(engine.basis_of(r)),
                ]) + " |"
            )
        else:
            tag = ""
            if r.get("custom"):
                tag = "（自定义）"
            elif r.get("industry"):
                tag = f"（{r.get('industry_name', '行业专项')}）"
            lines.append(
                "| " + " | ".join([
                    engine.levels[r["level"]]["name"],
                    _md_escape(r["term"]) + tag,
                    _md_escape(cat.get("name", r["category"])),
                    f"×{g['count']}",
                    _md_escape(rw) if rw else "—",
                    _md_escape(engine.advice_of(r)),
                    _md_escape(engine.basis_of(r)),
                ]) + " |"
            )
    return lines


def format_batch_markdown(
    results: list[dict],
    engine: Engine,
    args: argparse.Namespace,
    industry_info: dict | None = None,
    custom_count: int = 0,
    platforms_checked: list[dict] | None = None,
) -> str:
    t = _batch_totals(results)
    lines = [
        "# 广告法违禁词批量检测报告",
        "",
        f"- 生成日期：{date.today().isoformat()}",
        *_batch_config_lines(engine, args, industry_info, custom_count, platforms_checked),
        f"- 扫描文件：{t['files']} 个（读取失败 {t['errors']} 个）",
        f"- 有命中文件：{t['files_with_hits']} 个 · 高风险文件：{t['files_with_high']} 个",
        f"- 命中合计：广告法 {t['national_total']} 处（高风险 {t['national_by_level']['high']} / 中风险 {t['national_by_level']['medium']} / 提示 {t['national_by_level']['low']}）· 平台规则 {t['platform_total']} 处",
        "",
        "## 文件汇总",
        "",
        "| 文件 | 字数 | 广告法 | 高 | 中 | 提示 | 平台规则 | 结论 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if r.get("error"):
            lines.append(f"| {_md_escape(r['path'])} | — | — | — | — | — | — | 读取失败 |")
            continue
        s = r["summary"]
        ps = r.get("platform_summary")
        status = {"high": "高风险", "medium": "需修改", "low": "提示", "clean": "未发现命中"}[_result_max_level(r)]
        lines.append(
            f"| {_md_escape(r['path'])} | {r['chars']} | {s['total']} | {s['by_level']['high']} | {s['by_level']['medium']} | {s['by_level']['low']} | {ps['total'] if ps else 0} | {status} |"
        )
    lines += ["", "## 文件明细", ""]
    for r in results:
        if r.get("error"):
            lines += [f"### {r['path']}", "", f"> {r['error']}", ""]
            continue
        lines += [f"### {r['path']}", ""]
        s = r["summary"]
        ps = r.get("platform_summary")
        if s["total"] == 0 and (not ps or ps["total"] == 0):
            lines += ["未发现命中词条。未命中不代表一定合规，请结合商品类别、资质与语境复核。", ""]
            continue
        if s["total"]:
            lines += ["**广告法命中**", ""]
            lines += _batch_group_table(group_matches(r["matches"], engine), engine, "national")
            lines.append("")
        if ps and ps["total"]:
            lines += ["**平台规则命中**", ""]
            lines += _batch_group_table(group_matches(r.get("platform_matches") or [], engine), engine, "platform")
            lines.append("")
    sources = _batch_source_list(results, engine)
    if sources:
        lines += ["## 依据来源", ""]
        for src in sources:
            bits = []
            if src.get("authority"):
                bits.append(str(src["authority"]))
            if src.get("published"):
                bits.append("发布 " + str(src["published"]))
            if src.get("effective"):
                bits.append("施行 " + str(src["effective"]))
            line = f"- {src.get('name', '')}" + (f"（{'；'.join(bits)}）" if bits else "")
            if src.get("url"):
                line += f" {src['url']}"
            if src.get("note"):
                line += f" — {src['note']}"
            lines.append(line)
        lines.append("")
    lines += ["## 免责声明", "", f"> {engine.meta.get('disclaimer', '')}"]
    if engine.platform_meta.get("disclaimer"):
        lines += ["", f"> 平台规则部分：{engine.platform_meta.get('disclaimer', '')}"]
    lines += ["", "由「广告法违禁词检测器」本地离线生成。", ""]
    return "\n".join(lines)


def format_batch_json(
    results: list[dict],
    engine: Engine,
    args: argparse.Namespace,
    industry_info: dict | None = None,
    custom_count: int = 0,
    platforms_checked: list[dict] | None = None,
) -> str:
    t = _batch_totals(results)
    meta = engine.meta
    payload = {
        "tool": {"name": meta.get("name"), "version": meta.get("version"), "repo": meta.get("repo")},
        "input": {"mode": "batch", "files": len(results)},
        "config": {
            "industry": {"id": industry_info.get("id"), "name": industry_info.get("name")} if industry_info else None,
            "platforms_checked": [{"id": p.get("id"), "name": p.get("name")} for p in (platforms_checked or [])],
            "custom_rules_count": custom_count,
            "normalization": {
                "enabled": bool(engine.normalizer is not None and engine.normalizer.enabled),
                "method": engine.normalizer.method if engine.normalizer is not None and engine.normalizer.enabled else "",
            },
            "min_level": args.min_level,
        },
        "summary": {
            **t,
            "total_matches": t["national_total"] + t["platform_total"],
        },
        "files": [],
    }
    for r in results:
        if r.get("error"):
            payload["files"].append({"path": r["path"], "error": r["error"]})
            continue
        item = {
            "path": r["path"],
            "chars": r["chars"],
            "summary": r["summary"],
            "matches": _json_matches(r["matches"], engine, "national"),
        }
        if r.get("platform_summary") is not None:
            item["platform_summary"] = r["platform_summary"]
            item["platform_matches"] = _json_matches(r.get("platform_matches") or [], engine, "platform")
        payload["files"].append(item)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def format_batch_csv(results: list[dict], engine: Engine) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["文件", "范围", "等级", "规则ID", "词条", "类目", "次数", "建议替换", "改写建议", "依据"])
    for r in results:
        if r.get("error"):
            writer.writerow([r["path"], "error", "", "", "", "", "", "", r["error"], ""])
            continue
        for scope, key, pkey in (("广告法", "matches", None), ("平台规则", "platform_matches", "platform_summary")):
            matches = r.get(key) or []
            if not matches:
                continue
            for g in group_matches(matches, engine):
                rule = g["rule"]
                rw = engine.expand_rewrite(rule, g.get("first_matched") or g["first_text"])
                cat = engine.category_of(rule)
                plats = "/".join(str(p.get("name", p.get("id"))) for p in engine.platforms_of(rule)) if scope == "平台规则" else ""
                term = rule["term"] + (f"（{plats}）" if plats else "")
                writer.writerow([
                    r["path"],
                    scope,
                    engine.levels[rule["level"]]["name"],
                    rule["id"],
                    term,
                    cat.get("name", rule["category"]),
                    g["count"],
                    rw,
                    engine.advice_of(rule),
                    engine.basis_of(rule),
                ])
    return out.getvalue()


def write_batch_outputs(
    out_dir: Path,
    results: list[dict],
    engine: Engine,
    args: argparse.Namespace,
    industry_info: dict | None = None,
    custom_count: int = 0,
    platforms_checked: list[dict] | None = None,
) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cwd = Path.cwd().resolve()
    valid = [r for r in results if not r.get("error")]

    def _abs_of(raw: str) -> Path:
        p = Path(raw)
        if not p.is_absolute():
            p = cwd / p
        return p.resolve()

    common_root: Path | None = None
    resolved = [_abs_of(r["path"]) for r in valid]
    if resolved:
        try:
            # 统一按所有输入文件父目录的公共根取相对路径：目录输入不会把目录名
            # 重复写进 out-dir，单文件输入平铺，嵌套目录保留子目录结构。
            common_root = Path(os.path.commonpath([str(p.parent) for p in resolved]))
        except ValueError:
            common_root = None

    def _rel_parts(rp: Path) -> list[str]:
        rel: Path | None = None
        if common_root is not None:
            try:
                rel = rp.relative_to(common_root)
            except ValueError:
                rel = None
        if rel is None:
            rel = Path(rp.name)
        parts = []
        for p in rel.parts:
            if p in ("/", "\\", ".", ".."):
                continue
            safe = re.sub(r'[<>:"|?*]', "_", p).strip().rstrip(".") or "_"
            parts.append(safe)
        if not parts:
            parts = ["adcheck"]
        return parts

    written: list[str] = []
    used_targets: set[str] = set()
    for r in valid:
        rp = _abs_of(r["path"])
        rel = Path(*_rel_parts(rp))
        target = out_dir / rel.parent / (rel.name + ".adcheck.md")
        candidate, seq = target, 2
        while str(candidate).lower() in used_targets:
            candidate = target.with_name(target.stem + f"-{seq}" + target.suffix)
            seq += 1
        used_targets.add(str(candidate).lower())
        target = candidate
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            format_md(
                r["text"], r["matches"], engine, include_rewrite=True,
                platform_matches=r.get("platform_matches"), platforms_checked=platforms_checked,
                industry_info=industry_info, custom_count=custom_count,
            ),
            encoding="utf-8",
        )
        written.append(str(target))
    (out_dir / "summary.md").write_text(
        format_batch_markdown(results, engine, args, industry_info, custom_count, platforms_checked),
        encoding="utf-8",
    )
    (out_dir / "summary.json").write_text(
        format_batch_json(results, engine, args, industry_info, custom_count, platforms_checked),
        encoding="utf-8",
    )
    (out_dir / "summary.csv").write_text(format_batch_csv(results, engine), encoding="utf-8-sig")
    written.extend([str(out_dir / "summary.md"), str(out_dir / "summary.json"), str(out_dir / "summary.csv")])
    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="adcheck",
        description="广告法违禁词检测器 · 命令行版（纯本地运行，文案不上传）",
        epilog="示例：python cli/adcheck.py \"全网最低价，最后一天！\" --fail-on high",
    )
    parser.add_argument("text", nargs="?", help="待检测的文案；省略时读取 --file、--batch 或标准输入")
    parser.add_argument("-f", "--file", help="从 UTF-8 文本文件读取；用 - 表示标准输入（支持 .txt/.md/.docx 等）")
    parser.add_argument("-b", "--batch", action="append", metavar="PATH_OR_GLOB",
                        help="批量检测文件、目录或 glob 模式（可重复指定，也支持换行分隔多个路径）")
    parser.add_argument("--out-dir", metavar="DIR", help="批量检测时将汇总报告与每个文件的审稿报告写入目录")
    parser.add_argument("--extensions", metavar="LIST",
                        help="批量模式扫描的扩展名，逗号分隔（默认 " + ",".join(sorted(e.lstrip('.') for e in BATCH_DEFAULT_EXTS)) + "）")
    parser.add_argument("--format", choices=["text", "json", "md", "csv"], default="text", help="输出格式（默认 text）")
    parser.add_argument("--min-level", choices=["low", "medium", "high"], default="low", help="仅检测不低于该等级的规则（默认 low）")
    parser.add_argument("--category", action="append", metavar="ID", help="仅检测指定类目 id，可重复指定（见 --list-categories）")
    parser.add_argument("--industry", metavar="ID", help="启用行业模式（只检测该行业常用类目 + 行业专项规则；见 --list-industries）")
    parser.add_argument("--custom-rules", action="append", metavar="FILE",
                        help="导入自定义词库（JSON / CSV / TSV / 每行一个词条，可重复指定）")
    parser.add_argument("--fail-on", choices=["high", "medium", "low", "never"], default="never",
                        help="存在达到该等级及以上的命中时返回退出码 1（适合 CI 钩子，默认 never）")
    parser.add_argument("--no-color", action="store_true", help="关闭终端颜色")
    parser.add_argument("--rewrite", action="store_true", help="在文本输出末尾附上自动改写稿（机器建议，需人工复核；json/md 始终包含）")
    parser.add_argument("--explain", action="store_true",
                        help="附加解释：列出候选命中、被 exclude 语境豁免、被句子语境剔除与被重叠消解的规则（诊断视图，不构成法律结论；不支持与 --format md 组合）")
    parser.add_argument("--data", help="自定义词库 JSON 路径（默认 data/words.json）")
    parser.add_argument("--platform-data", help="自定义平台规则 JSON 路径（默认 data/platforms.json）")
    parser.add_argument("--platform", action="append", metavar="ID",
                        help="仅检测指定平台的平台规则，可重复或用逗号分隔；all 表示全部（默认）；none 表示不检测平台规则")
    parser.add_argument("--no-platform", action="store_true", help="跳过平台规则，仅检测广告法违禁词")
    parser.add_argument("--no-normalize", action="store_true", help="关闭繁简与全半角归一化，按原始文本严格匹配")
    parser.add_argument("--list-categories", action="store_true", help="列出全部类目 id 及词条数量后退出")
    parser.add_argument("--list-platforms", action="store_true", help="列出全部平台 id、名称与规则数量后退出")
    parser.add_argument("--list-industries", action="store_true", help="列出全部行业模式 id、类目与专项规则数量后退出")
    parser.add_argument("--version", action="store_true", help="显示版本号后退出")
    return parser


def resolve_platform_scope(
    engine: Engine, args: argparse.Namespace
) -> tuple[list[str] | None, list[dict] | None, str | None]:
    platform_ids: list[str] | None = None
    platforms_checked: list[dict] | None = None
    raw_platforms: list[str] = []
    for item in args.platform or []:
        raw_platforms.extend([x.strip() for x in item.split(",") if x.strip()])
    if engine.platforms and not args.no_platform:
        if not raw_platforms or "all" in raw_platforms:
            platform_ids = list(engine.platforms.keys())
        elif "none" in raw_platforms:
            platform_ids = None
        else:
            unknown = [p for p in raw_platforms if p not in engine.platforms]
            if unknown:
                return None, None, f"未知平台：{', '.join(unknown)}（用 --list-platforms 查看可选值）"
            platform_ids = list(dict.fromkeys(raw_platforms))
        if platform_ids is not None:
            platforms_checked = [engine.platforms[pid] for pid in platform_ids]
    return platform_ids, platforms_checked, None


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass
    enable_windows_ansi()

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.explain and args.format == "md":
        print("✗ --explain 暂不支持与 --format md 组合，请改用 --format text 或 --format json", file=sys.stderr)
        return 2

    data_path = Path(args.data) if args.data else DEFAULT_DATA
    platform_path = Path(args.platform_data) if args.platform_data else DEFAULT_PLATFORMS
    if args.no_platform:
        platform_path = None

    custom_rules: list[dict] = []
    if args.custom_rules:
        custom_rules, custom_errors = load_custom_rules(args.custom_rules)
        if custom_errors:
            print("✗ 自定义词库解析失败：", file=sys.stderr)
            for err in custom_errors:
                print(f"  - {err}", file=sys.stderr)
            return 2

    try:
        engine = Engine.from_file(
            data_path, platform_path, normalize=not args.no_normalize, custom_rules=custom_rules
        )
    except FileNotFoundError:
        print(f"✗ 找不到词库文件：{data_path}", file=sys.stderr)
        return 3
    except (json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"✗ 词库文件解析失败：{exc}", file=sys.stderr)
        return 3

    if args.version:
        platform_note = f" · {len(engine.platforms)} 个平台" if engine.platforms else ""
        industry_note = f" · {len(engine.industries)} 个行业模式" if engine.industries else ""
        custom_note = f" · 自定义词库 {len(engine.custom_rules)} 条" if engine.custom_rules else ""
        print(f"adcheck v{engine.meta.get('version', '?')}（{engine.meta.get('name', '')}{platform_note}{industry_note}{custom_note}）")
        return 0

    if args.list_categories:
        counts = Counter(r["category"] for r in engine.rules)
        print(f"{'ID':<12} {'类目':<14} 词条数")
        for c in engine.categories.values():
            print(f"{c['id']:<12} {c['name']:<12} {counts[c['id']]}")
        if engine.platform_categories:
            pcounts = Counter(r["category"] for r in engine.platform_rules)
            print("")
            print("平台规则类目：")
            print(f"{'ID':<12} {'类目':<14} 词条数")
            for c in engine.platform_categories.values():
                print(f"{c['id']:<12} {c['name']:<12} {pcounts[c['id']]}")
        if engine.custom_rules:
            print("")
            print("自定义词库：")
            for r in engine.custom_rules:
                print(f"{r['id']:<12} {r['category']:<12} {r['term']}")
        return 0

    if args.list_platforms:
        pcounts = Counter(pid for r in engine.platform_rules for pid in r.get("platforms", []))
        print(f"{'ID':<12} {'平台':<20} 规则数")
        for p in engine.platforms.values():
            print(f"{p['id']:<12} {p.get('short', p.get('name', '')):<18} {pcounts[p['id']]}")
        return 0

    if args.list_industries:
        print(f"{'ID':<16} {'行业':<12} {'类目数':<6} {'专项规则':<8} 说明")
        for p in engine.industries.values():
            print(
                f"{p.get('id', ''):<16} {p.get('name', ''):<10} {len(p.get('categories', [])):<8} "
                f"{len(p.get('extra_rules', [])):<10} {p.get('description', '')}"
            )
        print("")
        print("用法：--industry <ID>；行业专项规则与所选行业常用类目一起生效，自定义词库始终生效。")
        return 0

    industry_info: dict | None = None
    industry_id: str | None = args.industry or None
    if industry_id == "all":
        industry_id = None
    if industry_id:
        if industry_id not in engine.industries:
            print(f"✗ 未知行业：{industry_id}（用 --list-industries 查看可选值）", file=sys.stderr)
            return 2
        industry_info = engine.industries[industry_id]

    if args.category:
        valid_cats = set(engine.categories) | (set(engine.platform_categories) if engine.platforms else set())
        valid_cats |= {r.get("category", "custom") for r in engine.custom_rules}
        if engine.custom_rules:
            valid_cats.add("custom")
        unknown = [c for c in args.category if c not in valid_cats]
        if unknown:
            print(f"✗ 未知类目：{', '.join(unknown)}（用 --list-categories 查看可选值）", file=sys.stderr)
            return 2

    platform_ids, platforms_checked, platform_err = resolve_platform_scope(engine, args)
    if platform_err:
        print(f"✗ {platform_err}", file=sys.stderr)
        return 2

    custom_count = len(engine.custom_rules)
    color = (
        args.format == "text"
        and not args.no_color
        and sys.stdout.isatty()
        and not os.environ.get("NO_COLOR")
    )

    if args.batch:
        out_dir = Path(args.out_dir) if args.out_dir else None
        extensions = _parse_extensions(args.extensions)
        files, missing, skipped = expand_batch_paths(args.batch, extensions, out_dir)
        for item in missing:
            print(f"⚠ 路径不存在或没有匹配文件：{item}", file=sys.stderr)
        if not files:
            print("✗ 未找到可检测文件（请检查 --batch 路径与 --extensions）", file=sys.stderr)
            return 2
        cwd = Path.cwd()
        results = []
        for f in files:
            display = _display_path(f, cwd)
            results.append(analyze_file(f, display, engine, args, platform_ids))
        if args.format == "json":
            print(format_batch_json(results, engine, args, industry_info, custom_count, platforms_checked))
        elif args.format == "md":
            print(format_batch_markdown(results, engine, args, industry_info, custom_count, platforms_checked))
        elif args.format == "csv":
            print(format_batch_csv(results, engine))
        else:
            print(format_batch_text(results, engine, args, industry_info, custom_count))
        if out_dir is not None:
            written = write_batch_outputs(out_dir, results, engine, args, industry_info, custom_count, platforms_checked)
            print(f"已写入 {len(written)} 个报告文件到：{out_dir}", file=sys.stderr)
        if args.fail_on != "never":
            threshold = LEVEL_WEIGHT[args.fail_on]
            for r in results:
                hits = list(r.get("matches", [])) + list(r.get("platform_matches") or [])
                if any(LEVEL_WEIGHT[m["rule"]["level"]] >= threshold for m in hits):
                    return 1
        return 0

    try:
        text = read_text(args)
    except InputFileError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2
    if not text:
        parser.print_help()
        return 2

    matches, platform_matches = analyze_text(engine, text, args, platform_ids)
    explain = None
    if args.explain:
        platform_cats = [c for c in (args.category or []) if c in engine.platform_categories]
        explain = engine.explain(
            text,
            min_level=args.min_level,
            categories=args.category,
            platforms=platform_ids,
            platform_categories=platform_cats,
            industry=industry_id,
        )

    if args.format == "json":
        print(format_json(text, matches, engine, platform_matches=platform_matches,
                          platforms_checked=platforms_checked, industry_info=industry_info,
                          custom_count=custom_count, explain=explain))
    elif args.format == "md":
        print(format_md(text, matches, engine, include_rewrite=True,
                        platform_matches=platform_matches, platforms_checked=platforms_checked,
                        industry_info=industry_info, custom_count=custom_count))
    elif args.format == "csv":
        display = args.file if args.file and args.file != "-" else "(输入文本)"
        pseudo = {
            "path": display,
            "text": text,
            "chars": len(text),
            "matches": matches,
            "platform_matches": platform_matches,
            "summary": engine.summarize(matches),
            "platform_summary": engine.summarize(platform_matches) if platform_matches is not None else None,
        }
        print(format_batch_csv([pseudo], engine), end="")
    else:
        output = format_text(text, matches, engine, color=color, show_rewrite=args.rewrite,
                             platform_matches=platform_matches, platforms_checked=platforms_checked,
                             industry_info=industry_info, custom_count=custom_count)
        if explain is not None:
            output += "\n\n" + format_explain_text(explain)
        print(output)

    if args.fail_on != "never":
        threshold = LEVEL_WEIGHT[args.fail_on]
        all_hits = list(matches) + list(platform_matches or [])
        if any(LEVEL_WEIGHT[m["rule"]["level"]] >= threshold for m in all_hits):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())