# ad-law-checker 升级计划：`--explain`、误报评测集与规则包订阅化

| 项目 | 内容 |
| --- | --- |
| 文档版本 | v1.1（传阅版，2027-01-01 补充封面与自动目录） |
| 日期 | 2026-12-31 |
| 适用基线 | v0.4.0，提交 `652aa81`（含 2026-12-31 输入编码 / `--file` 错误处理 / CI 矩阵改动） |
| 现有基线状态 | 词库 832 + 平台规则 139 条；Python 测试 59 条、Node 测试 26 条、浏览器冒烟 1 条；CI 矩阵 `ubuntu-latest` / `windows-latest` × Python `3.9` / `3.12` / `3.13` |
| 本期范围 | 仅三项：① `--explain` 能力；② 误报评测集；③ 规则包标准订阅化 |
| 执行顺序 | **阶段 1（P0）：`--explain` 与误报评测集并行 → 阶段 2（P1）：规则包标准订阅化** |

> 本文档按**实施顺序**组织三项内容，不引入三项之外的任何需求。第 3 项「规则包标准订阅化」按要求展开定位、覆盖范围、交付形态与边界。

---

## 0. 总览

### 0.1 为什么是这个顺序

1. `--explain` 与误报评测集是**质量基础设施**：前者回答「为什么命中 / 为什么没命中」，后者把「误报」变成可量化、可回归的指标。两者都只依赖现有引擎与 CLI，成本低、风险小。
2. 规则包一旦对外作为「标准」发布，任何版本的内容质量都需要评测集做背书、需要 `--explain` 做误报归因。先有度量与解释能力，再对外承诺标准，顺序不能反。
3. 规则包订阅化涉及托管配置（GitHub Pages 当前未启用，实测 404）、版本发布流程（仓库当前无 tag / release）等外部依赖，放在阶段 2 更稳妥。

### 0.2 阶段与优先级

| 阶段 | 优先级 | 内容 | 预估工作量 | 出口标准 |
| --- | --- | --- | --- | --- |
| 阶段 0 | — | 确定 `--explain` 输出结构（`docs/explain-schema.md` 草案）与评测集标注规范；生成首份基线 | 约 1 人日 | 两份规范定稿；基线文件入库 |
| 阶段 1A | **P0** | `--explain` 能力（CLI + Python 引擎） | 约 3–5 人日 | 第 1 章 AC-A 全部通过 |
| 阶段 1B | **P0**（与 1A 并行，标注可先行） | 误报评测集 + 首轮误报修复 | 约 4–6 人日（含标注） | 第 2 章 AC-B 全部通过 |
| 阶段 2 | **P1** | 规则包标准订阅化（静态规则包 + manifest + 校验 + 托管 + 文档） | 约 5–8 人日 | 第 3 章 AC-C 全部通过 |

> 工作量为单人估算，仅用于排期参考；每项独立成 PR，互不阻塞。

### 0.3 本期明确不做（防止范围蔓延）

- 不改网页版 / 浏览器扩展 UI，不新增扩展权限，不改变「离线、无网络请求」定位（规则包只面向外部消费方分发，不由扩展运行时拉取）。
- 不改词库字段语义、不新增规则字段（评测闭环中的误报修复只允许使用现有 `exclude`、`advice`、`rewrite` 等既有字段）。
- 不做 `--baseline`、`--diff`、SARIF、批量检测、OCR、编辑器式交互、多法域词库包、在线 API、账号体系、推送服务等其他方向。
- 不改版本号与 `CHANGELOG.md` 发版流程（发版时统一处理）。

---

## 1. 升级项 A：`--explain` 能力（P0，先做）

### 1.1 目标

为命令行版增加 `--explain` 诊断视图，使规则贡献者与排查误报的用户能够回答四个问题：

1. 哪些规则在什么位置产生了候选命中（kept）；
2. 哪些候选被 `exclude` 语境豁免排除，命中了哪条 `exclude` 正则、上下文是什么；
3. 哪些候选被重叠消解丢弃，被哪条规则覆盖；
4. 有多少规则因 `--min-level` / `--category` / `--platform` 过滤被跳过（按原因计数）。

**不改匹配结果、不改默认输出、不改退出码语义**；纯本地计算，无新增输入输出依赖。

### 1.2 适用范围

