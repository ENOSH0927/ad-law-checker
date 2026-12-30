#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广告法违禁词检测器 · 命令行版（纯 Python 标准库，零依赖，不联网）。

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
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data" / "words.json"

LEVEL_WEIGHT = {"high": 3, "medium": 2, "low": 1}
LEVEL_COLOR = {"high": "\x1b[1;97;41m", "medium": "\x1b[1;30;43m", "low": "\x1b[1;30;46m"}
LEVEL_BADGE_COLOR = {"high": "\x1b[1;31m", "medium": "\x1b[33m", "low": "\x1b[36m"}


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


class Engine:
    """加载词库并执行匹配。规则与网页版保持一致。"""

    def __init__(self, data: dict):
        self.meta = data.get("meta", {})
        self.levels = {l["id"]: l for l in data.get("levels", [])}
        self.categories = {c["id"]: c for c in data.get("categories", [])}
        self.rules = data.get("rules", [])
        self.compiled = []
        for rule in self.rules:
            pattern = rule.get("pattern")
            self.compiled.append(
                {
                    "rule": rule,
                    "regex": re.compile(pattern, re.IGNORECASE) if pattern else None,
                    "lower": None if pattern else rule["term"].lower(),
                    "exclude": re.compile(rule["exclude"], re.IGNORECASE) if rule.get("exclude") else None,
                }
            )
        self.by_id = {r["id"]: r for r in self.rules}

    @classmethod
    def from_file(cls, path: Path) -> "Engine":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def advice_of(self, rule: dict) -> str:
        return rule.get("advice") or self.categories[rule["category"]]["advice"]

    def basis_of(self, rule: dict) -> str:
        return rule.get("basis") or self.categories[rule["category"]]["basis"]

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
            rw = self.expand_rewrite(m["rule"], m["text"])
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
        cat = self.categories.get(rule["category"], {})
        wanted = set(cat.get("source_ids", []) or [])
        if not wanted:
            return []
        out = []
        for s in self.meta.get("sources", []):
            if isinstance(s, dict) and s.get("id") in wanted:
                out.append(s)
        return out

    def source_by_id(self, sid: str) -> dict | None:
        for s in self.meta.get("sources", []):
            if isinstance(s, dict) and s.get("id") == sid:
                return s
        return None

    def find_matches(self, text: str, min_level: str = "low", categories: list[str] | None = None) -> list[dict]:
        if not text:
            return []
        min_w = LEVEL_WEIGHT[min_level]
        cat_set = set(categories) if categories else None
        lower_text = text.lower()
        candidates = []

        for item in self.compiled:
            rule = item["rule"]
            if LEVEL_WEIGHT[rule["level"]] < min_w:
                continue
            if cat_set is not None and rule["category"] not in cat_set:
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
                for m in item["regex"].finditer(text):
                    if m.end() == m.start():
                        continue
                    candidates.append(
                        {"start": m.start(), "end": m.end(), "rule": rule, "exclude": item["exclude"]}
                    )

        # 语境豁免
        kept = []
        for cand in candidates:
            ex = cand["exclude"]
            if ex is not None:
                ctx = text[max(0, cand["start"] - 10): min(len(text), cand["end"] + 12)]
                if ex.search(ctx):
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
            if all(cand["end"] <= c["start"] or cand["start"] >= c["end"] for c in chosen):
                chosen.append(cand)

        chosen.sort(key=lambda c: c["start"])
        for m in chosen:
            m["text"] = text[m["start"]: m["end"]]
        return chosen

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


def read_text(args: argparse.Namespace) -> str:
    if args.text is not None and args.text != "":
        return args.text
    if args.file:
        if args.file == "-":
            return sys.stdin.read()
        return Path(args.file).read_text(encoding="utf-8-sig")
    if not sys.stdin.isatty():
        return sys.stdin.read()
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
            groups[rid] = {"rule": m["rule"], "count": 0, "first_index": idx, "first_text": m["text"]}
        groups[rid]["count"] += 1
    grouped = list(groups.values())
    grouped.sort(key=lambda g: (-LEVEL_WEIGHT[g["rule"]["level"]], g["first_index"]))
    return grouped


