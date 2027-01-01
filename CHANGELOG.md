# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [0.9.0] - 未发布

- 新增离线来源审计、有效期提醒、规则锁文件、逐字段历史差异和独立目录恢复。CI 检查锁文件并提供审计报告。

## [0.8.2] - 未发布

- 合并 0.8.1 修复，处理 İ 引起的位置偏移，保护疑问、否定、引语和朋友称谓中的原文。
- 技能默认使用通用广告场景，改稿对比区分同规则变体与新风险。

- 新增可独立安装的 Codex 审稿技能，支持规则诊断、批量检查及改稿对比。构建检查会核对随包引擎、数据和许可证。

## [0.8.0] - 未发布

- 33 条规则收录 129 个变体，支持拼音全拼、缩写、拆字、谐音与间隔混排。
- 增加紧邻命中的否定、引用、非替代声明和诊疗资料识别，CLI 诊断会给出语境信号。
- 新增 336 条回归样本，评测总数 564。Python 测试调用 Node 对比两个引擎，无新增运行时依赖。

## [0.7.1] - 未发布

- 修正型号、项目代号及拆字跨词误报。字面和正则命中保留原策略，别名标记中或低可信度，仅提示人工复核。风险级别不变。

## [0.7.0] - 未发布

- 为 13 条基础规则增加 43 个谐音、形近字、拆字及拼音缩写别名。命中沿用原规则的等级、依据和改写，支持关闭归一化。
- 汉字之间的纯零宽字符不再限长。普通间隔仍限 3 个。
- 新增 51 个正样本和 25 个负样本，JS 与 Python 共用，更新评测基线。

## [0.6.0] - 未发布

- 网页版、浏览器扩展和 CLI 可识别纯汉字词条中的短间隔，支持繁简混排，保留原文高亮和改写范围。
- 保留原有字面量与正则扫描，补查结果参与语境豁免和重叠消解。关闭归一化即可停用补查。
- 新增双引擎边界测试和浏览器高亮验证。基础词库仍为 971 条。

## [0.5.0] - 2027-01-01

### 新增

- **行业模式（`data/industries.json`）**：
  - 内置 **9 个行业**：教育培训 `education`、医疗医美 `medical-beauty`、食品保健 `food-health`、房地产 `realestate`、金融理财 `finance`、酒类 `alcohol`、母婴 `maternal`、招聘 `recruitment`、医疗器械 `medical-device`；每个行业包含常用基础类目白名单与专项规则，共 **49 条行业专项规则**（如教育培训「包上名校」「保证录取」「押题密卷」，医疗医美「当场见效」「零恢复期」，酒类「每天一杯养生」等）。
  - 行业专项规则仅在启用对应行业模式时生效，不改变基础词库的 971 条规则数量；在网页版、扩展与 CLI 中均可选择行业，报告会标注「行业模式」。
- **自定义词库**：
  - 共用解析器 `ADCheckEngine.parseCustomRules`（JS）与 `parse_custom_rules_text` 等（Python）：支持每行 `词条 | 等级 | 改写建议 | 类目` 的竖线文本、带表头 CSV / TSV、JSON 数组或 `{"rules":[...]}`；等级兼容 `high/medium/low` 与 `高/中/低` 等写法；拒绝 lookbehind 正则、非法正则、含换行的改写建议与重复词条，并返回逐条错误信息。
  - 自定义规则自动分配 `custom-001…` ID，标记 `custom: true`，类目缺省为「自定义词库」；**在行业模式下也始终生效**，报告会标注自定义规则数量，来源为空并附带「用户自定义规则，非官方词库」声明。
  - 网页版输入区新增可折叠「自定义词库」面板（应用 / 导入文件 / 示例 / 清空，使用 `localStorage` 仅保存在本机浏览器）；扩展弹窗新增自定义词库面板，并通过 `chrome.tabs.sendMessage` 同步到当前标签页的悬浮球检测；CLI 新增 `--custom-rules FILE`（可重复指定）。