| 维度 | 内容 |
| --- | --- |
| 包含 | `cli/adcheck.py`：`Engine` 的解释接口、`--explain` 参数、文本与 JSON 渲染；`docs/explain-schema.md`；`tests/test_adcheck.py` 新增用例；README 参数表与示例 |
| 不包含 | JS 引擎（`src/engine.js`）与网页版 / 扩展 UI 的解释展示（本期只在 CLI / Python 引擎实现，文档写明；后续如需在网页版展示可复用同一数据结构，不在本期） |
| 不包含 | 新增规则字段、修改风险等级判定、修改 `--fail-on` 语义、输出法律意见 |

### 1.3 行为设计（验收依据）

- **开关**：`--explain` 默认关闭；不传时所有输出与当前基线完全一致。
- **与 `--format` 的组合**：
  - `--format text --explain`：在现有文本输出之后追加「解释（--explain）」段（人类可读，按 kept / dropped 分组）。
  - `--format json --explain`：在 JSON 顶层新增 `explain` 对象，原有字段保持不变。
  - `--format md --explain`：不支持，stderr 给出说明，退出码 `2`。
- **`explain` 对象结构**（草案，最终以 `docs/explain-schema.md` 为准）：

  ```json
  {
    "summary": {
      "candidates": 3, "kept": 1, "dropped_exclude": 1, "dropped_overlap": 1,
      "skipped": { "level": 0, "category": 0, "platform": 0 },
      "truncated": false
    },
    "kept": [
      { "rule_id": "abs-001", "term": "最好", "start": 6, "end": 8, "scope": "national" }
    ],
    "dropped": [
      { "rule_id": "abs-173", "term": "最高", "start": 0, "end": 2, "reason": "exclude",
        "exclude_pattern": "最高(?:…)", "context": "最高人民法院", "context_start": 0, "context_end": 4 },
      { "rule_id": "abs-155", "term": "最低价", "start": 8, "end": 11, "reason": "overlap", "winner": "abs-154" }
    ]
  }
  ```

  - `reason` 取值：`exclude`、`overlap`；被过滤跳过的规则不逐条列出，只在 `summary.skipped` 计数。
  - `scope` 取值：`national` / `platform`（与现有 `findAll` 的 scope 一致）。
  - 输出上限：`dropped` 明细最多 200 条，超出时 `truncated: true` 且计数仍为真实值。
- **引擎接口**：新增 `Engine.explain(text, min_level, categories, platforms) -> dict`；内部 `_scan()` 增加可选 `trace` 参数，不改变 `find_matches` / `find_platform_matches` 的返回结构。
- **退出码**：`0` 正常、`1` 仅由 `--fail-on` 触发、`2` 参数错误（含 `--explain --format md`）、`3` 词库读取失败，均不变。

### 1.4 核心交付物

| 交付物 | 路径 | 内容 |
| --- | --- | --- |
| 引擎解释接口 | `cli/adcheck.py` | `_scan(..., trace=None)`；`Engine.explain()`；不改变既有匹配逻辑与结果 |
| CLI 参数与渲染 | `cli/adcheck.py` | `--explain` 参数；`format_explain_text()`；`format_json()` 增加 `explain` 字段；`--format md` 组合校验 |
| 输出结构文档 | `docs/explain-schema.md` | 字段定义、`reason` 枚举、示例（含 `最高人民法院` / `全网最低价` / `最高气温` 三个样例） |
| 测试 | `tests/test_adcheck.py` | 新增 `ExplainTest`：kept / exclude / overlap / 过滤计数 / JSON 结构 / md 组合报错 / 默认输出不变 / 截断上限 |
| 使用文档 | `README.md` | CLI 参数表新增 `--explain`；示例命令与输出片段；注明「诊断视图，不构成法律结论」 |

### 1.5 验收标准

