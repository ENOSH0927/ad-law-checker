# 误报评测集结果报告（2026-12-31）

- 运行方式：`python tools/eval_fp.py`（纯标准库，不联网）
- 适用基线：v0.4.0（词库版本未变；本次仅给 5 条规则补充 `exclude` 语境豁免）
- 机器可读结果：[docs/eval-results-2026-12-31.json](eval-results-2026-12-31.json)
- 门禁结论：**通过 ✓**（`fp_count` 1 ≤ 基线 1，`recall` 100% ≥ 基线 100%）

## 1. 结论摘要

| 指标 | 修复前（HEAD 词库） | 修复后（当前） | 变化 |
| --- | ---: | ---: | --- |
| 正样本数（含边界正样本） | 63 | 63 | — |
| 负样本数（含边界负样本） | 78 | 78 | — |
| 误报样本数 `fp_count` | 6 | **1** | −5 |
| 误报率 `fp_rate` | 7.69% | **1.28%** | −6.41pp |
| 漏报样本数 `fn_count` | 0 | 0 | — |
| 召回率 `recall` | 100% | 100% | — |

- 修复前误报全部集中在 `negatives.jsonl`（6/62）；修复后仅剩 `neg-007`（`abs-040` 最快）1 条，`negatives.jsonl` 误报率 1/62 = 1.61%，整体负样本误报率 1/78 = 1.28%。
- 5 条误报规则通过补充 `exclude` 修复，未新增漏报（`fn_count` 保持 0）。

## 2. 语料构成

| 文件 | 样本数 | 覆盖 |
| --- | ---: | --- |
| `eval/positives.jsonl` | 55 | 全部 11 个广告法类目；12 条正则规则（`abs-186`、`abs-187`、`cos-082`、`fin-078`、`fin-079`、`edu-096`、`sale-042`、`sale-043`、`claim-051`、`claim-052`、`re-032`、`re-033`）；10 个平台 + 全平台通用（`all-001`） |
| `eval/negatives.jsonl` | 62 | 日常分享 / 非广告语境、影评与作品名、工艺与医学科普、机构名称、材质成分标注、否定与自我比较等 |
| `eval/edge_cases.jsonl` | 24 | `exclude` 豁免 8 条；平台差异 8 条；繁体 / 全角 4 条；`--no-normalize` 对照 2 条；普通文案 2 条 |

按评测口径，`edge_cases.jsonl` 中 `expect.rule_ids` 的 8 条计入正样本、`expect.no_hit` 的 16 条计入负样本，故合计正样本 63、负样本 78。

## 3. 修复前结果（HEAD 词库）

```
误报：6 条（fp_rate 7.69%） · 漏报：0 条（recall 100.00%）
误报按规则：abs-040×1、abs-078×1、abs-186×1、med-001×1、med-053×1、med-065×1
```

| 样本 | 命中规则 | 命中文本 | 文案 | 判定 |
| --- | --- | --- | --- | --- |
| neg-002 | `abs-078` 封神 | 封神 | 最近看了《封神》第二部，场面很震撼，推荐大家去看。 | 影评，作品名 |
| neg-003 | `med-001` 治愈 | 治愈 | 分享一组治愈系插画，配色温柔，适合做手机壁纸。 | 画风描述 |
| neg-004 | `med-053` 灭菌（×2） | 灭菌 / 灭菌 | 这款医用灭菌级口罩，采用环氧乙烷灭菌，独立包装。 | 工艺与等级描述 |
| neg-005 | `med-065` 无痛 | 无痛 | 无痛分娩科普：硬膜外麻醉是怎么回事？ | 医学科普术语 |
| neg-006 | `abs-186` 100% | 100% | 这件衣服100%纯棉，穿着很舒服，洗了几次也没变形。 | 材质成分标注 |
| neg-007 | `abs-040` 最快 | 最快 | 我最近在学游泳，教练说我是他带过学得最快的学员。 | 个人经历叙述（残余） |

## 4. 误报归因与修复（5 条，均为既有 `exclude` 字段）

用 `--explain` 归因后，对 5 条规则补充了范围明确的语境豁免（未新增字段、未改词条与等级）：

| 规则 | 词条 | 新增 `exclude` | 修复样本 | 修复后 `--explain` 证据 |
| --- | --- | --- | --- | --- |
| `abs-078` | 封神 | `《封神》\|封神(?:榜\|演义)` | neg-002 | `abs-078` dropped / `exclude`，上下文「最近看了《封神》第二部，场面」 |
| `med-001` | 治愈 | `治愈系` | neg-003 | `med-001` dropped / `exclude`，上下文「分享一组治愈系插画，配色温柔」 |
| `med-053` | 灭菌 | `灭菌(?:级\|工艺\|过程\|处理\|方法\|技术\|设备\|柜\|锅\|口罩\|敷料\|纱布)\|(?:环氧乙烷\|高温\|湿热\|辐照\|压力蒸汽\|紫外线\|蒸汽)灭菌` | neg-004 | `med-053` 两处均 dropped / `exclude`（「灭菌级」「环氧乙烷灭菌」） |
| `med-065` | 无痛 | `无痛(?:分娩\|胃镜\|肠镜\|拔牙\|注射\|采血\|穿刺\|检查\|麻醉)` | neg-005 | `med-065` dropped / `exclude`，上下文「无痛分娩科普：硬膜外麻醉是怎」 |
| `abs-186` | 100% / 百分百（正则） | `(?:100\|１００\|百分之百\|百分百)\s*[%％]\s*(?:纯棉\|全棉\|棉\|纯羊毛\|羊毛\|真丝\|桑蚕丝\|亚麻\|实木\|原木\|全麦\|纯粮\|生牛乳\|果汁\|原生木浆\|纯铜\|纯银\|纯金)` | neg-006 | `abs-186` dropped / `exclude`，上下文「这件衣服100%纯棉，穿着很」 |