- **批量检测**：
  - 网页版新增「批量检测」区：一次选择最多 50 个文件（单个 ≤ 2MB），汇总文件数、有命中文件数、高风险文件数与命中总数，逐文件「载入编辑」，可下载 Markdown 批量汇总报告。
  - CLI 新增 `--batch PATH_OR_GLOB`（可重复，也支持换行分隔多个路径；支持文件、目录递归与 glob，跳过依赖/构建目录与 `out-dir`）、`--out-dir DIR`、`--extensions LIST` 与 `--format csv`；`--out-dir` 会写入 `summary.md` / `summary.json` / `summary.csv` 与逐文件 `<文件名>.adcheck.md`（相对/绝对路径统一按所有输入文件父目录的公共根取相对路径，目录输入不重复嵌套目录名、子目录层级保留，Windows 不再生成深层盘符目录）。
  - CLI `--file` / 批量读取新增 `.docx`（读取 `word/document.xml` 文本）与 `.xlsx`（读取共享字符串与工作表文本），仍仅使用 Python 标准库；文本文件增加 UTF-8 → GB18030/Big5 的编码回退。
- **GitHub Action（`action.yml`）**：
  - 复合 Action，输入 `paths`（文件/目录/glob，多行）、`format`、`out-dir`、`platform`、`industry`、`custom-rules`、`extensions`、`min-level`、`fail-on`、`write-summary`、`artifact-name`、`python-version`；自动把 Markdown 汇总写入 GitHub Step Summary，并按需上传报告 artifact。
  - 新增 `examples/copy-check.yml` 与 `examples/workflow-dispatch.yml` 示例工作流；`fail-on: high` 时命中高风险会使任务失败，便于 PR 门禁。
- **句子级语境识别（`data/words.json` → `context`）**：对 `absolute`（绝对化用语）类目按所在句子判断语境，在 `exclude` 之后、重叠消解之前剔除三类非广告语境——
  - `narrative`（个人叙述 / 他人转述）：第一人称 + 他人主语 + 说 / 夸 / 称 / 认为 / 觉得 / 评价 / 讲 + 命中词前为「得」或「的 + 至多 3 字」，如「教练说我是他带过学得最快的学员」不再命中 `abs-040 最快`；
  - `experience`（第一人称体验比较）：第一人称 + 见过 / 用过 / 吃过 / 喝过 / 去过 / 看过 / 听过 / 试过 / 遇到 / 认识 / 听说 / 买过 / 住过 / 亲测 / 实测 + 命中词，如「这是我用过最好的面霜」「这家店的服务是我见过最好的，下次还来。」不再命中；
  - `citation`（法规 / 标准 / 禁用词清单引用）：句子含广告法 / 国家标准 / 禁用词等标记，且命中词紧跟「不得 / 禁止 / 禁用」等（8 字内）、引号内或列举词后（12 字内），如「《广告法》第九条规定，广告不得使用“国家级”“最高级”“最佳”等用语」不再命中；
  - `guard`（推荐 / 购买 / 报名 / 这款 / 我们 / 本店 / 快来 / 保证 / 承诺 等营销信号）按命中所在**逗号分句**判断：同分句命中时不剔除（「这款面霜是我用过最好的，敏感肌也能用」「我推荐你用最好的面霜」「我们家用过最好的面霜」仍命中）；营销信号在另一分句时不再阻止剔除（「教练说我是学得最快的，快来报名！」「闺蜜说我的皮肤最好，全靠这款精华」不再命中）；「我敢说这是全网最低价」「我朋友说面霜最好用」「朋友用过最好的面霜」等反例仍命中。
  - `cli/adcheck.py` 与 `src/engine.js` 同步实现（句子按 `。！？!?；;` 与换行切分、分句按 `，,` 切分、按句缓存、`near_before` 仅匹配候选前 32 字）；`tools/build.py` 新增 `validate_context` 校验；新增 [docs/sentence-context.md](docs/sentence-context.md)。