| 编号 | 验收标准 |
| --- | --- |
| AC-A1 | **默认行为零变化**：不传 `--explain` 时，现有 59 条测试全部通过；`--format json` / `--format md` 输出与改动前逐字节一致（新增快照测试守护） |
| AC-A2 | **四类归因正确**：① `最高人民法院` 对 `最高` 给出 `reason=exclude` 并带上下文与 `exclude_pattern`；② `全网最低价` 对 `最低价` 给出 `reason=overlap`、`winner=abs-154`；③ 正常命中出现在 `kept`；④ `--min-level high` 时低等级规则计入 `summary.skipped.level` 且不逐条列出 |
| AC-A3 | **格式契约**：`--format json --explain` 可被 `json.loads` 解析且字段与 `docs/explain-schema.md` 一致；`--format md --explain` 退出码 `2` 且 stderr 有中文说明 |
| AC-A4 | **退出码不变**：`--explain` 不改变 `--fail-on` 判定（命中高风险时仍返回 1，无命中返回 0） |
| AC-A5 | **性能可接受**：关闭 `--explain` 时无额外开销（基准对比误差内）；开启时 2 万字文案耗时不超过默认模式的 2 倍且 < 1 秒（本机基准，记录在 PR 描述） |
| AC-A6 | **测试与文档**：新增 ≥ 8 条单元测试且全量通过；README 参数表、示例与 `docs/explain-schema.md` 已更新 |
| AC-A7 | **不触碰数据与匹配结果**：`data/words.json`、`data/platforms.json` 无改动；Node 引擎 26 条测试与浏览器冒烟不受影响 |

### 1.6 依赖

- 现有 `Engine._scan()` 的「候选生成 → exclude 过滤 → 排序 → 重叠消解」四段结构，需要在记录 trace 的同时保持结果完全一致（由 AC-A1 与现有测试守护）。
- 现有 CLI 参数体系（`--format`、`--min-level`、`--category`、`--platform`、`--fail-on`）与 `format_json()` 结构。
- 与升级项 B 联动：评测集负样本的误报归因直接使用 `--explain`；在 `--explain` 完成前，评测集可先以人工方式标注归因，完成后替换为自动归因（不阻塞 1B 的标注工作）。

### 1.7 风险与缓解

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 重构 `_scan` 记录 trace 时改变匹配结果或顺序 | 现有命中结果回归 | 默认路径不构建 trace；AC-A1 快照 + 现有 59 条测试 + 评测集门禁三重守护 |
| 长文本下候选极多导致输出/内存膨胀 | JSON 体积大、变慢 | 只列 kept / dropped 明细、过滤类只计数；`dropped` 上限 200 条 + `truncated` 标记 |
| 用户把诊断信息当作法律结论 | 误导 | 输出与文档均标注「诊断视图，不是法律结论」；不改变风险等级与依据字段 |
| 仅 Python 实现被误解为「三端一致」承诺 | 预期偏差 | `docs/explain-schema.md` 与 README 写明本期仅 CLI；JS 引擎不在范围 |
| 解释字段后续频繁变动 | 下游解析不稳定 | `explain` 顶层加 `schema_version`（初版 `"1.0"`），字段只增不改 |

---

## 2. 升级项 B：误报评测集（P0，先做）

### 2.1 目标

建立一份**可重复运行、可量化、可回归**的评测语料与指标，把「误报」从主观感受变成工程指标：

- 对负样本：命中任意规则即记为一次误报（FP）；
- 对正样本：未命中预期规则即记为一次漏报（FN）；
- 每次词库或引擎改动，都能输出「比基线变好还是变坏」，并在 CI 中阻断退化。

### 2.2 适用范围

| 维度 | 内容 |
| --- | --- |
| 包含 | 评测语料（正 / 负 / 边界样本）、标注规范、评测脚本、基线与门禁测试、基于评测结果的首轮误报修复（仅用现有 `exclude` 等字段） |
| 不包含 | 线上用户数据收集、遥测、网络上报；LLM 生成语料；词库的大规模扩词或新类目；网页版 / 扩展展示 |
| 不包含 | 修改引擎匹配算法（性能、算法优化不在本期） |

### 2.3 数据集设计

**目录结构**

```
eval/
  README.md            # 标注规范、样本新增流程、指标定义、争议处理
  positives.jsonl      # 应命中：每行一条样本
  negatives.jsonl      # 不应命中：每行一条样本
  edge_cases.jsonl     # 边界：exclude 豁免、平台差异、繁简/全角、否定句
  baseline.json        # 基线指标（日期、词库版本、fp_count、fp_rate、recall 等）
tools/
  eval_fp.py           # 评测运行器（纯标准库）
tests/
  test_eval_gate.py    # CI 门禁（随 unittest discover 自动运行）
```

**样本字段（JSONL，每行一个对象）**

