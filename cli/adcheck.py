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
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data" / "words.json"
DEFAULT_PLATFORMS = ROOT / "data" / "platforms.json"
DEFAULT_T2S = ROOT / "data" / "t2s.json"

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
    """加载词库并执行匹配。规则与网页版保持一致（法源规则 + v0.3 平台规则 + v0.4 文本归一化）。"""

    def __init__(
        self,
        data: dict,
        platform_data: dict | None = None,
        normalize: bool = True,
        t2s_path: Path | None = None,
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

    @staticmethod
    def _compile(rules: list[dict]) -> list[dict]:
        compiled = []
        for rule in rules:
            pattern = rule.get("pattern")
            compiled.append(
                {
                    "rule": rule,
                    "regex": re.compile(pattern, re.IGNORECASE) if pattern else None,
                    "lower": None if pattern else rule["term"].lower(),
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
        spans: list[tuple[int, int]],
        cache: dict[tuple[int, int], tuple[list[dict], list[tuple[int, int]]]],
    ) -> tuple[dict, int, int] | None:
        """判断候选所在句子是否属于非广告语境；命中则返回 (信号, 句子起, 句子止)，否则 None。"""
        ctx = self.context
        if ctx is None or rule["category"] not in ctx["categories"]:
            return None
        idx = bisect.bisect_right(spans, (start, len(scan_text) + 1)) - 1
        s_start, s_end = spans[max(idx, 0)]
        signals, clauses = self._context_sentence(scan_text, s_start, s_end, cache)
        if not signals:
            return None
        cidx = bisect.bisect_right(clauses, (start, len(scan_text) + 1)) - 1
        c_start, c_end = clauses[max(cidx, 0)]
        clause = scan_text[c_start:c_end]
        if ctx["guard"] is not None and ctx["guard"].search(clause):
            return None
        prefix = scan_text[max(c_start, start - CONTEXT_PREFIX_WINDOW):start]
        for sig in signals:
            if sig["before"] is not None and not sig["before"].search(prefix):
                continue
            return sig, s_start, s_end
        return None

    @classmethod
    def from_file(
        cls,
        path: Path,
        platform_path: Path | None = None,
        normalize: bool = True,
        t2s_path: Path | None = None,
    ) -> "Engine":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        pdata = None
        if platform_path is not None and platform_path.exists():
            with open(platform_path, encoding="utf-8") as f:
                pdata = json.load(f)
        return cls(data, pdata, normalize=normalize, t2s_path=t2s_path)

    def category_of(self, rule: dict) -> dict:
        return self.categories.get(rule["category"]) or self.platform_categories.get(rule["category"]) or {}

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
        lower_text = scan_text.lower()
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
                if ex.search(ctx):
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
                self._context_signal(cand["rule"], scan_text, cand["start"], ctx_spans, ctx_cache)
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
            matched = scan_text[ns:ne]
            if starts is not None and ends is not None:
                m["start"], m["end"] = starts[ns], ends[ne - 1]
            m["text"] = text[m["start"]: m["end"]]
            m["matched_text"] = matched
            if matched != m["text"]:
                m["normalized"] = True
        if trace is not None:
            trace["kept"] += len(chosen)
        return chosen

    def find_matches(self, text: str, min_level: str = "low", categories: list[str] | None = None) -> list[dict]:
        return self._scan(text, min_level, categories, self.compiled)

    def find_platform_matches(
        self,
        text: str,
        min_level: str = "low",
        categories: list[str] | None = None,
        platforms: list[str] | None = None,
    ) -> list[dict]:
        platform_set = set(platforms) if platforms else None
        return self._scan(text, min_level, categories, self.platform_compiled, platform_set)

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
    ) -> dict:
        """返回匹配过程的解释（诊断视图，不构成法律结论）。

        platforms 为 None 或空列表时不检测平台规则（对应 CLI 的 --no-platform）；
        非空时只检测这些平台，platform_categories 用于过滤平台规则类目（与 CLI 行为一致）。
        """
        text = text or ""
        nat_trace = self._new_trace()
        plat_trace = self._new_trace()
        nat_matches = self._scan(text, min_level, categories, self.compiled, trace=nat_trace)
        plat_matches: list[dict] = []
        if platforms and self.platform_compiled:
            plat_matches = self._scan(
                text, min_level, platform_categories, self.platform_compiled, set(platforms), trace=plat_trace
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
    norm_note = f" · {engine.normalizer.method}" if engine.normalizer is not None and engine.normalizer.enabled else ""
    lines = [f"{bold}广告法违禁词检测器{reset} v{meta.get('version', '?')}{platform_note}{norm_note} · 本地运行，文案不上传", ""]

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
            "rewrite": engine.expand_rewrite(rule, m.get("matched_text") or m["text"]),
            "exemption": cat.get("exemption", ""),
            "sources": [
                {"id": src.get("id"), "short": src.get("short"), "name": src.get("name"), "url": src.get("url")}
                for src in engine.sources_for_rule(rule)
            ],
        }
        if m.get("normalized"):
            item["normalized_text"] = m.get("matched_text", m["text"])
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
    explain: dict | None = None,
) -> str:
    meta = engine.meta
    s = engine.summarize(matches)
    draft = engine.build_rewrite(text, matches)
    payload = {
        "tool": {"name": meta.get("name"), "version": meta.get("version"), "repo": meta.get("repo")},
        "input": {"chars": len(text)},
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="adcheck",
        description="广告法违禁词检测器 · 命令行版（纯本地运行，文案不上传）",
        epilog="示例：python cli/adcheck.py \"全网最低价，最后一天！\" --fail-on high",
    )
    parser.add_argument("text", nargs="?", help="待检测的文案；省略时读取 --file 或标准输入")
    parser.add_argument("-f", "--file", help="从 UTF-8 文本文件读取；用 - 表示标准输入")
    parser.add_argument("--format", choices=["text", "json", "md"], default="text", help="输出格式（默认 text）")
    parser.add_argument("--min-level", choices=["low", "medium", "high"], default="low", help="仅检测不低于该等级的规则（默认 low）")
    parser.add_argument("--category", action="append", metavar="ID", help="仅检测指定类目 id，可重复指定（见 --list-categories）")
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
    parser.add_argument("--version", action="store_true", help="显示版本号后退出")
    return parser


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
    try:
        engine = Engine.from_file(data_path, platform_path, normalize=not args.no_normalize)
    except FileNotFoundError:
        print(f"✗ 找不到词库文件：{data_path}", file=sys.stderr)
        return 3
    except (json.JSONDecodeError, KeyError) as exc:
        print(f"✗ 词库文件解析失败：{exc}", file=sys.stderr)
        return 3

    if args.version:
        platform_note = f" · {len(engine.platforms)} 个平台" if engine.platforms else ""
        print(f"adcheck v{engine.meta.get('version', '?')}（{engine.meta.get('name', '')}{platform_note}）")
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
        return 0

    if args.list_platforms:
        pcounts = Counter(pid for r in engine.platform_rules for pid in r.get("platforms", []))
        print(f"{'ID':<12} {'平台':<20} 规则数")
        for p in engine.platforms.values():
            print(f"{p['id']:<12} {p.get('short', p.get('name', '')):<18} {pcounts[p['id']]}")
        return 0

    if args.category:
        valid_cats = set(engine.categories) | (set(engine.platform_categories) if engine.platforms else set())
        unknown = [c for c in args.category if c not in valid_cats]
        if unknown:
            print(f"✗ 未知类目：{', '.join(unknown)}（用 --list-categories 查看可选值）", file=sys.stderr)
            return 2

    # 解析 --platform：默认全部平台；--no-platform / none 跳过平台规则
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
                print(f"✗ 未知平台：{', '.join(unknown)}（用 --list-platforms 查看可选值）", file=sys.stderr)
                return 2
            platform_ids = list(dict.fromkeys(raw_platforms))
        if platform_ids is not None:
            platforms_checked = [engine.platforms[pid] for pid in platform_ids]

    try:
        text = read_text(args)
    except InputFileError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2
    if not text:
        parser.print_help()
        return 2

    matches = engine.find_matches(text, min_level=args.min_level, categories=args.category)
    platform_matches = None
    platform_cats = [c for c in (args.category or []) if c in engine.platform_categories]
    if platform_ids is not None:
        # 当用户只指定平台类目时按平台类目过滤；否则不限制平台规则类目（避免法源类目把平台规则全部过滤掉）
        platform_matches = engine.find_platform_matches(
            text,
            min_level=args.min_level,
            categories=platform_cats or None,
            platforms=platform_ids,
        )
    explain = None
    if args.explain:
        explain = engine.explain(
            text,
            min_level=args.min_level,
            categories=args.category,
            platforms=platform_ids,
            platform_categories=platform_cats,
        )

    color = (
        args.format == "text"
        and not args.no_color
        and sys.stdout.isatty()
        and not os.environ.get("NO_COLOR")
    )

    if args.format == "json":
        print(format_json(text, matches, engine, platform_matches=platform_matches,
                          platforms_checked=platforms_checked, explain=explain))
    elif args.format == "md":
        print(format_md(text, matches, engine, include_rewrite=True,
                        platform_matches=platform_matches, platforms_checked=platforms_checked))
    else:
        output = format_text(text, matches, engine, color=color, show_rewrite=args.rewrite,
                             platform_matches=platform_matches, platforms_checked=platforms_checked)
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