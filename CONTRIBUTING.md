# 贡献指南

感谢你愿意让这份词库更准确。无论是补充新词条、修正误报，还是指出依据错误，都非常欢迎。

## 基本原则

1. **每条规则都要有依据**：至少能指出一部法律、行政法规、部门规章、国家标准或监管部门公开口径；拿不准的，放到「中风险」或「提示」，并在建议里写清需要核实的条件。
2. **宁可少报，不要滥报**：这是一个自查工具而不是处罚依据；误报太多会让人放弃使用。
3. **不收录仅凭事实即可豁免的内容**：例如具体专利号、真实资质编号本身不是违禁词，规则只针对「冒用/夸大/无法证明」的表达方式。
4. **注意语境豁免**：如果一个词在正常表达中高频出现（如「第一」「最高」「保本」），请同时补上 `exclude` 正则，避免误伤。
5. **法律条文引用要准确**：只写你能确认的条款；不确定条款序号时，写到法律名称即可，不要编造条号。

## 如何新增或修改词条

广告法词库的数据源是 `data/words.json` 中的 `rules` 数组；平台规则的数据源是 `data/platforms.json` 中的 `rules` 数组；行业模式的数据源是 `data/industries.json` 中的 `industries` 数组。网页版与扩展的内嵌数据由脚本生成，**不要直接改 `index.html`、`extension/data.js`、`extension/platforms.js` 或 `extension/industries.js` 里的数据块**。

一条广告法规则的结构：

```json
{
  "id": "abs-189",
  "term": "最好用",
  "category": "absolute",
  "level": "high",
  "advice": "可选：覆盖类目默认建议的针对性改写建议",
  "basis": "可选：覆盖类目默认依据的具体条款",
  "pattern": "可选：正则表达式（写了它就不再按字面匹配）",
  "exclude": "可选：语境豁免正则，命中上下文时忽略该次匹配",
  "rewrite": "可选：替换后的建议表述；正则规则可使用 $1…$9 引用捕获组"
}
```

字段说明：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | `<类目前缀>-<三位序号>`，如 `abs-189`；类目前缀见 `data/words.json` 中各规则的已有 id |
| `term` | 是 | 展示给用户的词条名；正则规则请起一个可读的名字，如 `原价 X / 现价 Y（正则）`。**全局唯一** |
| `category` | 是 | `absolute` / `authority` / `medical` / `beauty` / `food` / `finance` / `education` / `sale` / `claim` / `realestate` / `folk` |
| `level` | 是 | `high`（高风险）/ `medium`（中风险）/ `low`（提示） |
| `pattern` | 否 | 正则表达式，大小写不敏感、全局匹配。**禁止使用 lookbehind `(?<=` / `(?<!`**（旧版 Safari 不支持）；请用非捕获组 `(?:...)`；保证 Python `re` 与 JavaScript `RegExp` 都能编译通过 |
| `exclude` | 否 | 语境豁免正则：在命中位置前后约 10 个字符的窗口中搜索，匹配则忽略本次命中 |
| `advice` | 否 | 针对该词条的改写建议；省略时使用类目默认建议 |
| `basis` | 否 | 针对该词条的法律依据；省略时使用类目默认依据 |
| `rewrite` | 否 | 机器替换建议（单行文本）。字面规则直接写成替换后的短语；正则规则可用 `$1`…`$9` 引用捕获组（如 `sale-042` 的 `活动价 $1 元（优惠真实、规则清晰）`）。替换后的短语应尽量避免再次命中任何规则（`tests/engine.test.mjs` 会对字面词条自动校验） |

### 平台规则（v0.3.0，`data/platforms.json`）

平台规则结构与广告法规则类似，但用 `platforms` 数组替代单一类目不跨平台，并用自己的平台类目与来源：