```json
{"id": "neg-012", "text": "分享一组治愈系插画，配色温柔。", "platforms": ["all"],
 "expect": {"no_hit": true}, "rationale": "日常分享，非广告宣传，治愈系为画风描述", "status": "confirmed"}
{"id": "pos-003", "text": "这款面霜全网最低价，最后一天！", "platforms": ["all"],
 "expect": {"rule_ids": ["abs-154"]}, "rationale": "绝对化用语 + 价格促销", "status": "confirmed"}
```

- `expect`：负样本用 `{"no_hit": true}`；正样本用 `{"rule_ids": [...]}`（至少命中其一即召回）。平台样本用 `platforms` 指定（如 `["xiaohongshu"]`），默认 `["all"]`。
- `status`：`confirmed`（计入指标）或 `disputed`（存在口径争议，不计入门禁，留档待议）。
- 所有样本必须填写 `rationale`（≤ 50 字）；禁止粘贴真实个人信息，手机号等一律使用占位符。

**首批规模与覆盖要求**

| 类别 | 数量 | 覆盖要求 |
| --- | --- | --- |
| 正样本 `positives.jsonl` | ≥ 40 条 | 覆盖全部 11 个广告法类目（每类目 ≥ 2 条）；覆盖 24 条正则规则中至少 10 条；含平台规则正样本 ≥ 10 条（覆盖至少 5 个平台） |
| 负样本 `negatives.jsonl` | ≥ 60 条 | 非广告语境（日常分享、科普、影评、新闻转述）≥ 20 条；作品名 / 专有名词（如「封神」）≥ 5 条；工艺 / 医学科普（如「灭菌工艺」「无痛分娩科普」）≥ 5 条；否定句与自我比较（如「不是最好的，但足够用」）≥ 5 条；其余为普通生活文案 |
| 边界样本 `edge_cases.jsonl` | ≥ 20 条 | 现有 `exclude` 白名单命中（`最高人民法院`、`第一时间`、`确保本次`、`打包过程`、`不必买` 等）≥ 8 条；平台差异（同一文案在不同 `platforms` 下结果不同）≥ 4 条；繁体 / 全角命中 ≥ 4 条；`--no-normalize` 对照 ≥ 2 条 |

**指标定义**（样本级，均为 `confirmed` 样本）

- `fp_count`：负样本中命中至少 1 条规则的样本数；`fp_rate = fp_count / 负样本数`。
- `fn_count`：正样本中未命中任何期望规则的样本数；`recall = 1 - fn_count / 正样本数`。
- `fp_by_rule`：按 `rule_id` 聚合的误报次数（定位最常误伤的规则）。
- 门禁规则：**不劣于基线**——`fp_count ≤ baseline.fp_count` 且 `recall ≥ baseline.recall`；不设固定绝对值，避免误伤正常的规则迭代。

### 2.4 核心交付物

| 交付物 | 路径 | 内容 |
| --- | --- | --- |
| 评测语料 | `eval/positives.jsonl`、`eval/negatives.jsonl`、`eval/edge_cases.jsonl` | 满足 2.3 规模与覆盖要求 |
| 标注规范 | `eval/README.md` | 字段说明、判定口径（什么算误报 / 漏报）、新增与复核流程、`disputed` 处理、隐私与版权约定 |
| 评测运行器 | `tools/eval_fp.py` | 纯标准库；复用 `cli/adcheck.py` 的 `Engine`；输出 `fp_count`、`fp_rate`、`fn_count`、`recall`、`fp_by_rule`、与 `eval/baseline.json` 的 diff；支持 `--format text\|json`、`--update-baseline`（需人工确认） |
| 基线 | `eval/baseline.json` | 记录基线指标、生成日期、词库版本、样本数量 |
| CI 门禁 | `tests/test_eval_gate.py` | 纳入 `python -m unittest discover -s tests`；断言门禁规则；失败信息列出新增 FP / FN 样本 id 与 `rule_id` |
| 首轮误报修复 | `data/words.json`（仅 `exclude` 等既有字段） | 针对评测确认的误报补充语境豁免，每条修复须附对应负样本与正样本回归 |
| 测试 | `tests/test_adcheck.py` | 评测运行器与门禁自身的单元测试（如篡改负样本必失败） |

### 2.5 验收标准

