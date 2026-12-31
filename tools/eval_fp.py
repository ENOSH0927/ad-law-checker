#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""误报评测集运行器：python tools/eval_fp.py [--format text|json] [--update-baseline]

读取 eval/positives.jsonl、eval/negatives.jsonl、eval/edge_cases.jsonl（仅 status=confirmed 的样本），
复用 cli/adcheck.py 的 Engine 计算：

- fp_count / fp_rate：负样本（expect.no_hit）中命中任意规则的样本数与比例；
- fn_count / recall：正样本（expect.rule_ids）中未命中任何期望规则的样本数与召回率；
- fp_by_rule：按 rule_id 聚合的误报样本数；
- 与 eval/baseline.json 对比：fp_count 不高于基线且 recall 不低于基线视为通过（退出码 0），否则 1。

纯 Python 标准库，不联网。样本字段说明见 eval/README.md。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "eval"
DATA_PATH = ROOT / "data" / "words.json"
PLATFORMS_PATH = ROOT / "data" / "platforms.json"
BASELINE_PATH = EVAL_DIR / "baseline.json"
DATASETS = ("positives.jsonl", "negatives.jsonl", "edge_cases.jsonl")


def _load_adcheck():
    spec = importlib.util.spec_from_file_location("adcheck_eval", ROOT / "cli" / "adcheck.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


adcheck = _load_adcheck()


def load_samples(eval_dir: Path | None = None) -> list[dict]:
    base = Path(eval_dir) if eval_dir else EVAL_DIR
    samples: list[dict] = []
    for name in DATASETS:
        path = base / name
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{name}:{lineno} JSON 解析失败：{exc}") from exc
                item["_set"] = name
                samples.append(item)
    return samples


def make_engine(data: dict | None = None, pdata: dict | None = None, normalize: bool = True):
    if data is None:
        data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if pdata is None:
        pdata = json.loads(PLATFORMS_PATH.read_text(encoding="utf-8"))
    return adcheck.Engine(data, pdata, normalize=normalize)


def _hits(engine, text: str, platforms: list[str] | None) -> list[dict]:
    plats = platforms or ["all"]
    nat = engine.find_matches(text)
    plat = engine.find_platform_matches(text) if plats == ["all"] else engine.find_platform_matches(text, platforms=plats)
    return [("national", m) for m in nat] + [("platform", m) for m in plat]


def evaluate(data: dict | None = None, pdata: dict | None = None, samples: list[dict] | None = None) -> dict:
    """对样本集求值，返回指标、FP/FN 明细与按数据集的拆分（不读写基线）。"""
    if samples is None:
        samples = load_samples()
    engines: dict[bool, object] = {}

    def engine_for(normalize: bool):
        if normalize not in engines:
            engines[normalize] = make_engine(data, pdata, normalize)
        return engines[normalize]

    confirmed = [s for s in samples if s.get("status", "confirmed") == "confirmed"]
    positives = [s for s in confirmed if (s.get("expect") or {}).get("rule_ids")]
    negatives = [s for s in confirmed if (s.get("expect") or {}).get("no_hit")]

    fp_samples: list[dict] = []
    fn_samples: list[dict] = []
    fp_rule_counter: Counter = Counter()
    by_set: dict[str, dict] = {}

    def bucket(name: str) -> dict:
        return by_set.setdefault(name, {"positives": 0, "negatives": 0, "fp_count": 0, "fn_count": 0})

    for s in negatives:
        normalize = s.get("normalize", True) is not False
        hits = _hits(engine_for(normalize), s["text"], s.get("platforms"))
        bucket(s.get("_set", "")).setdefault("negatives", 0)
        bucket(s.get("_set", ""))["negatives"] += 1
        if hits:
            rules = sorted({m["rule"]["id"] for _, m in hits})
            fp_samples.append(
                {
                    "id": s["id"],
                    "set": s.get("_set", ""),
                    "text": s["text"],
                    "rules": rules,
                    "hits": [m["text"] for _, m in hits],
                }
            )
            bucket(s.get("_set", ""))["fp_count"] += 1
            for rid in rules:
                fp_rule_counter[rid] += 1

    for s in positives:
        normalize = s.get("normalize", True) is not False
        hits = _hits(engine_for(normalize), s["text"], s.get("platforms"))
        bucket(s.get("_set", ""))["positives"] += 1
        got = {m["rule"]["id"] for _, m in hits}
        expected = list((s.get("expect") or {}).get("rule_ids") or [])
        if not (set(expected) & got):
            fn_samples.append(
                {"id": s["id"], "set": s.get("_set", ""), "text": s["text"], "expected": expected, "got": sorted(got)}
            )
            bucket(s.get("_set", ""))["fn_count"] += 1

    fp_count, neg_count = len(fp_samples), len(negatives)
    fn_count, pos_count = len(fn_samples), len(positives)
    return {
        "summary": {
            "positives": pos_count,
            "negatives": neg_count,
            "fp_count": fp_count,
            "fp_rate": round(fp_count / neg_count, 4) if neg_count else 0.0,
            "fn_count": fn_count,
            "recall": round(1 - fn_count / pos_count, 4) if pos_count else 0.0,
            "fp_by_rule": dict(sorted(fp_rule_counter.items(), key=lambda kv: (-kv[1], kv[0]))),
        },
        "by_set": dict(sorted(by_set.items())),
        "fp_samples": fp_samples,
        "fn_samples": fn_samples,
    }


def load_baseline(path: Path | None = None) -> dict | None:
    p = Path(path) if path else BASELINE_PATH
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def check_gate(result: dict, baseline: dict | None) -> dict:
    """门禁：fp_count 不高于基线，且 recall 不低于基线。无基线时视为通过并给出提示。"""
    summary = result["summary"]
    if not baseline:
        return {"passed": True, "violations": [], "note": "未找到基线文件，仅输出当前指标"}
    violations: list[str] = []
    base_fp = int(baseline.get("fp_count", 0))
    base_recall = float(baseline.get("recall", 0.0))
    if summary["fp_count"] > base_fp:
        violations.append(f"fp_count {summary['fp_count']} > 基线 {base_fp}")
    if summary["recall"] + 1e-9 < base_recall:
        violations.append(f"recall {summary['recall']} < 基线 {base_recall}")
    current_fp_ids = {s["id"] for s in result["fp_samples"]}
    base_fp_ids = set(baseline.get("fp_sample_ids", []))
    current_fn_ids = {s["id"] for s in result["fn_samples"]}
    base_fn_ids = set(baseline.get("fn_sample_ids", []))
    return {
        "passed": not violations,
        "violations": violations,
        "new_fp_ids": sorted(current_fp_ids - base_fp_ids),
        "resolved_fp_ids": sorted(base_fp_ids - current_fp_ids),
        "new_fn_ids": sorted(current_fn_ids - base_fn_ids),
        "resolved_fn_ids": sorted(base_fn_ids - current_fn_ids),
    }


def build_baseline(result: dict, data: dict | None = None) -> dict:
    if data is None:
        data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    summary = result["summary"]
    return {
        "generated_at": date.today().isoformat(),
        "rules_version": (data.get("meta") or {}).get("version", ""),
        "datasets": {
            "positives.jsonl": sum(1 for s in load_samples() if s.get("_set") == "positives.jsonl"),
            "negatives.jsonl": sum(1 for s in load_samples() if s.get("_set") == "negatives.jsonl"),
            "edge_cases.jsonl": sum(1 for s in load_samples() if s.get("_set") == "edge_cases.jsonl"),
        },
        "positives": summary["positives"],
        "negatives": summary["negatives"],
        "fp_count": summary["fp_count"],
        "fp_rate": summary["fp_rate"],
        "fn_count": summary["fn_count"],
        "recall": summary["recall"],
        "fp_by_rule": summary["fp_by_rule"],
        "fp_sample_ids": sorted(s["id"] for s in result["fp_samples"]),
        "fn_sample_ids": sorted(s["id"] for s in result["fn_samples"]),
        "note": "门禁：fp_count 不高于基线且 recall 不低于基线；更新基线需在 PR 说明原因（见 eval/README.md）。",
    }


def format_text_report(result: dict, gate: dict, baseline: dict | None) -> str:
    s = result["summary"]
    lines = [
        "误报评测集结果（eval/）",
        f"样本：正样本 {s['positives']} · 负样本 {s['negatives']}",
        f"误报：{s['fp_count']} 条（fp_rate {s['fp_rate'] * 100:.2f}%） · 漏报：{s['fn_count']} 条（recall {s['recall'] * 100:.2f}%）",
    ]
    if s["fp_by_rule"]:
        lines.append("误报按规则：" + "、".join(f"{rid}×{n}" for rid, n in s["fp_by_rule"].items()))
    for item in result["fp_samples"]:
        lines.append(f"  [FP] {item['id']} {item['rules']} 「{item['text']}」")
    for item in result["fn_samples"]:
        lines.append(f"  [FN] {item['id']} 期望 {item['expected']} 实际 {item['got']} 「{item['text']}」")
    if baseline:
        lines.append(
            f"基线：fp_count {baseline.get('fp_count')} · recall {baseline.get('recall')}（{baseline.get('generated_at', '?')}，v{baseline.get('rules_version', '?')}）"
        )
        if gate.get("new_fp_ids"):
            lines.append("新增误报样本：" + ", ".join(gate["new_fp_ids"]))
        if gate.get("resolved_fp_ids"):
            lines.append("已消除误报样本：" + ", ".join(gate["resolved_fp_ids"]))
        if gate.get("new_fn_ids"):
            lines.append("新增漏报样本：" + ", ".join(gate["new_fn_ids"]))
        lines.append("门禁：" + ("通过 ✓" if gate["passed"] else "未通过 ✗ — " + "；".join(gate["violations"])))
    else:
        lines.append("门禁：未找到 eval/baseline.json，仅输出当前指标")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="误报评测集运行器（纯本地，不联网）")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="输出格式（默认 text）")
    parser.add_argument("--update-baseline", action="store_true", help="用当前结果更新 eval/baseline.json（需在 PR 说明原因）")
    args = parser.parse_args(argv)

    result = evaluate()
    baseline = load_baseline()
    if args.update_baseline:
        data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        payload = build_baseline(result, data)
        BASELINE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"✓ 已更新基线：{BASELINE_PATH}（fp_count {payload['fp_count']}，recall {payload['recall']}）")
        return 0
    gate = check_gate(result, baseline)
    if args.format == "json":
        payload = {"summary": result["summary"], "by_set": result["by_set"], "gate": gate,
                   "fp_samples": result["fp_samples"], "fn_samples": result["fn_samples"]}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_text_report(result, gate, baseline))
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