```json
{
  "id": "xhs-001",
  "platforms": ["xiaohongshu"],
  "category": "pdiversion",
  "level": "high",
  "term": "看我主页",
  "basis": "《小红书蒲公英内容合作规范》：禁止以“看我主页、dd我、看我置顶”等话术引导站外导流。",
  "source_ids": ["xhs-pgy-diversion"],
  "rewrite": "欢迎通过小红书站内私信咨询"
}
```

- `platforms`：必填，取值必须是 `platforms` 中的平台 ID（`xiaohongshu` / `douyin` / `wechat` / `weibo` / `bilibili` / `zhihu` / `kuaishou` / `taobao` / `jd` / `pdd`）；跨平台通用规则或电商通用规则可挂多个平台。
- `category`：必填，平台类目 ID：`pdiversion`（站外导流/私下交易）、`pinduce`（诱导互动/关注）、`pfake`（虚假营销/虚构体验）、`punmarked`（商业推广未披露）、`pspam`（刷量/低质营销）、`ptitle`（标题党/煽动误导）、`pqual`（无资质专业推广）、`pecom`（商品信息/交易违规）、`pminor`（不良价值观/未成年人保护）。
- `source_ids`：必填，引用 `data/platforms.json` 的 `sources` 中的 ID；每条平台规则必须有至少一条官方依据。
- `basis` / `advice` / `pattern` / `exclude` / `rewrite`：含义同广告法规则；正则禁止 lookbehind，`rewrite` 必须单行，且字面规则的 `rewrite` 不应再次命中自身（测试自动校验）。
- 新增平台来源时，在 `data/platforms.json` 的 `sources` 中补充 `{id, short, name, authority, published, url, note}`，并确保 `url` 为官方公开链接。
- `data/platforms.json` 的 `meta.version` 必须与 `data/words.json` 的 `meta.version` 保持一致；`meta.platform_rule_count` 必须等于 `rules` 数量。

### 行业模式（v0.5.0，`data/industries.json`）

- 顶层结构：`meta`（`version`、`updated`、`industry_count`、`extra_rule_count`、`note`、`disclaimer`）与 `industries` 数组。
- 每个行业包含 `id`、`name`、`short`、`description`、`categories`（启用的基础类目 ID，必须存在于 `data/words.json` 的 `categories`）与 `extra_rules`。
- 每条 `extra_rules` 字段：`id`（前缀 `ind-<行业缩写>-`，全局唯一）、`term`（同行业内唯一，且不要与基础词库 `term` 重复）、`category`（基础类目 ID）、`level`、`advice`、`rewrite`（单行）、`basis`、`source_ids`（引用 `data/words.json` 的 `meta.sources`）；可选 `pattern` / `exclude`（同样禁止 lookbehind）。
- 行业专项规则仅在启用对应行业模式时参与检测，不改变基础词库的 `rule_count`；`meta.industry_count` 与 `meta.extra_rule_count` 必须与实际数量一致，`meta.version` 与主词库一致。
- 自定义词库由用户自行导入（网页版 / 扩展弹窗 / CLI `--custom-rules`），格式见 README「行业模式与自定义词库」一节；解析逻辑以 `src/engine.js` 的 `parseCustomRules` 与 `cli/adcheck.py` 的 `parse_custom_rules_text` 为准，修改时请同步两端测试。

### 来源与类目豁免

- 所有来源放在 `meta.sources`，每个来源是一个对象：`id`、`short`（界面展示的短名）、`name`、`authority`（发布机关）、`published`（发布日期 `YYYY-MM-DD`）、`effective`（施行/实施日期，可为空）、`url`（官方链接）、`note`（要点）。
- 每个类目需有 `source_ids`（引用 `meta.sources` 中的 `id`）和 `exemption`（该类目的豁免情形与边界说明）。
- 修改来源后，网页版、扩展面板、CLI 与 Markdown 报告会自动同步。

### 级别怎么定