| 编号 | 验收标准 |
| --- | --- |
| AC-B1 | **规模与覆盖达标**：三类样本数量达到 2.3 表格要求；11 个类目、≥ 10 条正则规则、≥ 5 个平台被正样本覆盖；每条样本 `rationale` 非空 |
| AC-B2 | **标注规范可用**：`eval/README.md` 写明字段、判定口径、新增流程与 `disputed` 处理；任意第三方按文档可独立新增一条样本并跑出结果 |
| AC-B3 | **脚本可用**：`python tools/eval_fp.py` 输出完整指标与按规则 Top FP，支持与基线 diff；纯标准库、无网络；本地运行 < 5 秒；Windows / Linux / macOS 结果一致 |
| AC-B4 | **门禁生效**：`python -m unittest discover -s tests` 包含评测门禁并通过；在测试中构造「人为退化」（如临时去掉 `abs-173` 的 `exclude` 或临时新增一条会命中的负样本）时门禁必然失败并指出样本 id（用临时数据验证，不污染词库） |
| AC-B5 | **基线入库**：`eval/baseline.json` 含日期、词库版本、样本数与指标；更新基线需在 PR 说明原因（写入 `eval/README.md`） |
| AC-B6 | **首轮闭环**：评测暴露的已确认误报修复 ≥ 5 条（仅使用 `exclude` 等现有字段）；修复后 `fp_rate ≤ 5%`、`recall ≥ 95%` 且不低于基线；每条修复附对应负样本；不得引入新的正样本漏报 |
| AC-B7 | **CI 全绿**：三平台矩阵（ubuntu / windows × 3.9 / 3.12 / 3.13）上全量测试（含评测门禁）通过（由维护者在确认后手动触发 `workflow_dispatch` 验证） |

### 2.6 依赖

- 现有 `Engine.find_matches` / `find_platform_matches` 与 CLI 的 `--platform`、`--no-normalize` 能力；`data/words.json` 的 `exclude` 机制。
- 现有 CI 矩阵与 `unittest discover` 入口（无需新增 workflow）。
- 与升级项 A 联动：用 `--explain` 对 FP 样本做自动归因（命中原因是被哪条规则、是否可加 `exclude`）；1A 完成前可人工归因，不阻塞标注。
- 人工投入：语料标注与复核是主要成本，无法自动化。

### 2.7 风险与缓解

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 标注主观性（同一句是否属于广告语境） | 指标争议、门禁不稳 | 负样本只收「明确不应命中」的场景；`rationale` 必填；争议样本标 `disputed` 且不计入门禁 |
| 为过评测而过拟合（针对样本硬加 `exclude`） | 其他文案被误豁免，召回下降 | 门禁同时约束 `recall` 不下降；每条 `exclude` 必须同时补正样本 / 边界样本；每次修改后抽样复核上下文窗口是否过宽 |
| 样本含版权文本或个人信息 | 合规风险 | 只用自造句或公开短句；手机号等使用占位符；不粘贴完整受版权保护文案 |
| 评测集长期不更新、与真实文案脱节 | 指标失真 | 约定每个词库版本发布前至少新增 5 条样本（写入 `eval/README.md`）；样本只增不删，删除需 PR 说明 |
| 门禁阈值过严阻塞正常迭代 | 维护阻力 | 门禁采用「不劣于基线」而非固定绝对值；允许在 PR 说明理由后更新基线 |
| 评测脚本与主测试耦合导致测试变慢 | 开发体验 | 评测脚本纯标准库、样本量控制在百条级、单次运行 < 5 秒 |

---

## 3. 升级项 C：规则包标准订阅化（P1，随后推进）

### 3.1 定位

把 `data/words.json`（广告法词库）与 `data/platforms.json`（平台规则包）从「仓库内嵌数据」升级为**有版本、有 Schema、有校验和、可订阅的静态规则包（Rule Pack）**，让项目从「一个检测工具」变成「中文广告合规规则包标准 + 参考实现」：

- **标准**：公开的 JSON Schema + 包级元数据约定 + 校验方式，任何工具（CMS、电商 ERP、客服话术系统、第三方检测器）都可以不读本项目源码直接消费。
- **可订阅**：固定入口 URL（manifest）→ 发现版本 → 下载文件 → 校验 sha256 → 本地加载。「订阅」指**固定地址 + 版本发现 + 校验和 + 变更日志**，不是推送、不是在线 API、不需要账号。
- **静态资源**：全部是仓库内可审计的 JSON / Markdown 文件，通过 GitHub Pages、raw 文件或公共 CDN 分发；无服务器、无数据库、无运行时依赖。