def format_text(
    text: str, matches: list[dict], engine: Engine, color: bool, show_preview: bool = True, show_rewrite: bool = False
) -> str:
    reset = "\x1b[0m" if color else ""
    bold = "\x1b[1m" if color else ""
    dim = "\x1b[2m" if color else ""
    meta = engine.meta
    s = engine.summarize(matches)
    lines = [f"{bold}广告法违禁词检测器{reset} v{meta.get('version', '?')} · 本地运行，文案不上传", ""]

    if show_preview and text.strip():
        lines.append(f"{dim}── 标注预览 {'─' * 46}{reset}")
        lines.append(render_annotated(text.strip(), [m for m in matches if m["start"] < len(text.strip())], color)
                     if text.strip() == text else render_annotated(text, matches, color))
        lines.append("")

    if s["total"] == 0:
        lines.append("✓ 未发现命中词条。")
        lines.append(f"{dim}提示：未命中不代表一定合规，请结合商品类别、资质与语境自查。{reset}")
        lines.append("")
        lines.append(f"{dim}{meta.get('disclaimer', '')}{reset}")
        return "\n".join(lines)

    lines.append(f"── 命中明细 {'─' * 46}")
    lines.append(
        f"共 {s['total']} 处 · 高风险 {s['by_level']['high']} / 中风险 {s['by_level']['medium']} / 提示 {s['by_level']['low']}"
        f" · 涉及 {s['unique_rules']} 个词条、{s['category_count']} 个类目"
    )
    lines.append("")
    for g in group_matches(matches, engine):
        r = g["rule"]
        cat = engine.categories[r["category"]]
        lv = engine.levels[r["level"]]["name"]
        badge = f"{LEVEL_BADGE_COLOR[r['level']]}{bold}[{lv}]{reset}" if color else f"[{lv}]"
        lines.append(f"{badge} {bold}{r['term']}{reset}  ·  {cat['name']}  ×{g['count']}")
        if r.get("pattern"):
            lines.append(f"       命中示例：{g['first_text']}")
        rw = engine.expand_rewrite(r, g["first_text"])
        if rw:
            lines.append(f"       建议替换：{rw}")
        lines.append(f"       改写建议：{engine.advice_of(r)}")
        lines.append(f"       法律依据：{engine.basis_of(r)}")
        srcs = engine.sources_for_rule(r)
        if srcs:
            short = "、".join(str(x.get("short") or x.get("name")) for x in srcs)
            lines.append(f"       依据来源：{short}")
        lines.append("")
    if show_rewrite:
        draft = engine.build_rewrite(text, matches)
        lines.append(f"── 自动改写稿（机器建议，仍需人工复核）{'─' * 10}")
        lines.append(draft["text"])
        lines.append(f"{dim}已替换 {draft['replaced']} 处，仍有 {draft['unresolved']} 处需人工改写。{reset}")
        lines.append("")
    lines.append(f"{dim}{'─' * 56}{reset}")
    lines.append(f"{dim}{meta.get('disclaimer', '')}{reset}")
    return "\n".join(lines)


