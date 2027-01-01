# `--explain` 输出结构（schema 1.1）

`--explain` 是命令行版的诊断视图：说明一次检测中「哪些规则命中、哪些候选被 `exclude` 语境豁免、哪些被句子级语境识别剔除、哪些被重叠消解、有多少规则被过滤跳过」。**它是调试信息，不是法律结论**，不改变匹配结果、风险等级与 `--fail-on` 语义。

- 实现范围：`--explain` 仅命令行（Python 引擎 + CLI）提供；句子级语境识别本身在 Python 与 JS 引擎同步实现（见 [sentence-context.md](sentence-context.md)），网页版 / 扩展不在 `--explain` 范围。
- 默认关闭：不传 `--explain` 时输出与之前完全一致。
- 与 `--format` 的组合：
  - `--format text --explain`：在文本输出末尾追加「解释（--explain · 诊断视图，不构成法律结论）」段；
  - `--format json --explain`：在 JSON 顶层新增 `explain` 对象，原有字段不变；
  - `--format md --explain`：不支持，stderr 提示，退出码 `2`。
- 退出码不变：`0` 正常、`1` 仅由 `--fail-on` 触发、`2` 参数错误、`3` 词库读取失败。
- 版本：`1.1` 在 `1.0` 基础上**只增不改**——新增 `summary.dropped_context`、`dropped[].reason = "context"` 及对应字段。

## JSON 结构

```json
{
  "explain": {
    "schema_version": "1.1",
    "summary": {
      "candidates": 4,
      "kept": 1,
      "dropped_exclude": 1,
      "dropped_context": 0,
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

`reason = "context"` 的条目示例（输入「我最近在学游泳，教练说我是他带过学得最快的学员。」）：

```json
{
  "rule_id": "abs-040",
  "term": "最快",
  "start": 18,
  "end": 20,
  "text": "最快",
  "reason": "context",
  "signal": "narrative",
  "signal_label": "个人叙述 / 他人转述",
  "sentence": "我最近在学游泳，教练说我是他带过学得最快的学员。",
  "sentence_start": 0,
  "sentence_end": 24,
  "scope": "national"
}
```

## 字段说明

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `schema_version` | string | 本结构版本，当前 `"1.1"`；字段只增不改 |
| `summary.candidates` | int | 通过等级 / 类目 / 平台过滤后产生的候选命中总数（含被排除、被剔除、被消解与保留的） |
| `summary.kept` | int | 最终保留的命中数（与普通输出中的命中数一致） |
| `summary.dropped_exclude` | int | 被 `exclude` 语境豁免的候选数（含超出明细上限未列出的） |
| `summary.dropped_context` | int | 被句子级语境识别（`data/words.json` 的 `context` 配置）剔除的候选数（含超出明细上限未列出的） |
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
| `dropped[]` | object | 被排除 / 剔除 / 消解的候选，按 `start`、`end`、`rule_id`、`reason` 升序 |
| `dropped[].reason` | string | `exclude`（语境豁免）、`context`（句子级语境识别）或 `overlap`（重叠消解） |
| `dropped[].exclude_pattern` | string | `reason=exclude` 时出现：命中的 `exclude` 正则原文 |
| `dropped[].context` / `context_start` / `context_end` | string / int | `reason=exclude` 时出现：参与 `exclude` 判断的上下文窗口及其在原文中的偏移（候选前后各取至多 10 / 12 字符） |
| `dropped[].signal` | string | `reason=context` 时出现：命中的语境信号 id（如 `narrative` / `citation`） |
| `dropped[].signal_label` | string | `reason=context` 时出现：信号中文标签 |
| `dropped[].sentence` / `sentence_start` / `sentence_end` | string / int | `reason=context` 时出现：参与判断的整句（原文，含句末标点）及其在原文中的偏移 |
| `dropped[].winner` | string | `reason=overlap` 时出现：已选中并覆盖该候选的规则 id（`chosen` 中第一条与其重叠的规则） |

## 文本输出示例

```text
── 解释（--explain · 诊断视图，不构成法律结论） ──────────
候选 4 · 保留 1 · 语境豁免 1 · 句子语境 0 · 重叠消解 2 · 过滤跳过：等级 0 / 类目 0 / 平台 0
保留：
  [national] abs-154 全网最低价  @13-18「全网最低价」
被排除 / 消解：
  [national] abs-173 最高  @0-2「最高」  语境豁免 /最高(?:…)/  上下文：「最高人民法院发布指导意见，全」
  [national] abs-155 全网最低  @13-17「全网最低」  被 abs-154 重叠消解
  [national] abs-009 最低价  @15-18「最低价」  被 abs-154 重叠消解
```

句子语境剔除时的输出：

```text
候选 1 · 保留 0 · 语境豁免 0 · 句子语境 1 · 重叠消解 0 · 过滤跳过：等级 0 / 类目 0 / 平台 0
被排除 / 消解：
  [national] abs-040 最快  @18-20「最快」  句子语境·个人叙述 / 他人转述：「我最近在学游泳，教练说我是他带过学得最快的学员。」
```

## 说明与限制

- 过滤类原因（等级 / 类目 / 平台）只在 `summary.skipped` 计数，不逐条列出，避免输出爆炸。
- 处理顺序：候选生成 → `exclude` 语境豁免 → 句子级语境识别（`context`）→ 重叠消解。同一候选只会按最先命中的一步记一次 `dropped`。
- 句子级语境识别中，句级条件看整句，`guard`（营销信号）与 `near_before` 只看命中词所在的逗号分句；`dropped[].sentence` 仍记录整句。规则见 [sentence-context.md](sentence-context.md)。
- 归一化命中（繁体 / 全角）的 `start` / `end` / `text` / `context` / `sentence` 均指向原文，与普通 JSON 输出一致。
- `winner` 取重叠消解时已选中列表中第一条重叠的规则；同一候选与多条已选规则重叠的极端情况只记录该条。
- 诊断信息不参与 `--fail-on` 判定，也不改变检测结论；如对某条命中存疑，请结合商品类别、资质与语境复核。

## v0.8.0 补充

常规 JSON 命中增加 confidence（high、medium、low）和 review_required。需复核的别名不输出自动替换内容。诊断的 context 原因新增 negation、denied_percentage、denied_guarantee、disclaimer、record、quoted_term 信号，仍使用原有 signal 与 signal_label 字段。