### 3.2 覆盖范围

**包含（规则包内容）**

| 内容 | 说明 |
| --- | --- |
| `words.json` | 广告法词库：832 条规则、11 个类目、24 条正则、481 条改写建议、10 条 `exclude`，以及 `meta`（版本、更新日期、来源、免责声明） |
| `platforms.json` | 平台规则包：10 个平台、139 条规则、17 条正则、9 个类目、33 项平台来源 |
| `t2s.json`（可选文件） | 繁简单字映射表，供需要与 CLI 保持归一化行为一致的消费方使用；不强制 |
| 包级元数据 | `schema_version`、`version`、`updated`、文件清单（路径 / sha256 / 字节数 / 规则数）、变更日志、许可证与免责声明引用、`min_engine_version` |

**不包含（边界）**

- 不改动规则字段本身（不新增 `effective_from`、`severity_basis` 等字段；规则内容与当前 `data/*.json` 保持一致，仅追加包级元数据）。
- 不提供在线查询 API、不提供账号 / 鉴权 / 计费 / 推送（RSS、邮件订阅不在本期）。
- 不做增量包、二进制压缩包、签名（PGP / cosign）——首期为整包 JSON + sha256。
- 不做多法域 / 多语言规则包；不提供历史版本撤回（版本不可变，只能发新版本）。
- 浏览器扩展与单文件网页版**不在运行时拉取规则包**：扩展不新增网络权限，网页版保持离线自包含；规则包面向外部消费方与构建期使用。

### 3.3 交付形态

**目录布局（仓库内生成目录 `rules/`）**

```
rules/
  index.json                        # 订阅入口：当前版本、版本列表、文件清单与 sha256
  schema/
    rule-pack.schema.json           # 包与 index 的 JSON Schema（draft 2020-12）
  v0.4.0/
    words.json
    platforms.json
    t2s.json                        # 可选
    CHANGELOG.md
    LICENSE
  v0.5.0/ ...                       # 后续版本只新增目录，不修改已发布目录
```

**订阅入口 `rules/index.json`（示例）**

```json
{
  "schema_version": "1.0.0",
  "current": "0.4.0",
  "updated": "2026-12-30",
  "license": "MIT",
  "min_engine_version": "0.4.0",
  "versions": [
    {
      "version": "0.4.0",
      "updated": "2026-12-30",
      "path": "v0.4.0/",
      "files": {
        "words":     { "path": "v0.4.0/words.json",     "sha256": "…", "bytes": 0, "rules": 832 },
        "platforms": { "path": "v0.4.0/platforms.json", "sha256": "…", "bytes": 0, "rules": 139 },
        "t2s":       { "path": "v0.4.0/t2s.json",       "sha256": "…", "bytes": 0 }
      },
      "changelog": "v0.4.0/CHANGELOG.md"
    }
  ]
}
```

**访问地址（主地址 + 镜像，任一可用即可验收）**

| 渠道 | 地址 | 状态 |
| --- | --- | --- |
| GitHub Pages（主） | `https://enosh0927.github.io/ad-law-checker/rules/index.json` | 需先启用 Pages（当前未启用，实测 404） |
| raw.githubusercontent（镜像） | `https://raw.githubusercontent.com/ENOSH0927/ad-law-checker/main/rules/index.json` | 仓库公开即可用 |
| jsDelivr（镜像） | `https://cdn.jsdelivr.net/gh/ENOSH0927/ad-law-checker@main/rules/index.json` | 第三方 CDN，作为备选 |
| GitHub Release（离线包） | `ad-law-checker-rules-v0.4.0.zip` | 发版时附带，供内网 / 离线环境 |

**消费流程（文档需给出可复制命令）**

1. `GET rules/index.json`，读取 `current`（或固定某个版本号，生产环境建议固定版本）；
2. 按 `files.*.path` 下载 `words.json`、`platforms.json`（按需 `t2s.json`）；
3. 用 `tools/verify_rules_pack.py <包目录或包 URL>` 校验 sha256 与 JSON Schema（失败返回非 0 并指出文件）；
4. 加载到现有工具：`python cli/adcheck.py --file 文案.txt --data <包>/words.json --platform-data <包>/platforms.json`（复用现有参数，不新增 CLI 参数）；
5. 在报告或系统中记录规则包版本（`meta.version`）与校验和，便于追溯。