- **`--explain` schema 1.1**：`summary` 新增 `dropped_context`，`dropped[]` 新增 `reason: "context"` 及 `signal` / `signal_label` / `sentence` / `sentence_start` / `sentence_end`；文本输出新增「句子语境」计数与「句子语境·标签」条目；CLI `--explain` 与 v0.5 的行业模式、自定义词库同时可用。
- **误报评测集（`eval/`）**：`eval/negatives.jsonl` 新增 `neg-063`～`neg-068`（法规 / 清单引用、第一人称体验、逗号分句），`eval/positives.jsonl` 新增 `pos-056`～`pos-060` 反例（自称、同分句营销信号、无补语转述、非第一人称、标准引用后转折等），`neg-007` 由已知残余误报转为已修复；`fp_count` 1 → 0、`fp_rate` 0.00%、`recall` 100%，并新增 `tools/eval_fp.py` 与 `tests/test_eval_gate.py` 门禁测试。
- **构建与同步**：`tools/build.py` 新增 `data/industries.json` 校验（版本、数量、类目、专项规则字段、来源、正则与词条去重）与 `/* @adcheck-industries:start */…/* @adcheck-industries:end */` 注入块，同步生成 `extension/industries.js`，并更新 manifest 内容脚本顺序为 `vendor/opencc-js/t2cn.js → engine.js → data.js → platforms.js → industries.js → content.js`；同时保留 `validate_context` 校验。
- **测试与 CI**：Python 测试增至 **112 条**（行业数据校验、行业模式类目过滤、自定义词库竖线/CSV/JSON/错误、批量检测与输出目录、docx/xlsx 读取、Action 文件与版本文档一致性，以及 `--explain`、句子语境与评测集门禁）；Node 测试增至 **33 条**（行业模式、自定义解析、自定义优先级与报告、句子级语境识别）；浏览器冒烟测试扩展到行业模式、自定义词库、批量检测与下载汇总、扩展弹窗自定义词库；CI 扩展为 Ubuntu/Windows × Python 3.9/3.12/3.13 矩阵，并新增行业与批量检测演示。
- **升级计划文档**：新增 [docs/ad-law-checker-upgrade-plan.md](docs/ad-law-checker-upgrade-plan.md)（及 `.docx`）、[docs/explain-schema.md](docs/explain-schema.md)、[docs/eval-report-2026-12-31.md](docs/eval-report-2026-12-31.md) 等设计与评测记录。

### 变更

- 版本升至 `0.5.0`（`data/words.json`、`data/platforms.json`、`data/industries.json`、`package.json`、`package-lock.json`、`extension/manifest.json`、`extension/popup.html` 同步）。
- 扩展弹窗与内容脚本接入行业模式与自定义词库；复制/下载的报告包含行业模式与自定义规则数量。
- CLI `--version` 与 `--list-industries` 展示 9 个行业模式及专项规则数量。
- `abs-180`「绝对」新增 `exclude: 绝对化`，避免「绝对化用语」这一元术语被当作绝对化宣称。
- 文档（README / extension/README / CONTRIBUTING）与 CI 工作流同步更新，CI 演示新增 `--list-industries`、批量检测与 GitHub Action 文件存在性检查。

### 兼容性

- `ADCheckEngine.create(data, platformData, options)` 新增可选 `options.industries` 与 `options.customRules`；`findMatches / findPlatformMatches / findAll` 新增可选 `opts.industry`。未传时行为与 v0.4 一致（完整基础词库，无行业专项规则）。
- Python `Engine` / `Engine.from_file` 新增可选 `industries_data` / `industries_path` / `custom_rules` 参数；`text / json / md` 输出保持兼容，新增字段为向后兼容的附加项。
- 运行时仍无第三方 Python 依赖；网页版与扩展离线自包含，唯一运行时第三方库仍是已内置的 `opencc-js`。

## [0.4.0] - 2026-12-30

### 新增

