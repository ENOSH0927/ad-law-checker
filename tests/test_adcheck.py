#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单元测试：python -m unittest discover -s tests -v"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "words.json"
PLATFORMS_PATH = ROOT / "data" / "platforms.json"
HTML_PATH = ROOT / "index.html"

_spec = importlib.util.spec_from_file_location("adcheck", ROOT / "cli" / "adcheck.py")
adcheck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(adcheck)  # type: ignore[union-attr]

DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
PDATA = json.loads(PLATFORMS_PATH.read_text(encoding="utf-8"))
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
        self.assertEqual(DATA["meta"]["version"], "0.4.0")
        self.assertEqual(PDATA["meta"]["version"], "0.4.0")
        self.assertGreaterEqual(len(self.rules), 300, "词库至少应有 300 条规则")
        self.assertIn("不构成法律意见", DATA["meta"]["disclaimer"])
        self.assertTrue(DATA["meta"]["sources"])

    def test_structured_sources_and_category_exemptions(self) -> None:
        sources = DATA["meta"]["sources"]
        self.assertGreaterEqual(len(sources), 10)
        ids = set()
        for s in sources:
            for key in ("id", "short", "name", "authority", "published", "note"):
                self.assertTrue(s.get(key), f"来源缺少 {key}: {s}")
            self.assertTrue(str(s.get("url", "")).startswith(("http://", "https://")), f"来源缺少官方链接: {s.get('id')}")
            self.assertNotIn(s["id"], ids)
            ids.add(s["id"])
        self.assertGreaterEqual(sum(1 for s in sources if str(s.get("url", "")).startswith("https://")), 8)
        self.assertIn("ad-law-2021", ids)
        self.assertIn("nmpa-cos-label-2021", ids)
        self.assertIn("samr-evidence-2026", ids)
        for c in DATA["categories"]:
            self.assertTrue(c.get("exemption"), f"类目 {c['id']} 缺少豁免/边界说明")
            self.assertTrue(c.get("source_ids"), f"类目 {c['id']} 缺少 source_ids")
            for sid in c["source_ids"]:
                self.assertIn(sid, ids, f"类目 {c['id']} 引用了未知来源 {sid}")

    def test_rewrite_suggestions(self) -> None:
        rewrites = [r for r in self.rules if r.get("rewrite")]
        self.assertGreaterEqual(len(rewrites), 400, "应至少 400 条规则带 rewrite 建议")
        for r in rewrites:
            self.assertIsInstance(r["rewrite"], str)
            self.assertTrue(r["rewrite"].strip())
            self.assertNotIn("\n", r["rewrite"], f"{r['id']} rewrite 含换行")
            if "$" in r["rewrite"]:
                self.assertTrue(r.get("pattern"), f"{r['id']} 非正则规则不应含 $ 占位符")
                self.assertRegex(r["rewrite"], r"\$\d")
        sale042 = next(r for r in self.rules if r["id"] == "sale-042")
        self.assertEqual(sale042["pattern"].count("(") - sale042["pattern"].count("(?:"), 1)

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
        ppayload = json.dumps(PDATA, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        self.assertIn("window.ADCHECK_PLATFORMS = " + ppayload + ";", html)
        engine_src = (ROOT / "src" / "engine.js").read_text(encoding="utf-8").strip()
        self.assertIn("/* @adcheck-engine:start */\n" + engine_src + "\n/* @adcheck-engine:end */", html)

    def test_extension_generated_files_in_sync(self) -> None:
        ext = ROOT / "extension"
        payload = json.dumps(DATA, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        data_js = (ext / "data.js").read_text(encoding="utf-8")
        self.assertIn("window.ADCHECK_DATA = " + payload + ";", data_js)
        ppayload = json.dumps(PDATA, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        plat_js = (ext / "platforms.js").read_text(encoding="utf-8")
        self.assertIn("window.ADCHECK_PLATFORMS = " + ppayload + ";", plat_js)
        engine_src = (ROOT / "src" / "engine.js").read_text(encoding="utf-8")
        self.assertEqual((ext / "engine.js").read_text(encoding="utf-8").split("\n", 1)[1], engine_src)
        manifest = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.4.0")
        self.assertEqual(
            manifest["content_scripts"][0]["js"],
            ["vendor/opencc-js/t2cn.js", "engine.js", "data.js", "platforms.js", "content.js"],
        )
        # opencc-js 已内嵌到 index.html，并在扩展 vendor 目录保留副本与许可证
        html = HTML_PATH.read_text(encoding="utf-8")
        self.assertIn("/* @adcheck-opencc:start */", html)
        self.assertIn("globalThis:n||self).OpenCC", html)
        ext_opencc = (ext / "vendor" / "opencc-js" / "t2cn.js").read_text(encoding="utf-8")
        vendor_opencc = (ROOT / "vendor" / "opencc-js" / "t2cn.js").read_text(encoding="utf-8").strip()
        self.assertTrue(ext_opencc.strip().endswith(vendor_opencc))
        for rel in ("LICENSE", "THIRD_PARTY_LICENSES.md", "LICENSES/Apache-2.0.txt"):
            self.assertTrue((ext / "vendor" / "opencc-js" / rel).exists(), rel)
        popup = (ext / "popup.html").read_text(encoding="utf-8")
        self.assertLess(popup.index('vendor/opencc-js/t2cn.js'), popup.index('src="engine.js"'))


class PlatformLibraryTest(unittest.TestCase):
    def test_platform_meta_and_schema(self) -> None:
        self.assertEqual(PDATA["meta"]["platform_count"], len(PDATA["platforms"]))
        self.assertEqual(PDATA["meta"]["platform_rule_count"], len(PDATA["rules"]))
        self.assertEqual(len(PDATA["platforms"]), 10)
        self.assertGreaterEqual(len(PDATA["rules"]), 100)
        self.assertGreaterEqual(len(PDATA["sources"]), 30)
        self.assertTrue(PDATA["meta"]["disclaimer"])
        pids = [p["id"] for p in PDATA["platforms"]]
        self.assertEqual(len(pids), len(set(pids)))
        self.assertEqual(set(pids), {"xiaohongshu", "douyin", "wechat", "weibo", "bilibili", "zhihu", "kuaishou", "taobao", "jd", "pdd"})
        sids = {s["id"] for s in PDATA["sources"]}
        self.assertEqual(len(sids), len(PDATA["sources"]))
        for s in PDATA["sources"]:
            for key in ("id", "short", "name", "authority", "url", "note"):
                self.assertTrue(s.get(key), f"平台来源缺少 {key}: {s}")
            self.assertTrue(str(s["url"]).startswith(("http://", "https://")))
        cids = {c["id"] for c in PDATA["categories"]}
        levels = {l["id"] for l in PDATA["levels"]}
        seen = set()
        used_platforms = set()
        for r in PDATA["rules"]:
            for key in ("id", "term", "platforms", "category", "level", "basis", "source_ids", "rewrite"):
                self.assertTrue(r.get(key), f"平台规则缺少 {key}: {r.get('id')}")
            self.assertNotIn(r["id"], seen, f"平台规则重复 id: {r['id']}")
            seen.add(r["id"])
            self.assertIn(r["category"], cids)
            self.assertIn(r["level"], levels)
            self.assertTrue(set(r["platforms"]) <= set(pids), r["id"])
            used_platforms.update(r["platforms"])
            for sid in r["source_ids"]:
                self.assertIn(sid, sids, f"{r['id']} 引用了未知来源 {sid}")
            if r.get("pattern"):
                import re
                re.compile(r["pattern"])
                re.compile(r["exclude"]) if r.get("exclude") else None
                self.assertNotIn("(?<", r["pattern"], f"{r['id']} 使用了 lookbehind")
            self.assertNotIn("\n", r["rewrite"])
        self.assertEqual(used_platforms, set(pids), "每个平台都应至少有一条平台规则")
        for p in PDATA["platforms"]:
            self.assertIn(p["group"], {"内容社区", "电商平台"})

    def test_platform_rules_by_platform(self) -> None:
        by_platform = Counter()
        for r in PDATA["rules"]:
            for p in r["platforms"]:
                by_platform[p] += 1
        self.assertGreaterEqual(by_platform["xiaohongshu"], 15)
        self.assertGreaterEqual(by_platform["taobao"], 20)
        self.assertGreaterEqual(by_platform["jd"], 20)
        self.assertGreaterEqual(by_platform["pdd"], 20)


class EngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = adcheck.Engine(DATA, PDATA)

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

    def test_expand_rewrite_capture_group(self) -> None:
        rule = self.engine.by_id["sale-042"]
        self.assertEqual(self.engine.expand_rewrite(rule, "原价599，今天现价199"), "活动价 199 元（优惠真实、规则清晰）")
        rule2 = self.engine.by_id["abs-001"]
        self.assertEqual(self.engine.expand_rewrite(rule2, "最好"), rule2["rewrite"])

    def test_build_rewrite_report(self) -> None:
        matches = self.engine.find_matches(DEMO)
        draft = self.engine.build_rewrite(DEMO, matches)
        self.assertEqual(draft["replaced"] + draft["unresolved"], len(matches))
        self.assertGreaterEqual(draft["replaced"], 10)
        self.assertNotEqual(draft["text"], DEMO)
        self.assertNotIn("药妆", draft["text"])
        self.assertIn("活动价 199 元", draft["text"])
        self.assertEqual("".join(seg["text"] for seg in draft["segments"]), draft["text"])
        # 无命中时改写稿即原文
        self.assertEqual(self.engine.build_rewrite("今天天气不错", [])["text"], "今天天气不错")

    def test_sources_for_rule(self) -> None:
        srcs = self.engine.sources_for_rule(self.engine.by_id["cos-001"])
        ids = [s["id"] for s in srcs]
        self.assertIn("nmpa-cos-label-2021", ids)
        self.assertIn("ad-law-2021", ids)
        self.assertTrue(all(str(s["url"]).startswith(("http://", "https://")) for s in srcs))
        self.assertTrue(self.engine.categories["beauty"].get("exemption"))

    def test_cli_markdown_includes_rewrite_and_sources(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            adcheck.main(["原价599现价199", "--format", "md"])
        out = buf.getvalue()
        self.assertIn("建议替换", out)
        self.assertIn("活动价 199 元", out)
        self.assertIn("## 改写稿（机器建议）", out)
        self.assertIn("## 依据来源", out)
        self.assertIn("明码标价和禁止价格欺诈规定", out)

    # ---- v0.3 平台规则 ----
    def test_platform_scope_filtering(self) -> None:
        text = "姐妹们看我主页，加我微信领福利，评论区扣1"
        xhs = {m["rule"]["id"] for m in self.engine.find_platform_matches(text, platforms=["xiaohongshu"])}
        self.assertIn("xhs-001", xhs)
        self.assertIn("xhs-005", xhs)
        self.assertIn("xhs-017", xhs)
        dy = {m["rule"]["id"] for m in self.engine.find_platform_matches(text, platforms=["douyin"])}
        self.assertNotIn("xhs-001", dy)
        self.assertIn("all-001", dy)
        none = self.engine.find_platform_matches(text, platforms=["jd"])
        self.assertFalse(any(m["rule"]["id"].startswith("xhs-") for m in none))
        # 未指定平台时扫描全部平台
        all_hits = {m["rule"]["id"] for m in self.engine.find_platform_matches(text)}
        self.assertIn("xhs-001", all_hits)
        self.assertIn("xhs-005", all_hits)
        self.assertIn("xhs-017", all_hits)

    def test_ecommerce_rules_scoped_to_marketplace(self) -> None:
        text = "会员到手价199，好评返现"
        tb = {m["rule"]["id"] for m in self.engine.find_platform_matches(text, platforms=["taobao"])}
        jd = {m["rule"]["id"] for m in self.engine.find_platform_matches(text, platforms=["jd"])}
        self.assertIn("tb-001", tb)
        self.assertIn("ec-001", tb)
        self.assertNotIn("tb-001", jd)
        self.assertIn("ec-001", jd)
        xhs = self.engine.find_platform_matches(text, platforms=["xiaohongshu"])
        self.assertEqual(xhs, [])

    def test_platform_sources_and_metadata(self) -> None:
        rule = next(r for r in PDATA["rules"] if r["id"] == "xhs-001")
        srcs = self.engine.sources_for_rule(rule)
        ids = [s["id"] for s in srcs]
        self.assertIn("xhs-pgy-diversion", ids)
        self.assertTrue(all(str(s["url"]).startswith(("http://", "https://")) for s in srcs))
        self.assertEqual(self.engine.category_of(rule)["id"], rule["category"])
        plats = self.engine.platforms_of(rule)
        self.assertEqual([p["id"] for p in plats], rule["platforms"])
        self.assertIn("xiaohongshu", self.engine.platforms)
        self.assertTrue(self.engine.exemption_of(rule))

    def test_platform_literal_rewrites_do_not_self_hit(self) -> None:
        bad = []
        for r in PDATA["rules"]:
            if r.get("pattern"):
                continue
            hits = self.engine.find_platform_matches(r["rewrite"], platforms=r["platforms"])
            same = [h for h in hits if h["rule"]["id"] == r["id"]]
            if same:
                bad.append(f"{r['id']}（{r['term']}）→ {r['rewrite']}")
        self.assertEqual(bad, [], f"平台规则改写后仍命中自身：{bad[:5]}")

    def test_platform_rewrite_report(self) -> None:
        text = "姐妹们看我主页，加我微信领福利，7天见效"
        national = self.engine.find_matches(text)
        plat = self.engine.find_platform_matches(text, platforms=["xiaohongshu"])
        self.assertTrue(national and plat)
        combined = sorted(national + plat, key=lambda m: m["start"])
        draft = self.engine.build_rewrite(text, combined)
        self.assertEqual(draft["replaced"] + draft["unresolved"], len(national) + len(plat))
        self.assertNotIn("加我微信", draft["text"])
        self.assertNotIn("7天见效", draft["text"])


class NormalizationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = adcheck.Engine.from_file(DATA_PATH, PLATFORMS_PATH)

    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = adcheck.main(argv)
        return code, buf.getvalue()

    def test_t2s_library_and_normalizer(self) -> None:
        payload = json.loads((ROOT / "data" / "t2s.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["meta"]["source"], "opencc-js")
        self.assertEqual(payload["meta"]["version"], "1.4.2")
        self.assertEqual(payload["meta"]["entry_count"], len(payload["map"]))
        self.assertGreaterEqual(len(payload["map"]), 3000)
        self.assertEqual(payload["map"]["藥"], "药")
        self.assertTrue(self.engine.normalizer is not None and self.engine.normalizer.has_t2s)
        self.assertIn("opencc-js", self.engine.normalizer.method)
        # 全角转半角只处理字母、数字与常见符号，保留中文全角标点
        norm, starts, ends = self.engine.normalizer.normalize("你好，世界！１００％（活动）")
        self.assertEqual(norm, "你好，世界！100%（活动）")
        self.assertEqual(len(norm), len(starts))
        self.assertEqual(len(norm), len(ends))

    def test_traditional_and_fullwidth_hits_map_back_to_original(self) -> None:
        text = "這款藥妝級配方，7天見效，全網最低價，１００％安全！"
        ms = self.engine.find_matches(text)
        by_matched = {m["matched_text"]: m for m in ms}
        for norm_term in ("药妆", "7天见效", "全网最低价", "100%"):
            self.assertIn(norm_term, by_matched, f"应归一化命中：{norm_term}")
        for m in ms:
            self.assertEqual(text[m["start"]: m["end"]], m["text"], "偏移必须落在原文上")
            self.assertEqual(m["matched_text"], m["text"].translate(str.maketrans("藥妝見網價１００％", "药妆见网价100%")))
            if m["text"] != m["matched_text"]:
                self.assertTrue(m.get("normalized"))
        self.assertEqual(by_matched["全网最低价"]["text"], "全網最低價")
        self.assertEqual(by_matched["全网最低价"]["matched_text"], "全网最低价")
        self.assertEqual(by_matched["100%"]["text"], "１００％")
        self.assertEqual(by_matched["100%"]["matched_text"], "100%")
        self.assertEqual(by_matched["7天见效"]["text"], "7天見效")
        self.assertEqual(self.engine.normalizer.normalize("藥妝")[0], "药妆")

    def test_traditional_rewrite_capture_group(self) -> None:
        text = "原價５９９，今天現價１９９"
        ms = self.engine.find_matches(text)
        self.assertEqual(len(ms), 1)
        self.assertEqual(ms[0]["rule"]["id"], "sale-042")
        self.assertEqual(ms[0]["matched_text"], "原价599，今天现价199")
        draft = self.engine.build_rewrite(text, ms)
        self.assertEqual(draft["text"], "活动价 199 元（优惠真实、规则清晰）")
        self.assertEqual(draft["replaced"], 1)
        self.assertEqual(draft["unresolved"], 0)
        code, out = self.run_cli([text, "--rewrite", "--no-color"])
        self.assertEqual(code, 0)
        self.assertIn("活动价 199 元（优惠真实、规则清晰）", out)
        self.assertNotIn("$1", out)

    def test_traditional_platform_rules(self) -> None:
        text = "看我主頁，加我微信領福利"
        ms = self.engine.find_platform_matches(text, platforms=["xiaohongshu"])
        ids = {m["rule"]["id"] for m in ms}
        self.assertIn("xhs-001", ids)
        for m in ms:
            self.assertEqual(text[m["start"]: m["end"]], m["text"])
        xhs001 = next(m for m in ms if m["rule"]["id"] == "xhs-001")
        self.assertEqual(xhs001["text"], "看我主頁")
        self.assertEqual(xhs001["matched_text"], "看我主页")

    def test_fullwidth_wechat_id_pattern(self) -> None:
        ms = self.engine.find_platform_matches("ＶＸ：ａｂｃｄ１２３４", platforms=["douyin"])
        self.assertTrue(any(m["rule"]["id"] == "dy-013" for m in ms), [m["rule"]["id"] for m in ms])

    def test_comma_is_preserved_for_regex_context(self) -> None:
        text = "项目距地铁站步行5分钟，20分钟直达市中心，年升值20%。"
        terms = [m["text"] for m in self.engine.find_matches(text)]
        self.assertIn("距地铁站步行5分钟", terms)
        self.assertIn("20分钟直达", terms)
        self.assertIn("年升值20%", terms)
        self.assertNotIn("距地铁站步行5分钟，20分钟", terms)

    def test_no_normalize_switch(self) -> None:
        raw = adcheck.Engine(DATA, PDATA, normalize=False)
        self.assertIsNone(raw.normalizer)
        self.assertEqual([m["text"] for m in raw.find_matches("全網最低價")], [])
        code, out = self.run_cli(["全網最低價", "--format", "json", "--no-platform", "--no-normalize"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertFalse(payload["normalization"]["enabled"])
        self.assertNotIn("全网最低价", {m["term"] for m in payload["matches"]})
        code, out = self.run_cli(["全網最低價", "--format", "json", "--no-platform"])
        payload = json.loads(out)
        self.assertTrue(payload["normalization"]["enabled"])
        self.assertIn("全网最低价", {m["term"] for m in payload["matches"]})
        hit = next(m for m in payload["matches"] if m["term"] == "全网最低价")
        self.assertEqual(hit["text"], "全網最低價")
        self.assertEqual(hit["normalized_text"], "全网最低价")


class PlatformCliTest(unittest.TestCase):
    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = adcheck.main(argv)
        return code, buf.getvalue()

    def test_cli_platform_default_all(self) -> None:
        code, out = self.run_cli(["小红书笔记：姐妹们看我主页，加我微信领福利，评论区扣1", "--format", "json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(len(payload["platforms_checked"]), len(PDATA["platforms"]))
        self.assertGreaterEqual(payload["platform_summary"]["total"], 3)
        ids = {m["rule_id"] for m in payload["platform_matches"]}
        self.assertIn("xhs-001", ids)
        self.assertIn("xhs-005", ids)
        xhs = next(m for m in payload["platform_matches"] if m["rule_id"] == "xhs-001")
        self.assertEqual(xhs["scope"], "platform")
        self.assertIn("xiaohongshu", xhs["platforms"])
        self.assertTrue(xhs["sources"])
        self.assertTrue(payload["platform_rewrite"]["text"])

    def test_cli_platform_filter_limits_rules(self) -> None:
        text = "姐妹们看我主页，加我微信领福利"
        code, out = self.run_cli([text, "--format", "json", "--platform", "douyin"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        ids = {m["rule_id"] for m in payload["platform_matches"]}
        self.assertNotIn("xhs-001", ids)
        self.assertIn("all-001", ids)
        code, out = self.run_cli([text, "--format", "json", "--platform", "xiaohongshu"])
        ids = {m["rule_id"] for m in json.loads(out)["platform_matches"]}
        self.assertIn("xhs-001", ids)
        self.assertIn("xhs-005", ids)
        code, out = self.run_cli([text, "--format", "json", "--platform", "xiaohongshu,taobao"])
        self.assertEqual(len(json.loads(out)["platforms_checked"]), 2)
        self.assertEqual({p["id"] for p in json.loads(out)["platforms_checked"]}, {"xiaohongshu", "taobao"})

    def test_cli_no_platform_disables_platform_rules(self) -> None:
        code, out = self.run_cli(["看我主页", "--format", "json", "--no-platform"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertNotIn("platform_summary", payload)
        self.assertEqual(payload.get("platform_matches", []), [])
        # 关闭平台规则后，仅平台命中的文案不应触发 --fail-on
        code, _ = self.run_cli(["看我主页", "--fail-on", "high", "--no-platform"])
        self.assertEqual(code, 0)
        # 默认开启平台规则时，高风险平台命中触发 --fail-on
        code, _ = self.run_cli(["看我主页", "--fail-on", "high"])
        self.assertEqual(code, 1)

    def test_cli_platform_markdown_and_text(self) -> None:
        code, out = self.run_cli(["姐妹们看我主页，加我微信领福利，7天见效", "--format", "md"])
        self.assertEqual(code, 0)
        self.assertIn("## 平台规则命中", out)
        self.assertIn("小红书", out)
        self.assertIn("看我主页", out)
        self.assertIn("平台规则改写稿", out)
        self.assertIn("小红书蒲公英内容合作规范", out)
        code, out = self.run_cli(["看我主页", "--no-color", "--platform", "xiaohongshu", "--rewrite"])
        self.assertEqual(code, 0)
        self.assertIn("平台规则", out)
        self.assertIn("小红书", out)
        self.assertIn("平台规则自动改写稿", out)

    def test_cli_list_platforms(self) -> None:
        code, out = self.run_cli(["--list-platforms"])
        self.assertEqual(code, 0)
        for pid in ("xiaohongshu", "douyin", "wechat", "taobao", "jd", "pdd"):
            self.assertIn(pid, out)
        self.assertIn("规则数", out)
        self.assertIn("27", out)  # 淘宝/天猫含电商通用规则后的规则数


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
        for key in ("start", "end", "text", "rule_id", "term", "category", "level", "advice", "basis", "rewrite", "exemption", "sources"):
            self.assertIn(key, first)
        self.assertTrue(first["sources"])
        self.assertIn("text", payload["rewrite"])
        self.assertIn("replaced", payload["rewrite"])

    def test_markdown_output(self) -> None:
        code, out = self.run_cli(["签约保过", "--format", "md"])
        self.assertEqual(code, 0)
        self.assertIn("| 等级 | 词条 |", out)
        self.assertIn("保过", out)
        self.assertIn("## 改写稿（机器建议）", out)

    def test_text_rewrite_flag(self) -> None:
        code, out = self.run_cli(["原价599现价199", "--rewrite", "--no-color"])
        self.assertEqual(code, 0)
        self.assertIn("自动改写稿", out)
        self.assertIn("活动价 199 元", out)
        code, out = self.run_cli(["原价599现价199", "--no-color"])
        self.assertEqual(code, 0)
        self.assertNotIn("自动改写稿", out)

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
        self.assertIn("v0.4.0", out)
        self.assertIn("10 个平台", out)

    def test_no_input_returns_usage_error(self) -> None:
        code, _ = self.run_cli([])
        self.assertEqual(code, 2)


class StdinEncodingTest(unittest.TestCase):
    """Windows stdin / 文件编码回归（P0 第 1 条）：不依赖 sys.stdin 的默认 locale 编码。"""

    def run_cli(
        self,
        argv: list[str],
        stdin: object | None = None,
        stderr: io.StringIO | None = None,
    ) -> tuple[int, str]:
        buf = io.StringIO()
        err = stderr if stderr is not None else io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            if stdin is not None:
                with mock.patch.object(adcheck.sys, "stdin", stdin):
                    code = adcheck.main(argv)
            else:
                code = adcheck.main(argv)
        return code, buf.getvalue()

    def test_stdin_utf8_bytes_under_cp936_locale(self) -> None:
        # 模拟中文 Windows：sys.stdin 默认按 cp936 解码，但管道里实际是 UTF-8 字节（cmd type / PowerShell 7）
        raw = "这款面霜全网最好用，7天见效".encode("utf-8")
        stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="cp936")
        code, out = self.run_cli(["--format", "json", "--no-platform"], stdin=stdin)
        self.assertEqual(code, 0)
        rule_ids = {m["rule_id"] for m in json.loads(out)["matches"]}
        self.assertIn("abs-001", rule_ids)  # 最好
        self.assertIn("claim-052", rule_ids)  # 7天见效（正则规则）

    def test_file_dash_reads_stdin_bytes(self) -> None:
        stdin = io.TextIOWrapper(io.BytesIO("全网最低价".encode("utf-8")), encoding="cp936")
        code, out = self.run_cli(["--file", "-", "--no-color", "--no-platform"], stdin=stdin)
        self.assertEqual(code, 0)
        self.assertIn("全网最低价", out)
        self.assertIn("共 1 处", out)

    def test_stdin_gbk_bytes_fallback(self) -> None:
        # cmd 管道 GBK 文件（Windows 记事本 ANSI）：UTF-8 解码失败后回退 GB18030
        stdin = io.TextIOWrapper(io.BytesIO("全网最低价".encode("gb18030")), encoding="utf-8")
        code, out = self.run_cli(["--no-color", "--no-platform"], stdin=stdin)
        self.assertEqual(code, 0)
        self.assertIn("全网最低价", out)

    def test_stdin_utf8_bom_is_stripped(self) -> None:
        raw = b"\xef\xbb\xbf" + "全网最低价".encode("utf-8")
        stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
        code, out = self.run_cli(["--no-color", "--no-platform"], stdin=stdin)
        self.assertEqual(code, 0)
        self.assertNotIn("\ufeff", out)
        self.assertIn("全网最低价", out)

    def test_stdin_text_stream_without_buffer(self) -> None:
        # 兼容测试替身等只有 read()、没有 .buffer 的文本流
        code, out = self.run_cli(["--no-color", "--no-platform"], stdin=io.StringIO("全网最低价"))
        self.assertEqual(code, 0)
        self.assertIn("全网最低价", out)

    def test_stdin_none_behaves_like_no_input(self) -> None:
        # 无标准输入的运行环境（如 pythonw / 部分 CI 服务）不应抛 AttributeError
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            with mock.patch.object(adcheck.sys, "stdin", None):
                code = adcheck.main(["--no-color"])
        self.assertEqual(code, 2)
        self.assertIn("usage", buf.getvalue().lower())

    def test_powershell_ascii_mangled_stdin_warns(self) -> None:
        # PowerShell 5.1 默认管道编码是 ASCII，中文在进入 Python 前已变成 '?'，只能给出可操作提示
        stdin = io.TextIOWrapper(io.BytesIO(b"??????7???"), encoding="ascii")
        err = io.StringIO()
        code, out = self.run_cli(["--no-color", "--no-platform"], stdin=stdin, stderr=err)
        self.assertEqual(code, 0)
        self.assertIn("未发现", out)
        self.assertIn("$OutputEncoding", err.getvalue())
        self.assertIn("--file", err.getvalue())

    def test_file_gbk_utf16_utf8_encodings(self) -> None:
        text = "这款面霜全网最好用，7天见效"
        cases = (
            ("gbk.txt", text.encode("gb18030")),
            ("utf16.txt", text.encode("utf-16")),
            ("utf8.txt", text.encode("utf-8-sig")),
        )
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in cases:
                path = Path(tmp) / name
                path.write_bytes(data)
                code, out = self.run_cli(["--file", str(path), "--no-color", "--no-platform"])
                self.assertEqual(code, 0, name)
                self.assertIn("最好", out, name)
                self.assertIn("7天见效", out, name)


class InputFileErrorTest(unittest.TestCase):
    """--file 路径不存在 / 不可读：退出码 2 + 明确 stderr 提示，不抛 traceback。"""

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = adcheck.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_missing_file_reports_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "不存在的文案.txt"
            code, out, err = self.run_cli(["--file", str(missing), "--no-color"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn(f"✗ 找不到输入文件：{missing}", err)
        self.assertNotIn("Traceback", err)

    def test_directory_as_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = self.run_cli(["--file", tmp, "--no-color"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn(f"✗ 无法读取输入文件：{tmp}", err)
        self.assertNotIn("Traceback", err)


class ExplainTest(unittest.TestCase):
    """--explain 诊断视图（P0 升级项 A）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = adcheck.Engine(DATA, PDATA)

    def run_cli(self, argv: list[str], stderr: io.StringIO | None = None) -> tuple[int, str]:
        buf = io.StringIO()
        err = stderr if stderr is not None else io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = adcheck.main(argv)
        return code, buf.getvalue()

    def test_default_output_unchanged(self) -> None:
        code, out = self.run_cli(["全网最低价", "--format", "json", "--no-platform"])
        self.assertEqual(code, 0)
        self.assertNotIn("explain", json.loads(out))
        code, out = self.run_cli(["全网最低价", "--no-color", "--no-platform"])
        self.assertNotIn("解释（--explain", out)

    def test_explain_exclude(self) -> None:
        ex = self.engine.explain("最高人民法院发布指导意见", platforms=[])
        self.assertEqual(ex["schema_version"], "1.1")
        self.assertEqual(ex["summary"]["kept"], 0)
        self.assertEqual(ex["summary"]["dropped_exclude"], 1)
        item = ex["dropped"][0]
        self.assertEqual(item["rule_id"], "abs-173")
        self.assertEqual(item["reason"], "exclude")
        self.assertEqual(item["text"], "最高")
        self.assertEqual(item["scope"], "national")
        self.assertIn("最高人民法院", item["context"])
        self.assertEqual(item["context_start"], 0)
        self.assertIn("人民法院", item["exclude_pattern"])

    def test_explain_overlap(self) -> None:
        ex = self.engine.explain("全网最低价", platforms=[])
        self.assertEqual([k["rule_id"] for k in ex["kept"]], ["abs-154"])
        overlaps = {d["rule_id"]: d for d in ex["dropped"] if d["reason"] == "overlap"}
        self.assertIn("abs-009", overlaps)
        self.assertEqual(overlaps["abs-009"]["winner"], "abs-154")
        self.assertEqual((overlaps["abs-009"]["start"], overlaps["abs-009"]["end"]), (2, 5))

    def test_explain_platform_scope(self) -> None:
        text = "姐妹们看我主页，加我微信领福利"
        ex = self.engine.explain(text, platforms=["xiaohongshu"])
        self.assertEqual(ex["summary"]["kept"], len(ex["kept"]))
        kept_ids = {k["rule_id"]: k["scope"] for k in ex["kept"]}
        self.assertEqual(kept_ids.get("xhs-001"), "platform")
        only_nat = self.engine.explain(text, platforms=[])
        self.assertTrue(all(k["scope"] == "national" for k in only_nat["kept"]))

    def test_explain_skipped_by_level(self) -> None:
        ex = self.engine.explain("原价599现价199", min_level="high", platforms=[])
        self.assertEqual(ex["summary"]["kept"], 0)
        self.assertEqual(ex["summary"]["candidates"], 0)
        self.assertGreater(ex["summary"]["skipped"]["level"], 0)
        ex2 = self.engine.explain("原价599现价199", platforms=[])
        self.assertGreaterEqual(ex2["summary"]["candidates"], 1)

    def test_explain_skipped_by_category(self) -> None:
        ex = self.engine.explain("全网最低价", categories=["beauty"], platforms=[])
        self.assertGreater(ex["summary"]["skipped"]["category"], 0)
        self.assertEqual(ex["summary"]["kept"], 0)

    def test_explain_normalized_positions(self) -> None:
        ex = self.engine.explain("全網最低價", platforms=[])
        self.assertEqual(len(ex["kept"]), 1)
        item = ex["kept"][0]
        self.assertEqual(item["rule_id"], "abs-154")
        self.assertEqual(item["text"], "全網最低價")
        self.assertEqual((item["start"], item["end"]), (0, 5))

    def test_explain_cli_json_and_text(self) -> None:
        code, out = self.run_cli(["最高人民法院发布指导意见，全网最低价", "--explain", "--format", "json", "--no-platform"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["explain"]["schema_version"], "1.1")
        self.assertEqual(payload["explain"]["summary"]["kept"], 1)
        self.assertEqual(set(payload["explain"]["summary"]["skipped"]), {"level", "category", "platform"})
        self.assertEqual(payload["explain"]["kept"][0]["rule_id"], "abs-154")
        code, out = self.run_cli(["最高人民法院发布指导意见", "--explain", "--no-color", "--no-platform"])
        self.assertEqual(code, 0)
        self.assertIn("解释（--explain", out)
        self.assertIn("语境豁免", out)
        self.assertIn("abs-173", out)

    def test_explain_md_rejected(self) -> None:
        err = io.StringIO()
        code, out = self.run_cli(["全网最低价", "--explain", "--format", "md"], stderr=err)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("--explain", err.getvalue())
        self.assertIn("md", err.getvalue())

    def test_explain_fail_on_unchanged(self) -> None:
        code, _ = self.run_cli(["全网最低价", "--explain", "--fail-on", "high", "--no-color"])
        self.assertEqual(code, 1)
        code, _ = self.run_cli(["今天天气不错", "--explain", "--fail-on", "high", "--no-color"])
        self.assertEqual(code, 0)

    def test_explain_truncated_limit(self) -> None:
        with mock.patch.object(adcheck, "EXPLAIN_LIMIT", 2):
            ex = self.engine.explain("最高人民法院，最高气温，第一时间", platforms=[])
        self.assertTrue(ex["summary"]["truncated"])
        self.assertEqual(len(ex["dropped"]), 2)
        self.assertEqual(ex["summary"]["dropped_exclude"], 3)

    def test_explain_matches_default_results(self) -> None:
        text = "全网最低价，7天见效，签约保过"
        ex = self.engine.explain(text, platforms=[])
        ms = self.engine.find_matches(text)
        self.assertEqual(
            [(k["rule_id"], k["start"], k["end"]) for k in ex["kept"]],
            [(m["rule"]["id"], m["start"], m["end"]) for m in ms],
        )


class SentenceContextTest(unittest.TestCase):
    """句子级语境识别（data.context）：叙述 / 引用类绝对化用语剔除与反例保护。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = adcheck.Engine(DATA, PDATA)

    def ids(self, text: str) -> list[str]:
        return [m["rule"]["id"] for m in self.engine.find_matches(text)]

    def test_narrative_reported_superlative_is_dropped(self) -> None:
        text = "我最近在学游泳，教练说我是他带过学得最快的学员。"
        self.assertEqual(self.ids(text), [])
        ex = self.engine.explain(text, platforms=[])
        self.assertEqual(ex["summary"]["kept"], 0)
        self.assertEqual(ex["summary"]["dropped_context"], 1)
        item = ex["dropped"][0]
        self.assertEqual(item["rule_id"], "abs-040")
        self.assertEqual(item["reason"], "context")
        self.assertEqual(item["signal"], "narrative")
        self.assertEqual(item["signal_label"], "个人叙述 / 他人转述")
        self.assertEqual(item["text"], "最快")
        self.assertEqual((item["start"], item["end"]), (18, 20))
        self.assertEqual(item["sentence"], text)
        self.assertEqual((item["sentence_start"], item["sentence_end"]), (0, len(text)))

    def test_narrative_variants(self) -> None:
        for text in ("妈妈说我做的饭最好吃。", "老师夸我字写得最好。", "医生说我恢复得最好。"):
            self.assertEqual(self.ids(text), [], text)

    def test_narrative_keeps_non_narrative_first_person(self) -> None:
        # 「我敢说」是自称而非他人转述；「我朋友说面霜最好用」缺少「得 / 的」补语
        self.assertEqual(self.ids("我敢说这是全网最低价"), ["abs-154"])
        self.assertEqual(self.ids("我朋友说面霜最好用"), ["abs-001"])

    def test_experience_context_drops_first_person_comparison(self) -> None:
        for text in ("这是我用过最好的面霜", "这家店的服务是我见过最好的，下次还来。", "妈妈做的菜是我吃过最好吃的。"):
            self.assertEqual(self.ids(text), [], text)
        ex = self.engine.explain("这是我用过最好的面霜", platforms=[])
        self.assertEqual(ex["summary"]["dropped_context"], 1)
        item = ex["dropped"][0]
        self.assertEqual((item["rule_id"], item["signal"], item["signal_label"]), ("abs-001", "experience", "第一人称体验比较"))
        # 反例：非第一人称 / 商家口吻 / 同分句营销信号
        self.assertEqual(self.ids("我们家用过最好的面霜"), ["abs-001"])
        self.assertEqual(self.ids("朋友用过最好的面霜"), ["abs-001"])
        self.assertEqual(self.ids("我推荐你用最好的面霜"), ["abs-001"])

    def test_comma_clause_guard_only_checks_match_clause(self) -> None:
        # 营销信号在另一分句时不再阻止剔除（按逗号分句判定）
        self.assertEqual(self.ids("教练说我是学得最快的，快来报名！"), [])
        self.assertEqual(self.ids("闺蜜说我的皮肤最好，全靠这款精华"), [])
        ex = self.engine.explain("教练说我是学得最快的，快来报名！", platforms=[])
        self.assertEqual(ex["dropped"][0]["signal"], "narrative")
        self.assertEqual(ex["dropped"][0]["sentence"], "教练说我是学得最快的，快来报名！")
        # 营销信号与命中同分句时仍不剔除
        self.assertEqual(self.ids("这款面霜是我用过最好的，敏感肌也能用"), ["abs-001"])

    def test_citation_law_quote_is_dropped(self) -> None:
        text = "《广告法》第九条规定，广告不得使用“国家级”“最高级”“最佳”等用语。"
        self.assertEqual(self.ids(text), [])
        ex = self.engine.explain(text, platforms=[])
        self.assertEqual(ex["summary"]["dropped_context"], 4)
        self.assertEqual({d["signal"] for d in ex["dropped"]}, {"citation"})
        self.assertEqual({d["rule_id"] for d in ex["dropped"]}, {"abs-062", "abs-012", "abs-002", "abs-173"})
        self.assertTrue(all(d["reason"] == "context" and d["sentence"] == text for d in ex["dropped"]))

    def test_citation_list_and_meta_term(self) -> None:
        # 「绝对化用语」里的「绝对」由 abs-180 的 exclude 豁免，其余由 citation 剔除
        self.assertEqual(self.ids("绝对化用语包括“最”“第一”“国家级”等，写文案时要避开。"), [])
        self.assertEqual(self.ids("广告法明确规定不得使用最好等极限词。"), [])

    def test_citation_keeps_ad_claims(self) -> None:
        self.assertEqual(self.ids("《广告法》规定不能用“最”字，但XX牌面霜最好用"), ["abs-001"])
        self.assertEqual(self.ids("本产品符合国家标准，是行业最好的选择"), ["abs-001"])
        self.assertEqual(self.ids("《广告法》规定，广告不得使用“国家级”等用语，但XX品牌是国家级认证"), ["abs-062"])

    def test_context_only_applies_to_configured_categories(self) -> None:
        # fin-001「保本」属于 finance，不参与句子语境识别
        self.assertEqual(self.ids("我妈让我帮她看看这个理财产品，说是保本的。"), ["fin-001"])

    def test_context_sentence_boundaries(self) -> None:
        self.assertEqual(self.ids("教练说我是学得最快的。这款面霜全网最低价！"), ["abs-154"])
        self.assertEqual(self.ids("全网最低价！教练说我是学得最快的。"), ["abs-154"])

    def test_context_normalized_positions(self) -> None:
        text = "我最近在學游泳，教練說我是他帶過學得最快的學員。"
        self.assertEqual(self.ids(text), [])
        ex = self.engine.explain(text, platforms=[])
        item = ex["dropped"][0]
        self.assertEqual(item["rule_id"], "abs-040")
        self.assertEqual(item["signal"], "narrative")
        self.assertEqual((item["start"], item["end"]), (18, 20))
        self.assertEqual(item["text"], "最快")
        self.assertEqual(item["sentence"], text)

    def test_context_disabled_when_data_has_no_context(self) -> None:
        data = {k: v for k, v in DATA.items() if k != "context"}
        engine = adcheck.Engine(data, PDATA)
        self.assertEqual(
            [m["rule"]["id"] for m in engine.find_matches("教练说我是他带过学得最快的学员。")], ["abs-040"]
        )

    def test_context_cli_explain_json_and_text(self) -> None:
        text = "我最近在学游泳，教练说我是他带过学得最快的学员。"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = adcheck.main([text, "--explain", "--format", "json", "--no-platform"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["summary"]["total"], 0)
        ex = payload["explain"]
        self.assertEqual(ex["schema_version"], "1.1")
        self.assertEqual(ex["summary"]["dropped_context"], 1)
        self.assertEqual(ex["dropped"][0]["reason"], "context")
        self.assertEqual(ex["dropped"][0]["signal_label"], "个人叙述 / 他人转述")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = adcheck.main([text, "--explain", "--no-color", "--no-platform"])
        out = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("未发现命中词条", out)
        self.assertIn("句子语境 1", out)
        self.assertIn("句子语境·个人叙述 / 他人转述", out)

    def test_context_config_schema(self) -> None:
        ctx = DATA["context"]
        self.assertEqual(ctx["categories"], ["absolute"])
        self.assertEqual([s["id"] for s in ctx["signals"]], ["narrative", "experience", "citation"])
        patterns = [ctx["guard"]]
        for sig in ctx["signals"]:
            self.assertTrue(sig["label"])
            for key in ("sentence_all", "sentence_any"):
                patterns.extend(sig.get(key) or [])
            if sig.get("near_before"):
                patterns.append(sig["near_before"])
        for pattern in patterns:
            adcheck.re.compile(pattern)
            self.assertNotIn("(?<", pattern)

    def test_build_validates_context_config(self) -> None:
        spec = importlib.util.spec_from_file_location("build_mod", ROOT / "tools" / "build.py")
        build_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build_mod)
        self.assertEqual(build_mod.validate_context(DATA), [])
        bad = json.loads(json.dumps(DATA))
        bad["context"]["signals"][0]["near_before"] = "(?<=得)最"
        self.assertTrue(any("lookbehind" in e for e in build_mod.validate_context(bad)))
        bad2 = json.loads(json.dumps(DATA))
        bad2["context"]["categories"] = ["nope"]
        self.assertTrue(any("未知类目" in e for e in build_mod.validate_context(bad2)))
        bad3 = json.loads(json.dumps(DATA))
        bad3["context"]["signals"][0].pop("near_before")
        bad3["context"]["signals"][0].pop("sentence_all")
        self.assertTrue(any("至少要有一个条件" in e for e in build_mod.validate_context(bad3)))


if __name__ == "__main__":
    unittest.main()