**发布规则**

- 版本号沿用词库 `meta.version`；已发布版本目录**不可变**，任何规则变化都发新版本并在 `index.json` 的 `versions` 追加条目；
- `current` 指向最新稳定版本；`updated` 取词库 `meta.updated`，保证同一输入可复现生成相同字节；
- 发布随仓库发版（tag / release）进行；生成与校验纳入 CI 的 `--check` 模式。

### 3.4 边界（再次明确）

| 边界 | 说明 |
| --- | --- |
| 不是在线服务 | 无 API、无鉴权、无计费、无 SLA 承诺；可用性依赖 GitHub / CDN，镜像互为备份 |
| 不是自动更新器 | 不向扩展、网页版推送更新；消费方自行决定何时升级版本 |
| 不是新词库 | 内容与仓库 `data/*.json` 完全一致，不新增规则字段、不改语义 |
| 不是多法域方案 | 首期只覆盖现有中文广告法词库 + 10 个平台规则包 |
| 不做增量与签名 | 首期整包 JSON + sha256；增量包、签名、SBOM 列入后续再议 |

### 3.5 目标

- 第三方在**不读源码**的情况下，按 `docs/rule-pack.md` 在 5 分钟内完成「发现版本 → 下载 → 校验 → 用 CLI 加载」；
- 规则包与仓库数据**字节级一致、可复现生成、版本不可变**；
- 为后续第三方集成（CMS、ERP、第三方检测工具）提供稳定契约。

### 3.6 核心交付物

| 交付物 | 路径 | 内容 |
| --- | --- | --- |
| JSON Schema | `rules/schema/rule-pack.schema.json` | 约束 `index.json`、`words.json`、`platforms.json` 的结构与必填字段 |
| 打包脚本 | `tools/pack_rules.py` | 从 `data/*.json` 生成 `rules/v<version>/` 与 `rules/index.json`；计算 sha256 / 字节数 / 规则数；`--check` 校验生成物与源数据一致、已发布版本未被改动 |
| 校验脚本 | `tools/verify_rules_pack.py` | 校验目录或 URL：sha256、JSON Schema、版本字段一致性；可被消费方单独使用 |
| 生成物 | `rules/` 目录 | `index.json`、`schema/`、`v0.4.0/`（含 `CHANGELOG.md`、`LICENSE`） |
| 消费文档 | `docs/rule-pack.md` | 定位、目录结构、manifest 字段、地址列表、消费步骤、版本固定建议、校验与常见错误 |
| 托管 | GitHub Pages 启用（或镜像兜底） | 至少一个主地址与一个镜像地址可访问且内容一致 |
| 测试 | `tests/test_adcheck.py`（或 `tests/test_rule_pack.py`） | 生成可复现、`--check` 通过、sha256 一致、篡改检出、版本目录不可变校验、Schema 校验 |

### 3.7 验收标准

| 编号 | 验收标准 |
| --- | --- |
| AC-C1 | `rules/index.json` 通过 `rule-pack.schema.json` 校验，且包含 `schema_version`、`current`、`updated`、`license`、`versions[]`（含 `version`、`path`、`files.{words,platforms,t2s?}.{path,sha256,bytes,rules}`、`changelog`） |
| AC-C2 | **可复现**：同一 `data/*.json` 连续两次生成字节一致；`python tools/pack_rules.py --check` 通过并纳入 CI；`index.json` 中每个 `sha256` 与实际文件一致 |
| AC-C3 | **可消费**：干净环境按 `docs/rule-pack.md` 的步骤可完成「发现 → 下载 → 校验 → 用 CLI 加载」；`python tools/verify_rules_pack.py <包目录>` 返回 0，篡改任一文件后返回非 0 并指出被改文件 |
| AC-C4 | **版本不可变**：已发布版本目录（如 `rules/v0.4.0/`）内容发生任何变化时，`pack_rules.py --check`（或对应测试）失败并提示需发布新版本 |
| AC-C5 | **地址可用**：至少一个主地址（Pages）或镜像地址（raw / jsDelivr）返回 200，下载内容与仓库 `rules/` 一致；Release 离线 zip 可选 |
| AC-C6 | **边界遵守**：`extension/manifest.json` 权限与 `index.html` 网络行为无变化（仍无网络请求）；词库字段除包级元数据外无改动；现有 59+ 条 Python 测试、26 条 Node 测试、浏览器冒烟测试全部通过 |
| AC-C7 | **文档完整**：`docs/rule-pack.md` 含定位、边界、目录结构、字段说明、地址、消费步骤与校验命令；README 增加规则包入口链接 |