- **文本归一化（繁简 / 异体 / 全角）**：
  - 引入并内置 `opencc-js@1.4.2`（`MIT AND Apache-2.0`，`t2cn` 精简构建，词组级繁简转换）用于网页版与浏览器扩展；`index.html` 仍为单文件离线自包含（由 `tools/build.py` 内嵌 `/* @adcheck-opencc:start */` 块），扩展在 `extension/vendor/opencc-js/` 保留副本与许可证，并在 `manifest.json` 的内容脚本与 `popup.html` 中先于 `engine.js` 加载。
  - 全角转半角：只转换全角字母、数字与常见符号（`％＋－．／＝＄＆＜＞＠＿` 和全角空格），**保留中文全角标点**（`，。！？：；（）` 等），避免改变正则规则的排除语境（例如房地产「X 分钟直达」规则不会因逗号被转成半角而误吞下一句）。
  - `src/engine.js`：`create(data, platformData, options)` 新增可选第三参数，支持 `options.opencc`、`options.convert`、`options.normalize=false`；命中结构新增 `matchedText`（归一化后的命中文本）与 `normalized: true`（原文与归一化文本不同时），`start / end / text` 仍映射回原文，保证高亮与改写稿基于原文位置；`buildRewrite` 的正则捕获组改用 `matchedText` 展开。
  - 命令行：`cli/adcheck.py` 的 `TextNormalizer` 读取 `data/t2s.json`（由 `tools/gen_t2s.mjs` 从 `vendor/opencc-js/t2cn.js` 逐字生成的 3616 条繁简单字映射）+ 内置全角映射，**不引入任何第三方 Python 包**；新增 `--no-normalize`；JSON 输出新增顶层 `normalization` 与命中级 `normalized_text`。
  - 网页版 / 扩展命中卡片新增「繁简/全角归一化后命中」提示；网页版输入区提示与扩展弹窗同步说明；Markdown / 纯文本报告与 JSON `rewrite` 字段在归一化命中下正确展开捕获组。
- **许可与依赖治理**：
  - 新增 `THIRD_PARTY_NOTICES.md`，列明运行时依赖 `opencc-js`（MIT + Apache-2.0 / opencc-data）与开发依赖 `Playwright`（Apache-2.0）的来源、许可证、仓库文件与分发位置。
  - 新增 `vendor/opencc-js/`（原始 `t2cn.js`、`LICENSE`、`LICENSES/Apache-2.0.txt`、`THIRD_PARTY_LICENSES.md`、`VERSION.txt`）；`extension/vendor/opencc-js/` 由构建脚本同步并纳入校验。
  - 新增开发依赖 `package.json` / `package-lock.json`：`playwright@1.66.1`（仅用于 `tests/browser-smoke.mjs`，不随运行时产物分发，`node_modules/` 已忽略）。
- **构建、测试与 CI**：
  - `tools/build.py` 新增 `/* @adcheck-opencc:start */…/* @adcheck-opencc:end */` 同步块、`data/t2s.json` 结构校验、`vendor/opencc-js/` 文件与许可证校验、扩展内容脚本顺序校验（`vendor/opencc-js/t2cn.js → engine.js → data.js → platforms.js → content.js`）。
  - 新增 `tools/gen_t2s.mjs`（生成 / `--check` 校验 `data/t2s.json`）与 `tests/browser-smoke.mjs`（Playwright 验证网页版繁体/全角命中原始高亮与扩展弹窗加载 opencc；无 Playwright 浏览器时自动回退本机 Edge/Chrome）。
  - Python 测试增至 **49 条**（新增 `NormalizationTest`：繁简/全角、原文位置映射、捕获组改写、平台繁体规则、全角微信号、逗号保留、`--no-normalize`、扩展 vendor 同步）；Node 测试增至 **26 条**（新增 6 条归一化测试）。
  - CI 新增 `node tools/gen_t2s.mjs --check`、`extension/vendor/opencc-js/t2cn.js` 语法检查、Playwright 浏览器冒烟测试与繁体归一化 CLI 演示。

### 变更

- 版本升至 `0.4.0`（`data/words.json`、`data/platforms.json`、`extension/manifest.json` 同步）；规则仍为 **971 条**（广告法 832 + 平台规则 139），未改动词库内容。
- README / 文档不再宣称「零依赖」：改为「网页版与扩展离线自包含、运行时仅内置 1 个第三方库 `opencc-js`；Python 命令行不依赖任何第三方 Python 包」。

### 兼容性

- 未加载 `opencc-js` 的 Node 调用方仍可正常使用引擎（自动只做全角转半角）；传入 `{ normalize: false }` 可完全恢复 v0.3 的原始文本匹配行为。
- Python `Engine.__init__(data, platform_data=None, normalize=True, t2s_path=None)` 与 `Engine.from_file(path, platform_path=None, normalize=True, t2s_path=None)` 新增可选参数，旧调用方式保持兼容；`data/t2s.json` 缺失时自动退化为仅全角归一化。
- 自定义平台规则 / 词库无需改动；若升级 `opencc-js`，需重新运行 `node tools/gen_t2s.mjs` 并同步构建产物。

## [0.3.0] - 2026-12-30

