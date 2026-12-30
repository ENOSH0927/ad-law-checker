#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单元测试：python -m unittest discover -s tests -v"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "words.json"
HTML_PATH = ROOT / "index.html"

_spec = importlib.util.spec_from_file_location("adcheck", ROOT / "cli" / "adcheck.py")
adcheck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(adcheck)  # type: ignore[union-attr]

DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
DEMO = (
    "姐妹们冲！这款「焕颜修护精华」是药妆级配方，纯天然植物萃取，7天见效，28天美白淡斑，还能根治痘痘、淡化痘印。\n"
    "原价599，今天现价199，全网最低价，最后一天，错过再等一年！\n"
    "无刺激、零添加，100%安全，闭眼入不踩雷～"
)


class LibraryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.rules = DATA["rules"]
        self.levels = {l["id"] for l in DATA["levels"]}
        self.cats = {c["id"] for c in DATA["categories"]}

    def test_meta_and_counts(self) -> None:
        self.assertEqual(DATA["meta"]["rule_count"], len(self.rules))
        self.assertGreaterEqual(len(self.rules), 300, "词库至少应有 300 条规则")
        self.assertIn("不构成法律意见", DATA["meta"]["disclaimer"])
        self.assertTrue(DATA["meta"]["sources"])

    def test_schema(self) -> None:
        ids, terms = set(), set()
        for r in self.rules:
            for key in ("id", "term", "category", "level"):
                self.assertTrue(r.get(key), f"缺少 {key}: {r}")
            self.assertNotIn(r["id"], ids, f"重复 id: {r['id']}")
            self.assertNotIn(r["term"], terms, f"重复词条: {r['term']}")
            ids.add(r["id"])
            terms.add(r["term"])
            self.assertIn(r["category"], self.cats)
            self.assertIn(r["level"], self.levels)

    def test_regex_rules_compile_without_lookbehind(self) -> None:
        import re

        regex_rules = [r for r in self.rules if r.get("pattern")]
        self.assertGreaterEqual(len(regex_rules), 15)
        for r in regex_rules:
            re.compile(r["pattern"])
            # 浏览器 Safari 旧版本不支持 lookbehind，词库禁止使用
            self.assertNotIn("(?<", r["pattern"], f"{r['id']} 使用了 lookbehind")
        for r in self.rules:
            if r.get("exclude"):
                re.compile(r["exclude"])

    def test_every_category_has_rules(self) -> None:
        counts = Counter(r["category"] for r in self.rules)
        for c in DATA["categories"]:
            self.assertGreater(counts[c["id"]], 0, f"{c['name']} 没有规则")
        for level in ("high", "medium", "low"):
            self.assertGreater(Counter(r["level"] for r in self.rules)[level], 0)

    def test_index_html_embedded_data_in_sync(self) -> None:
        html = HTML_PATH.read_text(encoding="utf-8")
        payload = json.dumps(DATA, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        self.assertIn("window.ADCHECK_DATA = " + payload + ";", html)


class EngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = adcheck.Engine(DATA)

    def terms(self, text: str, **kw) -> list[str]:
        return [m["text"] for m in self.engine.find_matches(text, **kw)]

    def rule_ids(self, text: str, **kw) -> set[str]:
        return {m["rule"]["id"] for m in self.engine.find_matches(text, **kw)}

    def test_demo_text_hits_expected(self) -> None:
        matches = self.engine.find_matches(DEMO)
        hits = {m["text"] for m in matches}
        for expected in ("药妆", "纯天然", "7天见效", "28天美白", "淡斑", "根治", "全网最低价", "最后一天", "100%", "无刺激", "零添加", "闭眼入"):
            self.assertIn(expected, hits, f"示例文案应命中：{expected}")
        s = self.engine.summarize(matches)
        self.assertGreaterEqual(s["total"], 12)
        self.assertGreaterEqual(s["category_count"], 5)
        self.assertEqual(s["total"], sum(s["by_level"].values()))

    def test_longest_match_wins(self) -> None:
        ms = self.engine.find_matches("全网最低价，错过再等一年")
        self.assertEqual([m["text"] for m in ms], ["全网最低价", "错过再等一年"])

    def test_context_exclusions(self) -> None:
        clean = "最高人民法院发布指导意见，市第一人民医院和第一时间回复了群众关切。"
        self.assertEqual(self.terms(clean), [])

    def test_false_positive_guards(self) -> None:
        text = "请确保本次活动的说明完整；打包过程不超过10分钟，环保上也要注意。"
        self.assertEqual(self.terms(text), [])

    def test_no_hit_on_normal_copy(self) -> None:
        text = "今天天气不错，周末去公园散步，顺便买了一杯拿铁。"
        self.assertEqual(self.terms(text), [])

    def test_level_filter(self) -> None:
        ms = self.engine.find_matches(DEMO, min_level="high")
        self.assertTrue(ms)
        self.assertTrue(all(m["rule"]["level"] == "high" for m in ms))

    def test_category_filter(self) -> None:
        ms = self.engine.find_matches(DEMO, categories=["beauty"])
        self.assertTrue(ms)
        self.assertTrue(all(m["rule"]["category"] == "beauty" for m in ms))

    def test_regex_matches_and_overlap(self) -> None:
        # 同一位置同时命中字面词“原价”（low）与正则规则，只保留更长的正则命中
        ms = self.engine.find_matches("原价599，今天现价199")
        self.assertEqual(len(ms), 1)
        self.assertIn("pattern", ms[0]["rule"])
        self.assertEqual(ms[0]["rule"]["level"], "medium")

    def test_finance_and_education_rules(self) -> None:
        self.assertIn("保本保收益", self.terms("这款理财产品保本保收益"))
        self.assertIn("稳赚不赔", self.terms("跟着老师稳赚不赔"))
        self.assertIn("签约保过", self.terms("签约保过，不过全额退款"))
        self.assertIn("保上985", self.terms("名师带队，保上985"))
        # “确保本次”不应命中“保本”
        self.assertNotIn("保本", self.terms("请确保本次活动顺利进行"))

    def test_realestate_time_regex(self) -> None:
        hits = self.terms("项目距地铁站步行5分钟，20分钟直达市中心，年升值20%。")
        self.assertTrue(any("步行5分钟" in h for h in hits), hits)
        self.assertIn("20分钟直达", hits)
        self.assertIn("年升值20%", hits)


class CliTest(unittest.TestCase):
    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = adcheck.main(argv)
        return code, buf.getvalue()

    def test_text_output(self) -> None:
        code, out = self.run_cli(["这款面霜最有效，7天见效！", "--no-color"])
        self.assertEqual(code, 0)
        self.assertIn("最有效", out)
        self.assertIn("改写建议", out)
        self.assertIn("不构成法律意见", out)

    def test_json_output(self) -> None:
        code, out = self.run_cli(["全网最低价，最后一天！", "--format", "json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertGreaterEqual(payload["summary"]["total"], 2)
        self.assertTrue(payload["matches"])
        first = payload["matches"][0]
        for key in ("start", "end", "text", "rule_id", "term", "category", "level", "advice", "basis"):
            self.assertIn(key, first)

    def test_markdown_output(self) -> None:
        code, out = self.run_cli(["签约保过", "--format", "md"])
        self.assertEqual(code, 0)
        self.assertIn("| 等级 | 词条 |", out)
        self.assertIn("保过", out)

    def test_fail_on(self) -> None:
        code, _ = self.run_cli(["全网最低价", "--fail-on", "high", "--no-color"])
        self.assertEqual(code, 1)
        code, _ = self.run_cli(["今天天气不错", "--fail-on", "high", "--no-color"])
        self.assertEqual(code, 0)

    def test_min_level_filters_out_low(self) -> None:
        code, out = self.run_cli(["原价599现价199", "--min-level", "high", "--format", "json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["summary"]["total"], 0)

    def test_list_categories_and_version(self) -> None:
        code, out = self.run_cli(["--list-categories"])
        self.assertEqual(code, 0)
        self.assertIn("absolute", out)
        code, out = self.run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("v0.1.0", out)

    def test_no_input_returns_usage_error(self) -> None:
        code, _ = self.run_cli([])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()