影响评估：

- 5 条豁免均只匹配特定搭配（作品名、画风、灭菌工艺 / 等级、医疗操作名、材质成分），不覆盖广告语境中的「封神之作」「治愈湿疹」「灭菌率 99%」「无痛无创」「100% 有效」等表述；对应正样本（`pos-003`、`pos-013` 等）修复后仍全部命中，`fn_count` 保持 0。
- 数据改动后已运行 `python tools/build.py` 同步 `index.html` 与 `extension/data.js`（`--check` 通过）。
- 网页版与扩展的样本回归（`tests/browser-smoke.mjs` 的「１００％安全」）不受影响。

## 5. 修复后结果（当前，已写入 `eval/baseline.json`）

```
误报评测集结果（eval/）
样本：正样本 63 · 负样本 78
误报：1 条（fp_rate 1.28%） · 漏报：0 条（recall 100.00%）
误报按规则：abs-040×1
  [FP] neg-007 ['abs-040'] 「我最近在学游泳，教练说我是他带过学得最快的学员。」
基线：fp_count 1 · recall 1.0（2026-12-31，v0.4.0）
门禁：通过 ✓
```

按数据集拆分：

| 数据集 | 正样本 | 负样本 | FP | FN |
| --- | ---: | ---: | ---: | ---: |
| `positives.jsonl` | 55 | 0 | 0 | 0 |
| `negatives.jsonl` | 0 | 62 | 1 | 0 |
| `edge_cases.jsonl` | 8 | 16 | 0 | 0 |
| 合计 | 63 | 78 | 1 | 0 |

## 6. 残余误报（1 条，已知并接受）

- `neg-007`「我最近在学游泳，教练说我是他带过学得最快的学员。」命中 `abs-040` 最快。
- 原因：`最快` 在非广告的个人叙述中也会出现，仅凭词形与字符窗口无法与广告承诺区分；若为此加 `exclude`（如排除「学得最快」）会过度贴合样本、削弱对「全网最快」「速度最快」的拦截，故保留为已知残余误报，待后续引入句子级语境判断时再处理。
- 该样本保留在 `negatives.jsonl` 中并计入基线（`fp_count=1`），任何新增误报都会使 `fp_count > 1` 而触发门禁失败。

## 7. `--explain` 实测样例

```text
$ python cli/adcheck.py "最高人民法院发布指导意见，全网最低价" --explain --no-platform --no-color
...（检测输出略）
── 解释（--explain · 诊断视图，不构成法律结论） ──────────
候选 4 · 保留 1 · 语境豁免 1 · 重叠消解 2 · 过滤跳过：等级 0 / 类目 0 / 平台 0
保留：
  [national] abs-154 全网最低价  @13-18「全网最低价」
被排除 / 消解：
  [national] abs-173 最高  @0-2「最高」  语境豁免 /最高(?:人民法院|…)/  上下文：「最高人民法院发布指导意见，全」
  [national] abs-155 全网最低  @13-17「全网最低」  被 abs-154 重叠消解
  [national] abs-009 最低价  @15-18「最低价」  被 abs-154 重叠消解
```

- `--format json --explain` 时在顶层输出 `explain` 对象（`schema_version: "1.0"`，字段见 [docs/explain-schema.md](explain-schema.md)）。
- `--format md --explain` 返回退出码 2；不传 `--explain` 时输出与之前逐字节一致（由 `ExplainTest.test_default_output_unchanged` 守护）。

## 8. 复现方式

```bash
python tools/eval_fp.py                      # 文本报告 + 门禁（通过 0 / 未通过 1）
python tools/eval_fp.py --format json        # JSON 结果
python tools/eval_fp.py --update-baseline    # 更新 eval/baseline.json（需在 PR 说明原因）
python -m unittest discover -s tests -v      # 含 tests/test_eval_gate.py 门禁与数据集完整性校验
```

## 9. 本次新增 / 修改的产物

| 路径 | 说明 |
| --- | --- |
| `cli/adcheck.py` | `Engine.explain()`、`_scan(trace=...)`、`--explain` 参数、文本 / JSON 渲染、`--format md` 组合校验 |
| `tests/test_adcheck.py` | `ExplainTest` 12 条 |
| `docs/explain-schema.md` | `--explain` 输出结构说明 |
| `eval/positives.jsonl`、`eval/negatives.jsonl`、`eval/edge_cases.jsonl` | 评测语料（55 / 62 / 24 条） |
| `eval/README.md` | 标注规范、字段、指标、维护流程 |
| `eval/baseline.json` | 基线（`fp_count` 1、`recall` 1.0） |
| `tools/eval_fp.py` | 评测运行器（纯标准库） |
| `tests/test_eval_gate.py` | 数据集完整性 + 门禁 + 退化注入测试 10 条 |
| `data/words.json` | 5 条规则新增 `exclude`（同步到 `index.html`、`extension/data.js`） |
| `docs/eval-report-2026-12-31.md`、`docs/eval-results-2026-12-31.json` | 本报告与机器可读结果 |
