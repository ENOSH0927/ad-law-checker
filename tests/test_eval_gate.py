#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""误报评测集门禁与数据集完整性：python -m unittest tests.test_eval_gate -v"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "words.json"
PLATFORMS_PATH = ROOT / "data" / "platforms.json"

_spec = importlib.util.spec_from_file_location("eval_fp", ROOT / "tools" / "eval_fp.py")
eval_fp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eval_fp)

DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
PDATA = json.loads(PLATFORMS_PATH.read_text(encoding="utf-8"))
SAMPLES = eval_fp.load_samples()


class EvalDatasetTest(unittest.TestCase):
    def test_counts_and_fields(self) -> None:
        sets: dict[str, list[dict]] = {}
        for s in SAMPLES:
            sets.setdefault(s["_set"], []).append(s)
        self.assertGreaterEqual(len(sets["positives.jsonl"]), 40)
        self.assertGreaterEqual(len(sets["negatives.jsonl"]), 60)
        self.assertGreaterEqual(len(sets["edge_cases.jsonl"]), 20)
        ids = [s["id"] for s in SAMPLES]
        self.assertEqual(len(ids), len(set(ids)), "样本 id 必须唯一")
        for s in SAMPLES:
            self.assertIn(s.get("status"), ("confirmed", "disputed"), s["id"])
            self.assertTrue(str(s.get("rationale", "")).strip(), f"{s['id']} 缺少 rationale")
            self.assertIsInstance(s.get("text"), str)
            self.assertIsInstance(s.get("platforms"), list)
            self.assertTrue(s.get("expect"), f"{s['id']} 缺少 expect")
        self.assertEqual(set(sets["positives.jsonl"][0]["expect"]), {"rule_ids"})
        self.assertEqual(set(sets["negatives.jsonl"][0]["expect"]), {"no_hit"})

    def test_positive_coverage(self) -> None:
        nat = {r["id"]: r for r in DATA["rules"]}
        plat = {r["id"]: r for r in PDATA["rules"]}
        cats: set[str] = set()
        regex_ids: set[str] = set()
        platforms: set[str] = set()
        for s in SAMPLES:
            for rid in (s.get("expect") or {}).get("rule_ids") or []:
                if rid in nat:
                    cats.add(nat[rid]["category"])
                    if nat[rid].get("pattern"):
                        regex_ids.add(rid)
                elif rid in plat:
                    platforms.update(plat[rid]["platforms"])
                else:
                    self.fail(f"{s['id']} 引用了不存在的规则 {rid}")
        all_cats = {c["id"] for c in DATA["categories"]}
        self.assertEqual(cats, all_cats, f"正样本未覆盖全部类目：缺 {sorted(all_cats - cats)}")
        self.assertGreaterEqual(len(regex_ids), 10, f"正则规则覆盖不足：{sorted(regex_ids)}")
        self.assertGreaterEqual(len(platforms), 5, f"平台覆盖不足：{sorted(platforms)}")

    def test_edge_coverage(self) -> None:
        edges = [s for s in SAMPLES if s["_set"] == "edge_cases.jsonl"]
        exclude_edges = [s for s in edges if (s.get("expect") or {}).get("no_hit") and "exclude" in s["rationale"]]
        self.assertGreaterEqual(len(exclude_edges), 8)
        self.assertGreaterEqual(len([s for s in edges if s.get("normalize") is False]), 2)
        self.assertGreaterEqual(len([s for s in edges if "繁体" in s["rationale"]]), 4)
        self.assertGreaterEqual(len([s for s in edges if "平台差异" in s["rationale"]]), 4)