- **high（高风险）**：法条或规章明确禁止的表述，例如「国家级」「最好」「根治」「保本」「保过」「包治百病」。
- **medium（中风险）**：是否违规高度依赖商品类别、资质、证据与语境，例如「美白」（特殊化妆品持证可用）、「零添加」（新国标实施后有明确限制）、「原价」（须为七日内最低成交价）。
- **low（提示）**：本身不一定违法，但容易引发误解或争议，例如「最新」「原价」「0 糖」「仅剩 X 件」。

### 正则规则写法提示

- 仅使用 Python `re` 与 JavaScript `RegExp` 的公共语法子集：`(?:...)`、`[一-龥]`、`\d`、`\s`、`{0,6}`、`|`、`+?`。
- 不要使用命名分组、`(?<=`、`(?<!`、`\p{...}`、条件表达式。
- 在 JSON 字符串中反斜杠需要转义，例如 `\\d`、`\\s`。
- 正则规则与字面规则重叠时，引擎优先保留**更长、等级更高**的命中，不必担心重复提示。

## 修改后必须运行

```bash
# 1. 校验词库并同步 index.html 与 extension/ 生成文件
python tools/build.py

# 2. 校验繁简单字映射表与 opencc-js 同步（仅升级 vendor/opencc-js/ 后需要先运行 node tools/gen_t2s.mjs）
node tools/gen_t2s.mjs --check

# 3. 运行 Python 单元测试与 Node 引擎测试
python -m unittest discover -s tests -v
node --test tests/engine.test.mjs
```

都通过后再提交 PR；改动网页版 / 扩展 / 归一化逻辑时，建议再运行一次浏览器冒烟测试（`npm ci && npx playwright install chromium && npm run test:browser`）。`tools/build.py` 会重写以下自动生成文件，请一并提交：

- `index.html` 中的 `@adcheck-opencc`、`@adcheck-data`、`@adcheck-platforms`、`@adcheck-industries` 与 `@adcheck-engine` 标记块；
- `extension/engine.js`（来自 `src/engine.js`）；
- `extension/data.js`（来自 `data/words.json`）；
- `extension/platforms.js`（来自 `data/platforms.json`）；
- `extension/industries.js`（来自 `data/industries.json`）；
- `extension/vendor/opencc-js/`（来自 `vendor/opencc-js/` 的 `t2cn.js` 副本与许可证文件）。

只改匹配 / 改写 / 报告逻辑时，请修改唯一源文件 `src/engine.js`，不要手改 `index.html` 或 `extension/engine.js` 里的副本；`data/t2s.json` 由 `tools/gen_t2s.mjs` 生成，不要手改。第三方依赖准入原则：许可证合规（优先 MIT / Apache-2.0 / BSD 等宽松许可）、可离线自包含、保留 LICENSE / NOTICE 与来源，并同步更新 `THIRD_PARTY_NOTICES.md`。

如果新增了典型匹配场景，欢迎在 `tests/test_adcheck.py` 或 `tests/engine.test.mjs` 里补一条用例。

## 报告误报 / 漏报

- 网页版命中卡片、词库浏览器与扩展面板都带「误报反馈」链接，会自动预填规则 ID、词条、命中片段与渠道，跳转到 `.github/ISSUE_TEMPLATE/false-positive.yml`；
- 漏报或新词条建议可使用 `.github/ISSUE_TEMPLATE/new-rule.yml`；
- 直接提 Issue 时请尽量附上：
  1. 原始文案片段（可脱敏）；
  2. 你认为不应命中 / 应该命中的词条；
  3. 对应的法条或监管口径（如能找到）。

## 提交信息

建议使用简短的中文或英文说明，例如：

- `feat(words): 补充化妆品新国标禁用词`
- `fix(exclude): 修复“确保本次”误报“保本”`
- `docs: 更新来源说明`

感谢你的贡献！

## 规避写法

基础字面量规则可用 aliases 数组维护规避写法，每项为 2 至 32 个汉字或小写 ASCII 字母，不能与现有词条或其他别名重复。缩写以小写字母结尾。新增别名时在 eval 中补充 evasion- 正反例并运行两端测试。
