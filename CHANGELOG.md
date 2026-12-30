# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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