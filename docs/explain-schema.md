# `--explain` 输出结构（schema 1.0）

`--explain` 是命令行版的诊断视图：说明一次检测中「哪些规则命中、哪些候选被语境豁免、哪些被重叠消解、有多少规则被过滤跳过」。**它是调试信息，不是法律结论**，不改变匹配结果、风险等级与 `--fail-on` 语义。

- 实现范围：`cli/adcheck.py`（Python 引擎 + CLI）；JS 引擎（`src/engine.js`）与网页版 / 扩展不在本期范围。
- 默认关闭：不传 `--explain` 时输出与之前完全一致。
- 与 `--format` 的组合：
  - `--format text --explain`：在文本输出末尾追加「解释（--explain · 诊断视图，不构成法律结论）」段；
  - `--format json --explain`：在 JSON 顶层新增 `explain` 对象，原有字段不变；
  - `--format md --explain`：不支持，stderr 提示，退出码 `2`。
- 退出码不变：`0` 正常、`1` 仅由 `--fail-on` 触发、`2` 参数错误、`3` 词库读取失败。

## JSON 结构

```json
{
  "explain": {
    "schema_version": "1.0",
    "summary": {
      "candidates": 4,
      "kept": 1,
      "dropped_exclude": 1,
      "dropped_overlap": 2,
      "skipped": { "level": 0, "category": 0, "platform": 0 },
      "truncated": false
    },
    "kept": [
      { "rule_id": "abs-154", "term": "全网最低价", "start": 13, "end": 18, "text": "全网最低价", "scope": "national" }
    ],
    "dropped": [
      { "rule_id": "abs-173", "term": "最高", "start": 0, "end": 2, "text": "最高", "reason": "exclude",
        "exclude_pattern": "最高(?:人民法院|…)", "context": "最高人民法院发布指导意见，全",
        "context_start": 0, "context_end": 14, "scope": "national" },
      { "rule_id": "abs-009", "term": "最低价", "start": 15, "end": 18, "text": "最低价", "reason": "overlap",
        "winner": "abs-154", "scope": "national" }
    ]
  }
}
```

## 字段说明

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `schema_version` | string | 本结构版本，当前 `"1.0"`；字段只增不改 |
| `summary.candidates` | int | 通过等级 / 类目 / 平台过滤后产生的候选命中总数（含被排除、被消解与保留的） |
| `summary.kept` | int | 最终保留的命中数（与普通输出中的命中数一致） |
| `summary.dropped_exclude` | int | 被 `exclude` 语境豁免的候选数（含超出明细上限未列出的） |
| `summary.dropped_overlap` | int | 被重叠消解丢弃的候选数（含超出明细上限未列出的） |
| `summary.skipped.level` | int | 因 `--min-level` 被跳过的规则数（不逐条列出） |
| `summary.skipped.category` | int | 因 `--category` 被跳过的规则数 |
| `summary.skipped.platform` | int | 因 `--platform` 被跳过的平台规则数 |
| `summary.truncated` | bool | `dropped` 明细是否被截断（明细上限 200 条，计数始终为真实值） |
| `kept[]` | object | 最终保留的命中，按 `start` 升序（同位置 national 在前） |
| `kept[].rule_id` / `term` | string | 规则 id 与词条名 |
| `kept[].start` / `end` | int | 原文中的字符偏移（`[start, end)`，与普通 JSON 输出的 `start` / `end` 一致，归一化命中映射回原文） |
| `kept[].text` | string | 原文命中片段 |
| `kept[].scope` | string | `national`（广告法词库）或 `platform`（平台规则） |
| `dropped[]` | object | 被排除 / 消解的候选，按 `start`、`end`、`rule_id`、`reason` 升序 |
| `dropped[].reason` | string | `exclude`（语境豁免）或 `overlap`（重叠消解） |
| `dropped[].exclude_pattern` | string | `reason=exclude` 时出现：命中的 `exclude` 正则原文 |
| `dropped[].context` / `context_start` / `context_end` | string / int | `reason=exclude` 时出现：参与 `exclude` 判断的上下文窗口及其在原文中的偏移（候选前后各取至多 10 / 12 字符） |
| `dropped[].winner` | string | `reason=overlap` 时出现：已选中并覆盖该候选的规则 id（`chosen` 中第一条与其重叠的规则） |

## 文本输出示例

```text
── 解释（--explain · 诊断视图，不构成法律结论） ──────────
候选 4 · 保留 1 · 语境豁免 1 · 重叠消解 2 · 过滤跳过：等级 0 / 类目 0 / 平台 0
保留：
  [national] abs-154 全网最低价  @13-18「全网最低价」
被排除 / 消解：
  [national] abs-173 最高  @0-2「最高」  语境豁免 /最高(?:…)/  上下文：「最高人民法院发布指导意见，全」
  [national] abs-155 全网最低  @13-17「全网最低」  被 abs-154 重叠消解
  [national] abs-009 最低价  @15-18「最低价」  被 abs-154 重叠消解
```

## 说明与限制

- 过滤类原因（等级 / 类目 / 平台）只在 `summary.skipped` 计数，不逐条列出，避免输出爆炸。
- 归一化命中（繁体 / 全角）的 `start` / `end` / `text` / `context` 均指向原文，与普通 JSON 输出一致。
- `winner` 取重叠消解时已选中列表中第一条重叠的规则；同一候选与多条已选规则重叠的极端情况只记录该条。
- 诊断信息不参与 `--fail-on` 判定，也不改变检测结论；如对某条命中存疑，请结合商品类别、资质与语境复核。
