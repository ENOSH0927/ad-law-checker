# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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