### 新增

- **多平台规则包 `data/platforms.json`**：覆盖 10 个中国主流内容与电商平台——小红书、抖音、微信（公众号/视频号）、微博、哔哩哔哩、知乎、快手、淘宝/天猫、京东、拼多多。
  - 共 **139 条平台规则**（含 17 条正则、139 条改写建议）、**9 个平台类目**（站外导流/私下交易、诱导互动/关注、虚假营销/虚构体验、商业推广未披露、刷量/低质营销、标题党/煽动误导、无资质专业推广、商品信息/交易违规、不良价值观/未成年人保护）、**33 项平台官方来源**（带发布机关、发布日期、URL 与要点）。
  - 电商通用规则 `ec-*` 同时适用于淘宝/天猫、京东、拼多多；全平台通用规则 `all-001`（加微信/vx）适用于全部 10 个平台。
- **共享引擎多平台能力（`src/engine.js`）**：`create(data, platformData)` 支持第二参数；新增 `findPlatformMatches`、`findAll`（合并广告法与平台命中并消解位置重叠，`scope: 'national' | 'platform'`）、`platformsOf`、`platformRulesFor`；`categoryOf / sourcesForRule / sourceById` 兼容平台规则；`buildTextReport / buildMarkdownReport` 支持平台命中表、平台改写稿、平台来源与平台免责声明。
- **网页版**：新增「发布平台」选择条（全部平台 + 10 个平台）、结果范围筛选（全部 / 广告法 / 平台规则）、双范围词库浏览器（广告法词库 832 / 平台规则 139）、平台规则来源区与平台免责声明；命中卡片展示平台标签与「规则依据」；示例文案追加平台话术以演示 19 处合并命中。
- **浏览器扩展**：内容脚本与弹窗均新增平台选择；在支持的平台站点自动识别当前平台（小红书/抖音/微信/微博/B站/知乎/快手/淘宝天猫/京东/拼多多），可手动切换；命中明细区分「法律依据 / 规则依据」，复制报告与 Markdown 下载包含平台规则明细、平台改写稿与平台来源。
- **命令行版**：新增 `--platform`（可重复或逗号分隔，`all` / `none`）、`--no-platform`、`--platform-data PATH`、`--list-platforms`；文本/JSON/Markdown 输出新增平台摘要、平台标注预览、平台命中明细、平台改写稿、平台来源与平台免责声明；`--fail-on` 同时对广告法与平台命中生效；`--version` 显示 `v0.3.0 · 10 个平台`。
- **构建与校验**：`tools/build.py` 新增平台数据校验（版本一致、平台/来源/类目/规则完整性、正则合法性、禁止 lookbehind、rewrite 单行、manifest 内容脚本须包含 `platforms.js`）并同步 `index.html` 与 `extension/platforms.js`。
- **测试与文档**：Python 测试增至 42 条（平台 schema、按平台过滤、电商规则隔离、来源、改写自检、CLI 平台参数与报告），Node 测试增至 20 条（`findPlatformMatches / findAll / platformsOf / buildMarkdownReport` 平台参数等）；更新 README、extension/README、CONTRIBUTING、三张截图与 CI。

### 变更

- 版本升至 `0.3.0`；规则总数 **971 条**（广告法 832 + 平台规则 139），自动替换建议 620 条（481 + 139）。
- 网页版、扩展弹窗和命令行默认检测「全部平台」；可按目标平台筛选，减少其他平台规则的无关提示。
- 编辑/浏览器扩展加载清单 `content_scripts` 增加 `platforms.js`（顺序：`engine.js` → `data.js` → `platforms.js` → `content.js`）。

### 兼容性

- v0.2 国家广告法词库 `data/words.json` 规则结构与匹配结果保持不变，仅 `meta.version` 更新为 `0.3.0`。
- `Engine.from_file(path)` 在 Python CLI 中不再自动推断同目录 `platforms.json`，由调用方显式传入（CLI 默认使用仓库内 `data/platforms.json`）。
- 自定义平台规则文件需包含 `meta / levels / categories / platforms / sources / rules` 结构，且 `meta.version` 与广告法词库一致；没有 `platforms.json` 时引擎仍可仅检测广告法词库。

## [0.2.0] - 2026-12-30

