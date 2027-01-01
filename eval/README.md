# 误报评测集（eval/）

把「误报」变成可量化、可回归的工程指标：每次词库或引擎改动后，运行评测即可回答「比基线变好还是变坏」，CI 中的门禁会阻断退化。

## 目录

```
eval/
  README.md            # 本文件：标注规范、样本字段、指标定义、维护流程
  positives.jsonl      # 正样本：应当命中指定规则（漏报 = FN）
  negatives.jsonl      # 负样本：不应命中任何规则（命中 = 误报 FP）
  edge_cases.jsonl     # 边界样本：exclude 豁免、平台差异、繁简/全角、--no-normalize 对照
  baseline.json        # 基线指标（由 tools/eval_fp.py --update-baseline 生成）
tools/eval_fp.py       # 评测运行器（纯标准库、不联网）
tests/test_eval_gate.py# CI 门禁与数据集完整性校验（随 unittest discover 运行）
```

## 样本字段（JSONL，每行一个 JSON 对象）

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 全局唯一：`pos-###`（正样本）/ `neg-###`（负样本）/ `edge-###`（边界） |
| `text` | 是 | 待检测文案；不含真实个人信息（手机号等用占位符），只用自造句或公开短句 |
| `platforms` | 是 | `["all"]` 表示全部平台；或平台 ID 数组（如 `["xiaohongshu"]`、`["taobao"]`） |
| `expect` | 是 | 正样本：`{"rule_ids": ["abs-154"]}`，命中其中任一即召回；负样本：`{"no_hit": true}`，命中任意规则即误报 |
| `rationale` | 是 | ≤ 50 字说明「为何应命中 / 不应命中」，便于复核 |
| `status` | 是 | `confirmed`（计入门禁）或 `disputed`（口径存疑，留档但不计入门禁） |
| `normalize` | 否 | 仅 `false` 时用 `--no-normalize` 等价模式（关闭繁简/全角归一化）；默认 `true` |

## 判定口径

- **负样本只收「明确不应命中」的场景**：日常分享、影评/作品名、工艺与医学科普、机构名称、材质成分标注、否定与自我比较（依赖 `exclude`）、法规 / 禁用词清单引用、个人叙述与第一人称体验比较（依赖句子级语境识别 `context`）等。
- **不把「可能有争议的广告话术」放进负样本**（例如「最好的服务」「国家级品质」）：它们属于正样本或 `disputed`。
- **正样本**：一句广告文案里至少命中期望规则之一即算召回；`expect.rule_ids` 只列该样本要验证的核心规则，不要求穷举全部命中。
- **边界样本**：验证语境豁免（`exclude`）、平台差异、繁简/全角归一化与 `--no-normalize` 对照；其中 `expect.no_hit` 的边界样本同样计入负样本，`expect.rule_ids` 的计入正样本。

## 指标（均为 `status=confirmed` 样本）

| 指标 | 定义 |
| --- | --- |
| `fp_count` | 负样本中命中至少 1 条规则的样本数 |
| `fp_rate` | `fp_count / 负样本数` |
| `fn_count` | 正样本中未命中任何期望规则的样本数 |
| `recall` | `1 - fn_count / 正样本数` |
| `fp_by_rule` | 按 `rule_id` 聚合的误报样本数（定位最常误伤的规则） |

**门禁规则（不劣于基线）**：`fp_count ≤ baseline.fp_count` 且 `recall ≥ baseline.recall`。不设固定绝对值，避免阻塞正常的规则迭代。

## 运行

```bash
python tools/eval_fp.py                 # 文本报告；门禁通过返回 0，否则 1
python tools/eval_fp.py --format json   # JSON（summary / by_set / gate / fp_samples / fn_samples）
python tools/eval_fp.py --update-baseline  # 用当前结果更新 eval/baseline.json（需在 PR 说明原因）
python -m unittest tests.test_eval_gate -v  # 门禁与数据集完整性校验（CI 自动运行）
```

v0.7 原有语料规模：正样本 111 条（覆盖全部 11 个广告法类目、≥ 10 条正则规则、10 个平台 + 全平台通用）、负样本 93 条、边界样本 24 条。

## 新增或修改样本的流程

1. 在对应 JSONL 末尾追加一行（**只增不改**；确需删除或改判，在 PR 说明理由）。
2. 每条必须有 `rationale`；新规则或新 `exclude` 的修复，必须同时补一条对应负样本，并确认不引入正样本漏报。
3. 本地运行 `python tools/eval_fp.py`，确认门禁通过；如为合理的基线变化（如修复误报后），运行 `--update-baseline` 并在 PR 说明「为何基线变化」。
4. 每个词库版本发布前，至少新增 5 条样本（负样本或边界样本优先）。

## 基线更新约定

- `eval/baseline.json` 由 `tools/eval_fp.py --update-baseline` 生成，记录日期、词库版本、样本数、指标与 FP/FN 样本 id。
- 更新基线必须在 PR 描述中写明原因（例如：修复了 `abs-078` 的误报，`fp_count` 6 → 1）；不接受无说明的基线抬高。
- 门禁失败时输出会列出新增 FP / FN 样本 id 与对应 `rule_id`，可直接用 `--explain` 归因。

## 隐私与版权

- 不收集任何线上用户数据，不联网；样本全部为仓库内自造句或公开短句，不含真实个人信息。
- 不使用受版权保护的完整文案；如引用公开短句，仅保留必要片段。

## 规避写法

规避写法专项样本以 evasion- 为 ID 前缀，分布在 positives.jsonl（51 条）和 negatives.jsonl（25 条）。两端共用同一批样本，覆盖别名、长零宽间隔、大小写、型号和分句边界。

## v0.8.0 回归与引擎一致性

review.jsonl 包含 336 条构造样本，覆盖每个收录别名及其混排、型号、否定、教学引用、医疗声明、归档与转折。四个文件合计 564 条（正 279，负 285）。这是回归集，不能估算真实流量的准确率。

运行 python -m unittest discover -s tests 时需要 Node。test_parity.py 会调用 tests/parity.mjs，将 JS 坐标换算成 Unicode 码点，在广告法与平台范围内分别比较命中顺序、ID、等级、原文、归一化内容、位置、可信度、复核标记和改写全文。preserve 要求别名原样保留，keep_last 要求只保留转折后的命中。额外覆盖九个行业，不计入评测集。