### 3.8 依赖

- 阶段 1 成果：评测集门禁与 `--explain` 先就位，作为规则包每个版本的发布质量前提。
- 现有 `tools/build.py` 的词库校验逻辑（复用 `validate` / `validate_platforms` 思路，不重复实现）。
- GitHub Pages 启用（当前未启用，实测 404）；仓库发布流程（当前无 tag / release）——均可在阶段 2 内完成，期间以 raw / jsDelivr 镜像作为可用地址。
- 文档与许可：`LICENSE`、`meta.disclaimer`、平台来源说明随包分发。

### 3.9 风险与缓解

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| GitHub Pages 未启用或访问受限 | 主地址不可用 | 提供 raw / jsDelivr 镜像与 Release zip；验收允许任一主/镜像地址可用；文档给出多地址 |
| 规则包与仓库数据漂移 | 消费方拿到旧数据 | `pack_rules.py --check` 纳入 CI；`index.json` 记录 `sha256` 与 `updated`；发布由发版流程统一触发 |
| 已发布版本被误改 | 违反不可变承诺 | 校验脚本与测试检测历史版本目录变化；PR 模板提示「只增不改」 |
| 消费方跳过校验或用错版本 | 结果不可追溯 | 文档把校验列为必做步骤；提供一键校验脚本；示例中固定版本号并记录 `meta.version` |
| 被误解为在线服务 / 自动更新 | 预期错位、额外维护负担 | 文档首段定义「订阅 = 静态 manifest + 版本发现 + 校验和」；边界表写明不做 API / 推送 / 自动更新 |
| Schema 过早固化导致后续难改 | 兼容性负担 | `schema_version` 独立于规则包版本；Schema 只做加法；`min_engine_version` 声明兼容范围 |
| 包体积（约 300KB 未压缩） | 下载成本 | 首期可接受；文档说明可 gzip；增量包留待后续 |

---

## 4. 阶段计划与里程碑

### 4.1 任务分解

| 阶段 | 任务 | 依赖 | 产出 |
| --- | --- | --- | --- |
| 0 | 0.1 起草 `docs/explain-schema.md` 与 `eval/README.md` 规范；0.2 用现有引擎生成首份 `eval/baseline.json` | 无 | 规范定稿、基线入库 |
| 1A | A1 引擎 trace 接口（不改结果）→ A2 `--explain` CLI 与渲染 → A3 测试与文档 | 阶段 0 | AC-A 全部通过 |
| 1B | B1 语料编写与标注（正 / 负 / 边界）→ B2 `tools/eval_fp.py` 与门禁 → B3 用 `--explain` 归因并完成首轮误报修复 → B4 更新基线 | 阶段 0；B3 依赖 1A（或先人工归因） | AC-B 全部通过 |
| 2 | C1 Schema 与 `pack_rules.py` → C2 `verify_rules_pack.py` → C3 托管与镜像 → C4 文档与 README → C5 测试与验收 | 阶段 1 完成；Pages 启用 | AC-C 全部通过 |

### 4.2 里程碑

| 里程碑 | 内容 | 出口条件 |
| --- | --- | --- |
| M1 | `--explain` 可用 | AC-A1 ~ AC-A7 全部通过，合入主分支 |
| M2 | 误报评测集与门禁上线 | AC-B1 ~ AC-B7 全部通过，`eval/baseline.json` 入库，首轮误报修复完成 |
| M3 | 规则包标准订阅化上线 | AC-C1 ~ AC-C7 全部通过，至少一个公开地址可访问，文档可独立完成消费 |

### 4.3 变更控制

- 三项各自独立 PR，不混合改动；每项完成后由维护者手动触发 CI（`workflow_dispatch`）验证三平台矩阵。
- 任何超出本文档三项范围的建议不进入本期，如需调整范围须先更新本文档并说明理由。