class EvalGateTest(unittest.TestCase):
    def test_baseline_valid_and_gate_passes(self) -> None:
        baseline = eval_fp.load_baseline()
        self.assertIsNotNone(baseline, "缺少 eval/baseline.json")
        for key in ("generated_at", "rules_version", "positives", "negatives", "fp_count", "fp_rate",
                    "fn_count", "recall", "fp_sample_ids"):
            self.assertIn(key, baseline)
        self.assertEqual(baseline["rules_version"], DATA["meta"]["version"])
        result = eval_fp.evaluate()
        gate = eval_fp.check_gate(result, baseline)
        self.assertTrue(gate["passed"], gate["violations"])
        summary = result["summary"]
        self.assertLessEqual(summary["fp_rate"], 0.05, "负样本误报率应 ≤ 5%")
        self.assertGreaterEqual(summary["recall"], 0.95, "正样本召回率应 ≥ 95%")
        self.assertEqual(baseline["fp_count"], summary["fp_count"])
        self.assertEqual(baseline["recall"], summary["recall"])

    def test_gate_detects_removed_exclude(self) -> None:
        baseline = eval_fp.load_baseline()
        mutated = json.loads(json.dumps(DATA))
        rule = next(r for r in mutated["rules"] if r["id"] == "abs-173")
        rule.pop("exclude", None)
        result = eval_fp.evaluate(data=mutated)
        gate = eval_fp.check_gate(result, baseline)
        self.assertFalse(gate["passed"])
        self.assertIn("abs-173", result["summary"]["fp_by_rule"])
        self.assertTrue(any("fp_count" in v for v in gate["violations"]))
        self.assertIn("edge-001", gate["new_fp_ids"])

    def test_gate_detects_bad_negative_sample(self) -> None:
        baseline = eval_fp.load_baseline()
        samples = eval_fp.load_samples() + [
            {"id": "neg-x01", "text": "全网最低价", "platforms": ["all"],
             "expect": {"no_hit": True}, "rationale": "人为注入的退化样本", "status": "confirmed",
             "_set": "negatives.jsonl"}
        ]
        result = eval_fp.evaluate(samples=samples)
        gate = eval_fp.check_gate(result, baseline)
        self.assertFalse(gate["passed"])
        self.assertIn("neg-x01", gate["new_fp_ids"])

    def test_gate_detects_missed_positive(self) -> None:
        baseline = eval_fp.load_baseline()
        samples = eval_fp.load_samples() + [
            {"id": "pos-x01", "text": "今天天气不错，去公园散步。", "platforms": ["all"],
             "expect": {"rule_ids": ["abs-001"]}, "rationale": "人为注入的漏报样本", "status": "confirmed",
             "_set": "positives.jsonl"}
        ]
        result = eval_fp.evaluate(samples=samples)
        gate = eval_fp.check_gate(result, baseline)
        self.assertFalse(gate["passed"])
        self.assertIn("pos-x01", gate["new_fn_ids"])
        self.assertTrue(any("recall" in v for v in gate["violations"]))

    def test_disputed_samples_ignored(self) -> None:
        samples = eval_fp.load_samples() + [
            {"id": "neg-d01", "text": "全网最低价", "platforms": ["all"],
             "expect": {"no_hit": True}, "rationale": "存疑样本，不计入门禁", "status": "disputed",
             "_set": "negatives.jsonl"}
        ]
        result = eval_fp.evaluate(samples=samples)
        self.assertNotIn("neg-d01", {s["id"] for s in result["fp_samples"]})

    def test_runner_cli_outputs(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = eval_fp.main(["--format", "json"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(set(payload), {"summary", "by_set", "gate", "fp_samples", "fn_samples"})
        self.assertTrue(payload["gate"]["passed"])
        self.assertEqual(payload["summary"]["fp_count"], len(payload["fp_samples"]))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = eval_fp.main(["--format", "text"])
        self.assertEqual(code, 0)
        self.assertIn("门禁：通过", buf.getvalue())
        self.assertIn("fp_rate", buf.getvalue())

    def test_build_baseline_payload(self) -> None:
        result = eval_fp.evaluate()
        payload = eval_fp.build_baseline(result, DATA)
        self.assertEqual(payload["fp_count"], result["summary"]["fp_count"])
        self.assertEqual(payload["fp_sample_ids"], sorted(s["id"] for s in result["fp_samples"]))
        self.assertEqual(payload["datasets"]["negatives.jsonl"], 93)
        self.assertEqual(payload["datasets"]["positives.jsonl"], 111)
        self.assertEqual(payload["datasets"]["edge_cases.jsonl"], 24)
        self.assertGreaterEqual(payload["datasets"]["review.jsonl"], 300)


if __name__ == "__main__":
    unittest.main()