def format_json(text: str, matches: list[dict], engine: Engine) -> str:
    meta = engine.meta
    s = engine.summarize(matches)
    draft = engine.build_rewrite(text, matches)
    payload = {
        "tool": {"name": meta.get("name"), "version": meta.get("version"), "repo": meta.get("repo")},
        "input": {"chars": len(text)},
        "summary": s,
        "matches": [
            {
                "start": m["start"],
                "end": m["end"],
                "text": m["text"],
                "rule_id": m["rule"]["id"],
                "term": m["rule"]["term"],
                "category": m["rule"]["category"],
                "category_name": engine.categories[m["rule"]["category"]]["name"],
                "level": m["rule"]["level"],
                "level_name": engine.levels[m["rule"]["level"]]["name"],
                "advice": engine.advice_of(m["rule"]),
                "basis": engine.basis_of(m["rule"]),
                "rewrite": engine.expand_rewrite(m["rule"], m["text"]),
                "exemption": engine.categories[m["rule"]["category"]].get("exemption", ""),
                "sources": [
                    {"id": src.get("id"), "short": src.get("short"), "name": src.get("name"), "url": src.get("url")}
                    for src in engine.sources_for_rule(m["rule"])
                ],
            }
            for m in matches
        ],
        "rewrite": {
            "text": draft["text"],
            "replaced": draft["replaced"],
            "unresolved": draft["unresolved"],
        },
        "disclaimer": meta.get("disclaimer", ""),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _md_escape(value: str) -> str:
    return str(value or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def format_md(text: str, matches: list[dict], engine: Engine, include_rewrite: bool = True) -> str:
    meta = engine.meta
    s = engine.summarize(matches)
    lines = [
        f"# 广告法违禁词检测报告",
        "",
        f"- 原文：{len(text)} 字",
        f"- 命中：{s['total']} 处（高风险 {s['by_level']['high']} / 中风险 {s['by_level']['medium']} / 提示 {s['by_level']['low']}）",
        f"- 工具：广告法违禁词检测器 v{meta.get('version', '?')}（本地离线运行，文案不上传）",
        "",
        "## 命中明细",
        "",
    ]
    groups = group_matches(matches, engine)
    used_sources: list[dict] = []
    seen_src: set[str] = set()
    if not groups:
        lines.append("未发现命中词条。未命中不代表一定合规，请结合商品类别、资质与语境复核。")
    else:
        lines.append("| 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 法律依据 |")
        lines.append("|---|---|---|---|---|---|---|")
        for g in groups:
            r = g["rule"]
            rw = engine.expand_rewrite(r, g["first_text"])
            lines.append(
                "| "
                + " | ".join(
                    [
                        engine.levels[r["level"]]["name"],
                        _md_escape(r["term"]),
                        _md_escape(engine.categories[r["category"]]["name"]),
                        f"×{g['count']}",
                        _md_escape(rw) if rw else "—",
                        _md_escape(engine.advice_of(r)),
                        _md_escape(engine.basis_of(r)),
                    ]
                )
                + " |"
            )
            for src in engine.sources_for_rule(r):
                sid = src.get("id")
                if sid and sid not in seen_src:
                    seen_src.add(sid)
                    used_sources.append(src)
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
    sources = used_sources if groups else [x for x in meta.get("sources", []) if isinstance(x, dict)]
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
    lines += ["", "## 免责声明", "", f"> {meta.get('disclaimer', '')}", "", "由「广告法违禁词检测器」本地离线生成。", ""]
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
    parser.add_argument("--data", help="自定义词库 JSON 路径（默认 data/words.json）")
    parser.add_argument("--list-categories", action="store_true", help="列出全部类目 id 及词条数量后退出")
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

    data_path = Path(args.data) if args.data else DEFAULT_DATA
    try:
        engine = Engine.from_file(data_path)
    except FileNotFoundError:
        print(f"✗ 找不到词库文件：{data_path}", file=sys.stderr)
        return 3
    except (json.JSONDecodeError, KeyError) as exc:
        print(f"✗ 词库文件解析失败：{exc}", file=sys.stderr)
        return 3

    if args.version:
        print(f"adcheck v{engine.meta.get('version', '?')}（{engine.meta.get('name', '')}）")
        return 0

    if args.list_categories:
        counts = Counter(r["category"] for r in engine.rules)
        print(f"{'ID':<12} {'类目':<14} 词条数")
        for c in engine.categories.values():
            print(f"{c['id']:<12} {c['name']:<12} {counts[c['id']]}")
        return 0

    if args.category:
        unknown = [c for c in args.category if c not in engine.categories]
        if unknown:
            print(f"✗ 未知类目：{', '.join(unknown)}（用 --list-categories 查看可选值）", file=sys.stderr)
            return 2

    text = read_text(args)
    if not text:
        parser.print_help()
        return 2

    matches = engine.find_matches(text, min_level=args.min_level, categories=args.category)

    color = (
        args.format == "text"
        and not args.no_color
        and sys.stdout.isatty()
        and not os.environ.get("NO_COLOR")
    )

    if args.format == "json":
        print(format_json(text, matches, engine))
    elif args.format == "md":
        print(format_md(text, matches, engine, include_rewrite=True))
    else:
        print(format_text(text, matches, engine, color=color, show_rewrite=args.rewrite))

    if args.fail_on != "never":
        threshold = LEVEL_WEIGHT[args.fail_on]
        if any(LEVEL_WEIGHT[m["rule"]["level"]] >= threshold for m in matches):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())