### 新增

- **浏览器扩展（Chrome / Edge，Manifest V3）**：`extension/` 目录
  - 监听网页中的 `textarea`、文本输入框与 `contenteditable` 可编辑区域，输入时本地实时检测；右下角「查」悬浮球显示命中数量，点击展开侧边面板查看命中明细、改写稿并复制报告。
  - 右键菜单「用广告法检测器检查选中文字」，由 `background.js` 转发到页面内面板。
  - 扩展弹窗 `popup.html`：粘贴文案实时检测、建议替换、改写稿、复制报告与下载 Markdown 审稿报告。
  - 不请求网络权限与存储权限；检测完全在本地完成。
- **共享匹配引擎**：新增 `src/engine.js`（UMD），网页版、浏览器扩展与 Node 测试共用同一套匹配 / 改写 / 报告逻辑；由 `tools/build.py` 同步内嵌到 `index.html` 并写入 `extension/engine.js`。
- **证据链**：
  - `meta.sources` 升级为 11 个结构化来源对象（`id / short / name / authority / published / effective / url / note`），新增《广告引证内容执法指南》（2026-06-12）等法源。
  - 11 个类目新增 `source_ids` 与 `exemption` 豁免/边界说明。
  - 网页版命中卡片、词库浏览器、扩展面板与 CLI 均展示来源链接与豁免提示。
- **误报反馈闭环**：
  - 引擎新增 `buildIssueUrl`，命中卡片 / 词条详情 / 扩展面板的「误报反馈」自动预填词条 ID、词条、命中片段与渠道，跳转 GitHub Issue 表单。
  - 新增 `.github/ISSUE_TEMPLATE/false-positive.yml` 与 `new-rule.yml`。
- **改写建议升级**：
  - 481 条规则新增 `rewrite` 建议替换字段；正则规则支持 `$1…$9` 捕获组（如 `sale-042`：原价 X / 现价 Y → `活动价 $1 元（优惠真实、规则清晰）`）。
  - 网页版新增「改写稿（机器建议）」面板，逐段标注已替换与需人工改写，可一键复制。
  - 网页版新增「下载报告 (.md)」，生成含命中明细表、建议替换、改写稿、依据来源与免责声明的 Markdown 审稿报告。
  - CLI 新增 `--rewrite` 开关；`--format json` 增加每条命中的 `rewrite / exemption / sources` 字段与整段改写稿；`--format md` 增加建议替换列、改写稿与依据来源。
- **测试与文档**：
  - 新增 Node 测试 `tests/engine.test.mjs`（12 条）与 Python 测试（共 30 条）。
  - `tools/build.py` 增加结构化来源、类目 `source_ids`、`rewrite` 字段校验与 `extension/` 生成文件同步检查。
  - CI 新增 Node 引擎测试步骤。
  - 更新网页版截图，新增扩展侧边面板截图与弹窗截图、`extension/README.md`。

### 变更

- 词库版本升至 `0.2.0`；`meta.repo` 改为完整仓库地址。
- 网页版内联引擎替换为共享的 `window.ADCheckEngine`；复制报告的文本格式增加规则 ID、建议替换与来源。
- 词库浏览器搜索范围包含替换建议。

### 兼容性

- 词库规则 schema 兼容 v0.1：旧字段 `{id, term, category, level, pattern?, exclude?, advice?, basis?}` 不变，仅新增可选 `rewrite`。
- 自定义词库若不包含结构化 `sources`（对象数组）或 `source_ids`，引擎会安全降级（来源列表为空、仍可检测与改写）。

## [0.1.0] - 2026-12-30

### 新增

- 公开词库 `data/words.json`：832 条规则（24 条正则规则），覆盖 11 个广告风险类目，分为高风险 / 中风险 / 提示三级。
- 单文件网页版 `index.html`：实时高亮、分级筛选、命中卡片（改写建议与法律依据）、词库浏览器、复制纯文本报告。
- 命令行版 `cli/adcheck.py`：纯标准库，支持 `text / json / md` 输出、`--min-level`、`--category`、`--fail-on`、`--list-categories`。
- 构建脚本 `tools/build.py` 与 Python 单元测试（22 条）、GitHub Actions CI。
- 文档：README、CONTRIBUTING、MIT LICENSE。
