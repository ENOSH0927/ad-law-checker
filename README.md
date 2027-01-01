# 广告法违禁词检测器 · ad-law-checker

> 也常被叫作「极限词雷达」：粘贴文案或在网页输入框里直接输入，本地标出风险词、给出替换建议、自动改写稿与法律依据；除国家广告法词库外，还内置 10 个中国主流内容与电商平台的规则包、9 个行业模式、自定义词库与批量检测，并能自动识别繁体、异体与全角写法。网页版与扩展离线自包含、**文案不上传**。

![rules](https://img.shields.io/badge/规则-971%20条(广告法%20832%20%2B%20平台%20139)-E4572E) ![platforms](https://img.shields.io/badge/平台规则-10%20个平台-2F6B62) ![industries](https://img.shields.io/badge/行业模式-9%20个(%2B49%20条专项)-2F6B62) ![rewrite](https://img.shields.io/badge/自动替换建议-620%20条-2F6B62) ![extension](https://img.shields.io/badge/浏览器扩展-v0.9.0-E4572E) [![action](https://img.shields.io/badge/GitHub-Action-1E1B17)](action.yml) [![deps](https://img.shields.io/badge/运行时依赖-1%20个已内置(opencc--js)-2F6B62)](THIRD_PARTY_NOTICES.md) [![license](https://img.shields.io/badge/license-MIT-1E1B17)](LICENSE)

![页面截图](docs/screenshot.png)

## 这是什么

商家、品牌方、运营、博主每天都要发文案，但「最好」「国家级」「根治」「保本保收益」「保过」这些词很容易踩到《广告法》。市面上的检测工具大多要登录、上传、收费，词库也不公开。

这个项目把四样东西全部放进一个离线仓库里：

- **国家广告法词库**：`data/words.json`，832 条规则（含 24 条正则、481 条自动替换建议），覆盖 11 个常见广告风险类目，每条规则关联结构化法源与类目豁免说明；
- **平台规则包（v0.3.0）**：`data/platforms.json`，覆盖小红书、抖音、微信、微博、哔哩哔哩、知乎、快手、淘宝/天猫、京东、拼多多 10 个平台，139 条平台规则（含 17 条正则、139 条改写建议）、9 个平台类目与 33 项平台官方来源；
- **行业模式（v0.5.0）**：`data/industries.json`，内置教育培训、医疗医美、食品保健、房地产、金融理财、酒类、母婴、招聘、医疗器械 9 个行业，共 49 条行业专项规则；启用后只检测该行业常用类目 + 专项规则；可导入自己的**自定义词库**（竖线行 / CSV / TSV / JSON）；
- **一个网页版**：`index.html`，双击即可用，检测全程在浏览器本地完成，断网也能跑；已内嵌 `opencc-js`（MIT / Apache-2.0）做繁简归一化，仍保持单文件离线自包含；支持平台选择、行业模式、自定义词库、批量检测、广告法/平台命中分开筛选、一键改写稿与 Markdown 审稿报告下载；
- **一个浏览器扩展**：`extension/`（Chrome / Edge，Manifest V3），在任意网页的输入框、文本域、可编辑区域旁实时检测，**自动识别当前所在的平台**（小红书/抖音/微信/微博/B站/知乎/快手/淘宝天猫/京东/拼多多），也可手动切换；同样内置 `opencc-js`，自动识别繁体与全角写法；支持行业模式、弹窗自定义词库（实时同步到当前页悬浮球）、选中文字右键检测和扩展弹窗粘贴检测；
- **一个命令行版**：`cli/adcheck.py`，只用 Python 标准库（不安装任何第三方 Python 包，繁简单字表 `data/t2s.json` 随仓库分发），可接入 CI 做文案体检，支持 `--platform` 选择平台、`--industry` 行业模式、`--custom-rules` 自定义词库、`--batch` 批量检测（目录/glob、`.txt/.md/.docx/.xlsx` 等）、`--out-dir` 输出汇总与逐文件报告、`--rewrite` 附自动改写稿、`--list-platforms` / `--list-industries`。

三端共用同一套匹配引擎（`src/engine.js` / `cli/adcheck.py`）与同一份数据（`data/words.json` + `data/platforms.json` + `data/industries.json`），并默认开启繁简 / 全角归一化。

仓库根目录的 `action.yml` 提供 **GitHub Action**，可在 PR / push 时批量检测文案目录并把汇总写入 Step Summary。

第三方组件、许可证与分发位置见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 功能

- **行业模式 + 自定义词库 + 批量检测（v0.5.0）**：9 个行业模式（常用类目过滤 + 49 条专项规则）；自定义词库支持竖线行 / CSV / TSV / JSON，在网页版、扩展弹窗和 CLI 均可用，行业模式下也始终生效；网页版与 CLI 支持批量检测多个文件并输出汇总报告与逐文件审稿报告；新增 GitHub Action 与 Step Summary。
- **繁简与全角归一化（v0.4.0）**：网页版、扩展与命令行自动把繁体 / 异体字转简体、全角字母数字与常见符号转半角（如「全網最低價」「藥妝」「１００％」「7天見效」都能命中）；高亮仍落在原文上，命中卡片会显示「归一化后命中」，正则改写建议的捕获组也能正确展开；
- **多平台规则检测（v0.3.0）**：内置 10 个平台规则包；网页版顶部可切换平台，结果可分别筛选「广告法 / 平台规则」，命中卡片带平台标签与规则依据，扩展自动识别站点，CLI 用 `--platform` 指定；
- **实时检测**：粘贴或输入文案，立即高亮命中词并分级为 **高风险 / 中风险 / 提示**；
- **改写建议升级**：481 条规则内置「建议替换」，支持正则捕获组（如「原价599今天现价199」→「活动价 199 元（优惠真实、规则清晰）」）；一键生成整段**改写稿**，可复制或下载 **Markdown 审稿报告**；
- **证据链**：每个命中的词条都可点开官方来源链接（法律、规章、国家标准），并给出该类目的**豁免与边界提示**；词库浏览器里同样可查看；
- **误报反馈闭环**：每张命中卡片和词库词条都有「误报反馈」，自动预填词条 ID、词条、命中片段与使用渠道，跳转 GitHub Issue 表单；
- **浏览器扩展**：网页输入框实时检测（右下角「查」悬浮球显示命中数）、侧边面板查看明细/改写稿、右键检查选中文字、弹窗粘贴检测；
- **语境豁免**：内置「最高人民法院」「第一时间」「确保本次」「打包过程」等白名单语境，减少误报；
- **句子级语境识别**：对绝对化用语按所在句子判断语境——他人转述 / 个人叙述（「教练说我是他带过学得最快的学员」）、第一人称体验比较（「这是我用过最好的面霜」）与法规 / 标准 / 禁用词清单引用（「《广告法》规定不得使用“最佳”等用语」）不再误报；营销信号按逗号分句判断（「这款面霜是我用过最好的，敏感肌也能用」仍命中，「教练说我是学得最快的，快来报名！」不再命中）。网页版、扩展、CLI 三端引擎一致，配置与边界见 [docs/sentence-context.md](docs/sentence-context.md)；
- **重叠消解**：同一位置命中多个词条时，优先展示更长、风险更高的那一个（如「全网最低价」不会再拆出「最低价」）；
- **词库浏览器**：网页内可按「广告法词库 / 平台规则」切换，按类目浏览、搜索全部 971 条基础规则（832 条广告法 + 139 条平台规则），点击查看替换建议、依据来源、豁免与边界说明；
- **命令行版**：支持 `text / json / md / csv` 输出、按等级与类目筛选、`--platform` 选择平台、`--industry` 行业模式、`--custom-rules` 自定义词库、`--batch` 批量检测目录/glob、`--fail-on` 退出码、`--rewrite` 改写稿。

## Codex 审稿技能

v0.8.2 对比结果中 remaining 包括同一规则的归一化变体，changed 列出其中发生变化的写法或复核状态。rule_delta 按范围与规则统计次数变化。语义复核由 Codex 对照两稿执行，脚本本身不推断事实等价性。疑问、否定和引语使用有限窗口保护，仍需人工确认。

将 [skills/ad-law-checker](skills/ad-law-checker) 整个目录复制到 Codex 用户技能目录（默认 ~/.codex/skills/），重启 Codex 后可试用下面的指令。

> $ad-law-checker 审查这份推广文案，区分规则命中与需核实的事实，提供修改稿并复检。

也可指定两个文件进行对比，或指定文件夹批量生成 Markdown 报告。检测脚本使用 Python 3.9+ 标准库在本地运行。发送给 Codex 的文案及工具输出受会话的数据设置约束。需要全程离线时请单独使用 CLI 或网页版。

维护时只编辑原始 CLI 和 data 文件，再运行 python tools/build_skill.py 同步技能副本。用 python tools/build_skill.py --check --zip ad-law-checker.zip 生成独立安装包。已安装的技能是版本快照，升级后需重新安装。

CI 在测试通过后提供 Skill、浏览器扩展、单文件网页和 SHA256SUMS。推送 v 开头的版本标签时另外创建 GitHub Release 草稿，由维护者审核发布。

## 规则治理（v0.9.0）

在仓库根目录运行以下命令。历史比较和恢复需要本地 Git 中存在相应提交。

    python tools/rules.py check
    python tools/rules.py audit --as-of 2027-01-01 --days 180
    python tools/rules.py diff 3497003
    python tools/rules.py restore 3497003 ../review-082
    python ../review-082/cli/adcheck.py --version

- check 校验当前规则、来源关联、来源网址格式、日期与 data/rules.lock.json 的四份文件摘要。修改后先审阅 diff HEAD，再执行 python tools/rules.py lock 并提交锁文件。常规 build 和 Skill 同步仍需执行。
- audit 按来源列出受影响规则。生效起日 effective_from 或 effective，截止日 effective_to 当天仍有效。月份精度在当月标为 month_only。空日期不代表过期。规则可单独填写起止日，时间提示不自动禁用规则。来源的 last_verified_at 只在人工查阅原文后填写，默认 180 天提示复核。离线检查不判断网址可达性和法律效力。
- diff 对照指定提交与工作树，按范围和 ID 统计增删，列出字段变化、继承类目、来源和语境配置等。restore 将指定提交的四份 JSON 原样导出到新目录，搭配当前 CLI 进行加载验证，保留 snapshot.json。只恢复词库，不运行旧代码，也不改动当前项目。旧版没有锁文件时以 Git 提交内容为准。

## 快速开始

### 网页版（推荐）

1. 下载或克隆本仓库；
2. 双击打开 `index.html`（不需要服务器、不需要联网、不需要安装任何东西）；
3. 粘贴文案，或点「填入示例」看效果（繁体、异体字或全角写法也会自动识别，例如「全網最低價」「１００％安全」）；
4. 在「发布平台」条选择目标平台（默认全部平台）；在「行业模式」条选择所在行业（默认全部行业）；结果会同时展示广告法命中与平台规则命中，可分别筛选；
5. 展开「自定义词库」可粘贴自己的词条（每行 `词条 | 等级 | 改写建议 | 类目`，或导入 CSV/JSON），仅保存在本机浏览器；
6. 检测后可查看「改写稿（机器建议）」、复制报告或下载 Markdown 审稿报告（含广告法与平台规则两套明细、改写稿与来源）；
7. 「批量检测」区可一次选择多个文件，查看逐文件汇总、下载 Markdown 批量报告，点击「载入编辑」把某个文件载入到检测区。

> 想把网页版放到网上：在 GitHub 仓库的 Settings → Pages 中选择 `main` 分支的根目录部署，之后访问 `https://<你的用户名>.github.io/ad-law-checker/` 即可。也可以直接打开带参数的分享链接 `index.html?demo=1` 自动演示。

### 浏览器扩展（Chrome / Edge）

![扩展侧边面板](docs/extension.png)

1. 下载或克隆本仓库，找到 `extension/` 目录；
2. Chrome 打开 `chrome://extensions/`（Edge 打开 `edge://extensions/`），开启右上角「开发者模式」；
3. 点击「加载已解压的扩展程序」，选择 `extension/` 目录；
4. 首次安装或更新后，刷新需要检测的网页。

| 方式 | 操作 | 适用场景 |
| --- | --- | --- |
| 悬浮球实时检测 | 在任意网页的输入框 / 文本域 / 可编辑区域输入文案，右下角「查」悬浮球实时显示命中数量；点击展开侧边面板 | 公众号后台、电商后台、表单、在线文档等编辑场景 |
| 平台自动识别 | 在小红书、抖音、微信公众平台/视频号、微博、B站、知乎、快手、淘宝/天猫、京东、拼多多页面自动启用对应平台规则；面板顶部可手动切换为其他平台或全部平台 | 发布前按平台自查 |
| 行业模式 / 自定义词库 | 面板顶部选择行业模式（常用类目 + 行业专项规则）；扩展弹窗展开「自定义词库」可粘贴/应用词条，并会同步到当前标签页的悬浮球检测 | 按行业细分自查、品牌内部禁用词 |
| 右键选中检测 | 选中一段文字 → 右键 →「用广告法检测器检查选中文字」 | 检查已发布的商品详情、文章段落 |
| 扩展弹窗 | 点击工具栏扩展图标 → 粘贴文案 → 选择平台 / 行业模式，可复制报告、下载 Markdown 审稿报告 | 临时粘贴检测、离线自查 |

![扩展弹窗](docs/popup.png)

> 扩展只申请 `contextMenus` 权限并在页面注入本地检测脚本，不请求网络权限、不请求存储权限，文案不会离开浏览器。详见 [extension/README.md](extension/README.md)。

### 命令行版

只需要 Python 3.9+（Windows / macOS / Linux 均可），**不依赖任何第三方 Python 包**。默认开启繁体与全角归一化；繁简单字表 `data/t2s.json` 由 `opencc-js` 生成并随仓库分发，全角转半角由脚本内置映射完成，不需要 `pip install`。

```bash
# 直接检测一段文案
python cli/adcheck.py "这款面霜全网最好用，7天见效！"

# 繁体 + 全角同样识别（命中位置和高亮保留原文）
python cli/adcheck.py "這款藥妝級配方，7天見效，全網最低價，１００％安全！" --rewrite

# 从文件或标准输入读取
python cli/adcheck.py --file 文案.txt
type 文案.txt | python cli/adcheck.py          # cmd 管道，UTF-8 / GBK 文件均可
# PowerShell 推荐直接 python cli/adcheck.py --file 文案.txt；要用管道先执行
# $OutputEncoding = [System.Text.UTF8Encoding]::new()（PowerShell 5.1 默认管道编码是 ASCII，中文会在传入前变成 ?）

# 附自动改写稿（机器建议，需人工复核）
python cli/adcheck.py --file 文案.txt --rewrite

# JSON 输出（含建议替换、来源、改写稿，方便接入其他工具）
python cli/adcheck.py --file 文案.txt --format json

# 只看高风险，只查「化妆品与美妆」「医疗健康」两类
python cli/adcheck.py --file 文案.txt --min-level high --category beauty --category medical

# 生成 Markdown 审稿报告（命中明细 + 建议替换 + 改写稿 + 依据来源）
python cli/adcheck.py --file 文案.txt --format md

# 按平台检测：只查小红书规则（默认检测全部 10 个平台）
python cli/adcheck.py "姐妹们看我主页，加我微信领福利" --platform xiaohongshu --no-color

# 只查淘宝/天猫 + 京东，或关闭平台规则只查广告法
python cli/adcheck.py --file 文案.txt --platform taobao,jd
python cli/adcheck.py --file 文案.txt --no-platform

# 查看已内置的平台及各自规则数
python cli/adcheck.py --list-platforms

# 行业模式：只查教育培训常用类目 + 教育培训专项规则（如「包上名校」「押题密卷」）
python cli/adcheck.py "包上名校，押题密卷，保分承诺！" --industry education --no-color
python cli/adcheck.py --list-industries

# 自定义词库（竖线行 / CSV / TSV / JSON）
python cli/adcheck.py "自家特供，全网第一" --custom-rules brand-rules.txt --format json

# 批量检测目录：写入 out-dir（summary.md / summary.json / summary.csv + 逐文件 .adcheck.md）
python cli/adcheck.py --batch copy/ --industry education --custom-rules brand-rules.txt --out-dir adcheck-report --format md

# 批量检测支持 glob 与多种文件（.txt/.md/.docx/.xlsx/.html/.srt/.vtt 等）
python cli/adcheck.py --batch "marketing/**/*.md" --format csv --out-dir adcheck-report --fail-on high

# CI 用法：只要命中高风险就返回退出码 1（广告法与平台规则同时生效）
python cli/adcheck.py --file 文案.txt --fail-on high
```

更多参数：

| 参数 | 说明 |
| --- | --- |
| `--format text\|json\|md\|csv` | 输出格式，默认 `text`（批量模式支持 CSV 汇总） |
| `--rewrite` | 在文本输出末尾附自动改写稿（`json` / `md` 始终包含） |
| `--explain` | 附加诊断解释：列出候选命中、被 `exclude` 语境豁免、被句子语境剔除与被重叠消解的规则（仅 `text` / `json` 可用，不支持 `--format md`；诊断视图，不构成法律结论） |
| `--min-level low\|medium\|high` | 只检测不低于该等级的规则，默认 `low` |
| `--category ID` | 只检测指定类目，可重复指定（可选广告法类目或平台类目）；用 `--list-categories` 查看全部 ID |
| `--industry ID` | 启用行业模式：只检测该行业常用类目 + 行业专项规则；用 `--list-industries` 查看全部 ID |
| `--custom-rules FILE` | 导入自定义词库（JSON / CSV / TSV / 每行一条），可重复指定；自定义规则始终生效 |
| `--batch PATH_OR_GLOB` | 批量检测文件、目录或 glob 模式，可重复或换行分隔多个路径 |
| `--out-dir DIR` | 批量模式输出目录：`summary.md` / `summary.json` / `summary.csv` 与逐文件 `.adcheck.md` |
| `--extensions LIST` | 批量模式扫描的扩展名（逗号分隔，默认包含 `txt,md,csv,json,html,srt,vtt,docx,xlsx` 等） |
| `--platform ID` | 只检测指定平台规则，可重复或逗号分隔（如 `--platform xiaohongshu,taobao`）；`all` 全部平台（默认），`none` 同 `--no-platform` |
| `--no-platform` | 关闭平台规则，只检测广告法词库 |
| `--no-normalize` | 关闭繁简与全角归一化，按原始文本严格匹配（适合排查误报或对比结果） |
| `--platform-data PATH` | 使用自定义平台规则文件，默认 `data/platforms.json` |
| `--list-platforms` | 列出全部内置平台 ID、名称与规则数 |
| `--list-industries` | 列出全部行业模式 ID、类目数、专项规则数与说明 |
| `--fail-on high\|medium\|low\|never` | 命中达到该等级及以上时返回退出码 1（广告法与平台命中均计入），默认 `never` |
| `--no-color` | 关闭终端颜色（也可用环境变量 `NO_COLOR`） |
| `--data PATH` | 使用自定义广告法词库文件 |
| `--list-categories` / `--version` | 列出类目 / 显示版本 |

退出码：`0` 正常，`1` 触发 `--fail-on`，`2` 参数或输入错误（含 `--file` 不存在或不可读），`3` 词库读取失败。

## 输入编码、文件读取与 CI（2026-12-31 变更）

> 本节对应的改动已随 v0.5.0 发布（其中 2026-12-31 的输入编码与 CI 改动先并入基线，v0.5.0 再叠加行业模式、自定义词库、批量检测与句子级语境识别）。逐项明细见 [docs/change-notes-2026-12-31.md](docs/change-notes-2026-12-31.md)。

### 变更摘要

- **输入按字节解码**：管道 stdin 与 `--file` 不再依赖 `sys.stdin` 的默认编码（中文 Windows 为 cp936），改为读取原始字节后按 UTF-16（带 BOM）→ UTF-8（含 BOM）→ GB18030 顺序解码；`cmd` 管道与 `--file` 读 UTF-8 / GBK / UTF-16 文本均可正常检测。
- **`--file` 错误明确化**：路径不存在、传入目录或无权限时，stderr 输出 `✗ 找不到输入文件：<路径>` 或 `✗ 无法读取输入文件：<路径>（<原因>）`，退出码 `2`，不再抛出 traceback。
- **PowerShell 5.1 管道提示**：Windows PowerShell 5.1 默认会在管道中把中文替换成 `?`（见下文「原因」），Python 进程无法还原；检测到疑似被替换的输入时向 stderr 给出操作提示，不再静默漏检。
- **CI 矩阵**：`ubuntu-latest` / `windows-latest` × Python `3.9` / `3.12` / `3.13`；浏览器冒烟测试仅在 `ubuntu-latest` 运行；新增 `workflow_dispatch` 便于手动触发。
- **测试**：Python 单元测试 49 → 59 条（stdin / 文件编码 8 条 + `--file` 错误 2 条）。

### 原因

- Python 在 Windows 管道下的 `sys.stdin` 按控制台代码页（中文系统为 cp936/GBK）解码，遇到 UTF-8 字节会乱码并静默漏检；`--file` 固定按 `utf-8-sig` 读取，GBK（记事本 ANSI）或 UTF-16（记事本 Unicode）文件直接报 `UnicodeDecodeError` 并以 traceback 退出。
- `--file` 读取失败未被捕获，抛出 traceback 且退出码为 1，与「1 仅表示触发 `--fail-on`、2 表示参数或输入错误」的约定冲突。
- CI 只在 `ubuntu-latest` + Python 3.12 运行，与 README 声明支持的 Python 3.9+ 及主要使用场景 Windows 不一致。
- **PowerShell 5.1 的管道限制**：Windows PowerShell 5.1（`powershell.exe`，区别于 PowerShell 7 的 `pwsh`）的 `$OutputEncoding` 默认为 ASCII（本机实测 `us-ascii`；PowerShell 7 默认 UTF-8）。执行 `'文案' | python cli/adcheck.py` 时，PowerShell 先按 ASCII 把字符串编码为字节再写入 Python 的 stdin，所有中文与全角字符在进入 Python 之前就变成 `?`（例如 `??????7???`），信息已丢失、无法还原，表现为退出码 0 但「未发现命中词条」。触发条件仅限 PowerShell 5.1 中经管道传入含非 ASCII 字符的文案（包括 `Get-Content 文案.txt | python ...`）；命令行参数 `python cli/adcheck.py "文案"`、`--file`、PowerShell 7、`cmd` 的 `type` 管道与 Linux/macOS 不受影响。

### 使用影响

| 场景 | 改动前 | 改动后 | 建议 |
| --- | --- | --- | --- |
| `cmd`：`type utf8.txt \| python cli/adcheck.py` | 乱码、0 命中 | 正常命中 | — |
| `cmd`：`type ansi.txt \| python cli/adcheck.py`（GBK 文件） | 碰巧可用 | 仍正常 | — |
| PowerShell 5.1：`Get-Content 文案.txt \| python cli/adcheck.py`（未设置 `$OutputEncoding`） | 静默漏检 | 仍无法还原，但 stderr 出现含 `--file` 与 `$OutputEncoding` 的提示 | 改用 `--file 文案.txt`，或先执行 `$OutputEncoding = [System.Text.UTF8Encoding]::new()` |
| PowerShell 5.1 / 7：设置 `$OutputEncoding` 后管道 | 乱码（5.1） | 正常命中 | — |
| `--file` 读取 GBK / UTF-16 文件 | `UnicodeDecodeError` | 正常命中 | — |
| `--file` 路径不存在 / 传入目录 / 无权限 | traceback，退出码 1 | 一行 `✗ …` 到 stderr，退出码 2，stdout 为空 | 按提示检查路径 |
| Linux / macOS 管道与 `--file` UTF-8 | 正常 | 不变 | — |
| `sys.stdin` 不可用（如 `pythonw`） | `AttributeError` | 视为无输入，打印用法并返回 2 | — |

### 验证要点

自动化（本地，任一平台）：

| 步骤 | 预期结果 |
| --- | --- |
| `python -m unittest discover -s tests -v` | 全部通过（当次为 59 条，当前全量 96 条） |
| `python tools/build.py --check` | 校验通过，生成文件已同步 |
| `node --test tests/engine.test.mjs` | 29 条全部通过 |
| `node tools/gen_t2s.mjs --check` | `data/t2s.json` 已同步 |

手工场景（示例文案「这款面霜全网最好用，7天见效」，配合 `--no-platform` 只验证广告法词库，应命中「最好」与「7天见效」共 2 处高风险）：

| 验证场景 | 验证步骤 | 预期结果 |
| --- | --- | --- |
| cmd 管道 UTF-8 文件 | 把示例文案以 UTF-8 保存为 `文案.txt`，执行 `type 文案.txt \| python cli\adcheck.py --no-color --no-platform` | 输出 `共 2 处 · 高风险 2`，命中「最好」与「7天见效」，无乱码 |
| cmd 管道 GBK 文件 | 同一文案以 ANSI/GBK 保存，执行上一条命令 | 结果同上 |
| `--file` 多编码 | `python cli\adcheck.py --file 文案.txt --no-color --no-platform`（UTF-8 / GBK / UTF-16 各一份） | 三种编码结果均为 `共 2 处 · 高风险 2`，无 `UnicodeDecodeError` |
| `--file -` | `type 文案.txt \| python cli\adcheck.py --file - --no-color --no-platform` | 结果与 `--file 文案.txt` 一致 |
| PowerShell 5.1 推荐用法 | `python cli\adcheck.py --file 文案.txt --no-color --no-platform` | `共 2 处 · 高风险 2`，无乱码 |
| PowerShell 5.1 正确管道 | 先执行 `$OutputEncoding = [System.Text.UTF8Encoding]::new()`，再 `'这款面霜全网最好用，7天见效' \| python cli\adcheck.py --format json --no-platform` | JSON 的 `matches` 含 `abs-001`（最好）与 `claim-052`（7天见效） |
| PowerShell 5.1 默认管道 | 不设置 `$OutputEncoding`，直接 `'这款面霜全网最好用，7天见效' \| python cli\adcheck.py --no-color --no-platform` | 输入已被替换成 `?`，仍无命中，但 stderr 出现含 `--file` 与 `$OutputEncoding` 的提示 |
| `--file` 路径不存在 | `python cli\adcheck.py --file 不存在的文案.txt` | 退出码 2；stderr `✗ 找不到输入文件：不存在的文案.txt`；无 traceback |
| `--file` 传入目录 | `python cli\adcheck.py --file .` | 退出码 2；stderr `✗ 无法读取输入文件：.（<系统原因>）`；无 traceback |
| 退出码回归 | `python cli\adcheck.py "这款面霜全网最好用，7天见效" --no-color --no-platform --fail-on high`；再对无命中文案执行一次 | 前者退出码 1，后者 0 |

> 查看退出码：PowerShell 用 `$LASTEXITCODE`，cmd 用 `echo %errorlevel%`，bash 用 `echo $?`。  
> CI：`push` / `pull_request` 会触发 6 个 job（Ubuntu × 3.9/3.12/3.13 运行浏览器冒烟测试；Windows × 3.9/3.12/3.13 跳过浏览器步骤）；也可在 Actions 页用 `Run workflow`（`workflow_dispatch`）手动触发。其中 Python 3.9 的 Ubuntu 任务使用 `ubuntu-24.04`：`ubuntu-latest` 已指向 Ubuntu 26.04，`actions/python-versions` 没有该镜像的 3.9 构建（实测 `setup-python` 报 `version '3.9' ... not found for Ubuntu 26.04`）。提交信息含 `[skip ci]` 时不自动运行 CI。

## 诊断与质量保障：`--explain` 与误报评测集（2026-12-31 新增）

> 对应升级计划中的两项 P0（[docs/ad-law-checker-upgrade-plan.md](docs/ad-law-checker-upgrade-plan.md)）；实测结果见 [docs/eval-report-2026-12-31.md](docs/eval-report-2026-12-31.md)，计划文档 Word 版见 [docs/ad-law-checker-upgrade-plan.docx](docs/ad-law-checker-upgrade-plan.docx)。

### `--explain`（诊断视图）

```bash
python cli/adcheck.py "最高人民法院发布指导意见，全网最低价" --explain --no-platform --no-color
python cli/adcheck.py "最高人民法院发布指导意见，全网最低价" --explain --format json --no-platform
```

- 输出候选总数、保留、语境豁免（`exclude`）、句子语境、重叠消解与过滤跳过（等级 / 类目 / 平台）计数，并列出保留与被排除 / 消解的规则、位置、上下文与 `winner`；`dropped` 明细最多 200 条（超出 `summary.truncated=true`）。
- 不改匹配结果与默认输出；`--format json` 时在顶层增加 `explain` 对象（`schema_version: "1.1"`），字段定义见 [docs/explain-schema.md](docs/explain-schema.md)。
- `--format md --explain` 不支持，返回退出码 `2`；`--fail-on` 语义不变。仅命令行（Python 引擎）实现，JS 引擎与网页版 / 扩展不在本期范围。

### 误报评测集（`eval/`）

```bash
python tools/eval_fp.py                     # 输出指标、FP/FN 明细与门禁结果（通过 0 / 未通过 1）
python tools/eval_fp.py --format json       # 机器可读结果
python tools/eval_fp.py --update-baseline   # 更新 eval/baseline.json（需在 PR 说明原因）
```

- v0.8.0 增加 eval/review.jsonl 的 336 条回归样本，总计 564 条。Python 测试会启动 Node，按广告法与平台两个范围比较命中、位置、可信度与改写，并补测 9 个行业。
- 原有语料：`eval/positives.jsonl`（111 条，覆盖 11 个广告法类目、12 条正则规则、10 个平台 + 全平台通用）、`eval/negatives.jsonl`（93 条）、`eval/edge_cases.jsonl`（24 条：`exclude` 豁免、平台差异、繁简 / 全角、`--no-normalize` 对照），字段与标注规范见 [eval/README.md](eval/README.md)。
- 指标：`fp_count / fp_rate / fn_count / recall / fp_by_rule`；门禁为「不劣于基线」（`fp_count ≤ baseline.fp_count` 且 `recall ≥ baseline.recall`），随 `tests/test_eval_gate.py` 在 `unittest discover` 中自动运行。
- 当前结果：修复 5 条误报（`abs-078` 封神、`med-001` 治愈、`med-053` 灭菌、`med-065` 无痛、`abs-186` 100% 材质标注）后 `fp_count` 6 → 1；句子级语境识别再消除残余的 `neg-007`（`abs-040` 最快），并新增 `neg-063`～`neg-068`（法规 / 清单引用、第一人称体验、逗号分句）与反例正样本 `pos-056`～`pos-060` 防止过度剔除。当前 `fp_count` 0、`fp_rate` 0.00%、`recall` 100%。

## 繁简与全角归一化（v0.4.0）

很多违规词会写成繁体、异体或全角来绕过检查，例如「全網最低價」「國家級」「１００％」「7天見效」。v0.4.0 起，三端默认先做归一化再匹配：

| 端 | 繁体 / 异体 → 简体 | 全角 → 半角 | 实现位置 |
| --- | --- | --- | --- |
| 网页版 | `opencc-js`（`t2cn` 精简包，含词组级转换，已内嵌） | 内置映射 | `index.html` 内嵌 `vendor/opencc-js/t2cn.js` |
| 浏览器扩展 | 同上（`extension/vendor/opencc-js/t2cn.js`） | 内置映射 | `manifest.json` / `popup.html` 在 `engine.js` 前加载 |
| 命令行 | `data/t2s.json` 逐字表 + 全角映射（纯标准库） | 内置映射 | `cli/adcheck.py` 的 `TextNormalizer` |

- **归一化只用于扫描，结果仍落在原文上**：`start / end / text` 始终指向原文（高亮显示「全網最低價」而不是替换成简体）；命中卡片会附带一行「归一化后命中：全网最低价」，JSON 中对应 `normalized_text` 字段；改写稿优先用归一化后的命中文本展开正则捕获组（如「原價５９９，今天現價１９９」→「活动价 199 元（优惠真实、规则清晰）」）。
- **只转全角字母、数字与常见符号**（如 `０-９`、`Ａ-Ｚ`、`ａ-ｚ`、`％`、`＋`、`－`、`．`、`／`、`＝`、`＠`、`＿` 和全角空格），**保留中文全角标点**（`，。！？：；（）` 等），避免把「距地铁站步行5分钟，20分钟…」里的逗号改成半角后改变正则排除语境。
- **可关闭**：CLI 使用 `--no-normalize` 关闭；引擎 API 使用 `ADCheckEngine.create(data, platformData, { normalize: false })` 或 `Engine(data, platformData, normalize=False)`；未加载 `opencc-js` 时网页引擎仍会做全角转半角。
- **混合写法（v0.8.0）**：支持「全 网 Z D J」「全网蕞底价」「全網·蕞低亻介」「quan wang zui di jia」等收录组合。拼音不做自动推断。
- **改写保护（v0.7.1）**：命中可信度与风险等级分开。明确词条与正则为 high，汉字别名为 medium，含字母的别名为 low。后两类保留原文，CLI JSON 的 review_required 为 true，仍参与风险统计。可信度是规则分类，不是概率。
- **规避写法（v0.8.0）**：33 条规则内置 129 个字面别名，例如「全网醉低价」「全网最亻氐价」「QWZDJ」均按「全网最低价」提示。支持大小写和全角字母。英文缩写会检查标识符边界，三个字母的独立缩写（如 ZDJ）还要求同一分句前或后 12 个字符内出现「本品」「抢购」「下单」等营销信号。型号与日常用语仍可能误报，请复核后再改写。只匹配收录的组合，不做任意同音推断。
- **边界**：v0.6.0 起，默认对至少两个汉字的纯汉字词条补查间隔写法。例如「全 網·最_低-價」命中「全网最低价」，高亮和改写覆盖原文中的间隔。汉字词条及收录别名中的汉字、英文字母间可有 1 至 3 个普通空格、全角空格、不换行空格、`·`、`*`、`_`、`-` 或零宽字符（U+200B–200D、U+2060、U+FEFF）。不跨换行、逗号或句号，不拼接正则规则。普通分词也可能触发提示，请结合原文复核。CLI 用 `--no-normalize` 可关闭全部归一化。纯零宽字符自 v0.7.0 起不限长度。`opencc-js` 的许可证与分发说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 平台规则包（v0.3.0）

国家广告法解决的是「全国通用底线」，但各内容平台和电商平台还有更细、更严的社区规范与交易规则：例如小红书禁止「看我主页」「评论区扣1」，抖音/微信禁止站外导流与诱导互动，淘宝/天猫、京东、拼多多对「好评返现」「会员到手价」「虚构商品」等有专门规定。

`data/platforms.json` 收录了 **10 个平台、139 条平台规则、17 条正则、139 条改写建议、9 个平台类目、33 项官方来源**：

| 平台 | ID | 分组 | 规则数 | 官方来源数 | 典型场景 |
| --- | --- | --- | ---: | ---: | --- |
| 小红书 | `xiaohongshu` | 内容社区 | 19 | 5 | 笔记、评论、直播、买手带货 |
| 抖音 | `douyin` | 内容社区 | 16 | 5 | 短视频、直播、商品分享、抖店 |
| 微信（公众号/视频号） | `wechat` | 内容社区 | 17 | 4 | 公众号文章、视频号、朋友圈外链 |
| 微博 | `weibo` | 内容社区 | 15 | 4 | 微博正文、评论、热搜话题、头条文章 |
| 哔哩哔哩 | `bilibili` | 内容社区 | 16 | 3 | 视频、专栏、动态、直播、评论 |
| 知乎 | `zhihu` | 内容社区 | 13 | 1 | 回答、文章、想法、视频、机构号 |
| 快手 | `kuaishou` | 内容社区 | 13 | 4 | 短视频、直播、快手小店 |
| 淘宝/天猫 | `taobao` | 电商平台 | 27 | 3 | 商品标题、主图、详情页、店铺营销 |
| 京东 | `jd` | 电商平台 | 28 | 2 | 商品标题、卖点、详情页、店铺 |
| 拼多多 | `pdd` | 电商平台 | 28 | 2 | 商品标题、主图、详情页、SKU |

> 按平台统计的规则数包含「电商通用规则」（`ec-*`，同时挂在淘宝/天猫、京东、拼多多）与「全平台通用规则」（`all-001` 加微信/vx，挂全部 10 个平台），因此各平台相加大于 139 条。

9 个平台类目：站外导流/私下交易、诱导互动/关注、虚假营销/虚构体验、商业推广未披露、刷量/低质营销、标题党/煽动误导、无资质专业推广、商品信息/交易违规、不良价值观/未成年人保护。

- **检测范围**：网页版默认「全部平台」，即任一平台规则命中都会提示；选择具体平台后只检测该平台与全平台通用规则。扩展在支持的站点会自动识别平台，面板顶部可手动切换。CLI 用 `--platform` 指定，默认全部平台。
- **非一概而论**：同一句话在不同平台结论可能不同（如「会员到手价」只在淘宝/天猫规则中，京东与拼多多不命中），选择实际发布平台可显著降低无关提示。
- **规则会更新**：平台规则变动频繁，具体处置以平台最新公示及个案审核为准。平台来源清单在网页版「平台规则来源」区与 `data/platforms.json` 的 `sources` 中可查看。

## 行业模式与自定义词库（v0.5.0）

行业模式用于减少无关类目干扰、补齐行业高频风险话术：启用后只检测该行业常用基础类目，并追加该行业的专项规则；不选行业时仍扫描完整基础词库（971 条）。行业专项规则仅作自查提示，请结合资质与最新规定复核。

| 行业 | ID | 启用基础类目数 | 专项规则数 | 典型专项词条 |
| --- | --- | ---: | ---: | --- |
| 教育培训 | `education` | 5 | 5 | 包上名校、保证录取、押题密卷、保分承诺 |
| 医疗医美 | `medical-beauty` | 6 | 5 | 当场见效、零恢复期、永久定型、一针永久 |
| 食品保健 | `food-health` | 6 | 4 | 溶栓、清理血管、修复胰岛、防癌抗癌 |
| 房地产 | `realestate` | 5 | 5 | 内部认购指标、买房包入学、一铺养三代、开盘必涨 |
| 金融理财 | `finance` | 5 | 4 | 保证本金、年化收益保底、零风险高收益、保本高收益 |
| 酒类 | `alcohol` | 6 | 6 | 感情深一口闷、喝酒解压、每天一杯养生、酒量靠练 |
| 母婴 | `maternal` | 7 | 6 | 替代母乳、最接近母乳、宝宝更聪明、增强宝宝免疫力 |
| 招聘 | `recruitment` | 5 | 7 | 保证录用、内部直招名额、交押金即可上岗、零门槛拿高薪 |
| 医疗器械 | `medical-device` | 5 | 7 | 替代药物、无需就医、在家治病、一机治百病 |

**自定义词库**格式（网页版/扩展弹窗直接粘贴，CLI 用 `--custom-rules FILE`）：

```text
# 以 # 开头的行会忽略；每行一条：词条 | 等级 | 改写建议 | 类目（均可选填部分）
全网第一 | high | 深受用户喜爱 | absolute
自家特供 | medium | 正规渠道产品
```

也支持带表头的 CSV/TSV（`term,level,rewrite,category,advice,basis`，中英文列名兼容）、JSON 数组或 `{"rules":[...]}`。等级可写 `high/medium/low` 或 `高/中/低`；不写类目时归入「自定义词库」。解析器会拒绝 lookbehind 正则、非法正则、换行改写与重复词条，并在界面/CLI 中给出具体错误。自定义规则**始终生效**（包括启用行业模式时），仅保存在本机浏览器或你指定的文件，不会上传。

## 批量检测与输出（v0.5.0）

- **网页版**：在「批量检测」区一次选择最多 50 个文件（单个 ≤ 2MB），浏览器本地逐个检测并汇总文件数、有命中文件数、高风险文件数、总命中数；支持逐文件「载入编辑」与下载 Markdown 汇总报告。
- **命令行**：`--batch` 接受文件、目录（递归）或 glob，`--extensions` 过滤扩展名，自动跳过 `node_modules/.git` 等依赖目录与 `--out-dir` 自身；`--out-dir` 生成 `summary.md`、`summary.json`、`summary.csv` 以及每个输入文件对应的 `<文件名>.adcheck.md`（保留子目录层级；相对/绝对路径统一按所有输入文件父目录的公共根取相对路径，目录输入不会重复嵌套目录名）。`--file` 与批量读取支持 `.txt/.md/.csv/.json/.html/.srt/.vtt` 以及纯标准库解析的 `.docx`（读取正文文本）与 `.xlsx`（读取共享字符串与工作表文本）。

## GitHub Action 集成（v0.5.0）

仓库根目录的 [`action.yml`](action.yml) 提供复合 Action，任何仓库都可以直接引用；示例工作流见 [`examples/copy-check.yml`](examples/copy-check.yml) 与 [`examples/workflow-dispatch.yml`](examples/workflow-dispatch.yml)。

```yaml
name: 文案合规体检
on: [push, pull_request]
permissions:
  contents: read
jobs:
  adcheck:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: 广告法违禁词检测（教育行业模式）
        uses: ENOSH0927/ad-law-checker@main
        with:
          paths: |
            copy
            marketing
          format: md
          out-dir: adcheck-report
          platform: all
          industry: education
          custom-rules: brand-rules.txt
          fail-on: high
          write-summary: true
          artifact-name: adcheck-report
```

| 输入 | 默认 | 说明 |
| --- | --- | --- |
| `paths` | 必填 | 待检测文件、目录或 glob；多个路径用换行分隔，目录会递归扫描 |
| `format` | `md` | 输出到日志的汇总格式：`text / md / json / csv` |
| `out-dir` | `adcheck-report` | 报告输出目录（summary.* 与逐文件 `.adcheck.md`）；留空不写文件 |
| `platform` | `all` | `all` / `none` 或逗号分隔的平台 ID |
| `industry` | 空 | 行业模式 ID（如 `education`、`medical-beauty`）；留空用完整基础词库 |
| `custom-rules` | 空 | 自定义词库文件路径，多个路径用换行分隔 |
| `extensions` | 空 | 批量扫描的扩展名（逗号分隔、不带点）；留空使用默认列表 |
| `min-level` | `low` | 仅检测不低于该等级的规则：`low / medium / high` |
| `fail-on` | `high` | 存在达到该等级及以上的命中时使任务失败：`high / medium / low / never` |
| `write-summary` | `true` | 是否把 Markdown 汇总写入 GitHub Step Summary |
| `artifact-name` | `adcheck-report` | 上传的报告 artifact 名称（`out-dir` 非空时上传）；留空不上传 |
| `python-version` | `3.12` | 运行脚本使用的 Python 版本 |

> Action 运行的是仓库内同一份 `cli/adcheck.py`（纯标准库），不需要额外安装依赖；报告与文案仅在 Runner 本地处理，不上传到第三方服务。

## 词库

当前版本 **v0.9.0**（更新于 2027-01-01），共 **971 条基础规则**：广告法词库 **832 条** + 平台规则 **139 条**；另有 **9 个行业模式、49 条行业专项规则**（仅在对应行业模式下启用，不计入基础 971 条）。广告法词库中 **24 条正则规则**（覆盖「X 天见效」「原价 X 现价 Y」「X 分钟直达」等生成式变体）、**481 条带自动替换建议**；平台规则中 **17 条正则**、**139 条带改写建议**。v0.5.0 未改动基础规则条数，新增行业模式、自定义词库、批量检测与 GitHub Action。

| 类目 | 规则数 | 正则 | 替换建议 | 典型示例 |
| --- | ---: | ---: | ---: | --- |
| 绝对化用语 | 188 | 3 | 49 | 最好、国家级、全网最低价、唯一、100% |
| 权威背书与特供 | 64 | 2 | 64 | 特供、国宴专用、央视上榜、驰名商标、官方指定 |
| 医疗健康 | 134 | 4 | 40 | 根治、无副作用、抗癌、降三高、增强免疫力 |
| 化妆品与美妆 | 85 | 4 | 38 | 药妆、医学护肤品、快速美白、零致敏、纯天然 |
| 食品与标签 | 23 | 0 | 23 | 零添加、减肥、解酒、0蔗糖、野生 |
| 金融理财 | 79 | 2 | 51 | 保本、稳赚不赔、零风险、年化收益 X%、日赚 X |
| 教育培训 | 97 | 2 | 55 | 保过、包就业、精准押题、保上 985、提分 X 分 |
| 促销与价格 | 43 | 2 | 43 | 最后一天、亏本清仓、原价 X 现价 Y、仅剩 X 件 |
| 效果承诺与夸大宣传 | 52 | 2 | 52 | 立竿见影、永久有效、X 天见效、黑科技、FDA 认证 |
| 房地产广告 | 33 | 3 | 33 | 升值、学区房、零首付、X 分钟直达、买一层送一层 |
| 迷信与不良导向 | 34 | 0 | 33 | 开光、转运、风水、化太岁、辟邪 |
| **合计** | **832** | **24** | **481** | 高风险 579 / 中风险 241 / 提示 12 |

> 改写稿由规则内置替换建议自动拼接而成，属于**机器建议**：可能不通顺或改变原意，请务必人工复核语义与事实依据后再使用。

### 三个风险等级

| 等级 | 含义 | 建议动作 |
| --- | --- | --- |
| **高风险** | 涉嫌违反现行法律法规的明确禁止性规定 | 删除或改写 |
| **中风险** | 需结合商品或服务类别、资质与证据判断 | 复核后使用 |
| **提示** | 容易引发误解或争议的表述 | 补充依据或谨慎使用 |

> 等级是编辑判断，不是官方结论。具体是否违法，由市场监管部门结合商品类别、证据与语境认定。

### 语境豁免（`exclude` 字段）

部分词条容易误伤正常表达，因此带语境白名单。例如：

- `最高` → 不命中「最高人民法院」「最高人民检察院」「最高学历」「气温最高」；
- `第一` → 不命中「第一时间」「第一步」「第一人民医院」「第一中学」等；
- `保本` → 不命中「确保本次」「投保本」「医保本」；
- `包过` → 不命中「打包过程」「红包过期」；
- `必买 / 必涨 / 必赚` → 不命中「不必买」「未必涨」。

每个类目在词库中另有 `exemption` 字段，写明该类目的豁免情形与边界（如绝对化用语的六类豁免、化妆品的注册备案要求），会在网页词库浏览器、扩展面板与数据中展示。

如果你发现新的误报，欢迎用命中卡片上的「误报反馈」提交 Issue，或按 [CONTRIBUTING.md](CONTRIBUTING.md) 提交 PR 补充 `exclude` 正则。

### 句子级语境识别（`context` 字段）

`exclude` 只能看命中前后约 10 个字符，处理不了「整句都不是广告」的情况。`data/words.json` 的 `context` 配置在 `exclude` 之后、重叠消解之前做一层句子级判断，先匹配 local 的明确否定、禁用词引用、诊疗资料归档与非替代性声明，再对绝对化用语匹配以下 signals。前者按规则 ID 和相邻语境判断，后者使用分句营销信号保护。

| 信号 | 判定条件（须同时满足） | 示例（不再命中） |
| --- | --- | --- |
| `narrative` 个人叙述 / 他人转述 | 句子含第一人称「我 / 俺 / 本人」；含他人主语 + 说 / 夸 / 称 / 认为 / 觉得 / 评价 / 讲；命中词前是「得」或「的 + 至多 3 字」 | 「教练说我是他带过学得最快的学员。」 |
| `experience` 第一人称体验比较 | 句子含第一人称「我 / 俺 / 本人」；命中词前是「我 + 至多 4 字 + 见过 / 用过 / 吃过 / 喝过 / 去过 / 看过 / 听过 / 试过 / 遇到 / 认识 / 听说 / 买过 / 住过 / 亲测 / 实测 + 至多 4 字」 | 「这是我用过最好的面霜」「这家店的服务是我见过最好的，下次还来。」 |
| `citation` 法规 / 标准 / 禁用词清单引用 | 句子含广告法 / 国家标准 / 禁用词等标记；命中词紧跟「不得 / 禁止 / 禁用」等（8 字内）、引号内，或「清单 / 包括 / 例如」等列举词（12 字内） | 「《广告法》第九条规定，广告不得使用“国家级”“最高级”“最佳”等用语。」 |

- **防误剔（guard，按逗号分句判断）**：命中词所在分句（按中英文逗号切分）出现营销信号（推荐 / 购买 / 报名 / 这款 / 我们 / 本店 / 快来 / 保证 / 承诺 等）时不剔除，所以「这款面霜是我用过最好的，敏感肌也能用」「我推荐你用最好的面霜」「我们家用过最好的面霜」仍会命中；营销信号在**另一分句**时不再阻止剔除，所以「教练说我是学得最快的，快来报名！」「闺蜜说我的皮肤最好，全靠这款精华」不再命中。
- **明确不剔除**：「我敢说这是全网最低价」（自称，无体验动词）、「我朋友说面霜最好用」（转述但命中词前无「得 / 的」补语）、「朋友用过最好的面霜」（非第一人称）、提及标准但仍是宣称（「本产品符合国家标准，是行业最好的选择」）。
- **实现**：句子按 `。！？!?；;` 与换行切分，分句按 `，,` 切分（句级标记看整句，guard 与位置条件看分句）；Python（`cli/adcheck.py`）与 JS（`src/engine.js`）实现同一套逻辑；`--explain` 的 `summary.dropped_context` 与 `reason=context` 可查看被剔除的规则、信号与整句。配置结构与扩展方式见 [docs/sentence-context.md](docs/sentence-context.md)。
- 另外，`abs-180`「绝对」新增 `exclude: 绝对化`，避免「绝对化用语」这一元术语被当作绝对化宣称。

## 数据来源与法律依据

每条广告法规则通过类目的 `source_ids` 关联到 `meta.sources` 中的结构化来源（含发布机关、发布日期、施行/实施日期、官方链接与要点说明）。当前共 **11 项**（广告法）；平台规则另有 **33 项**平台官方来源，见 `data/platforms.json` 的 `sources`，每条平台规则通过 `source_ids` 引用：

- [《中华人民共和国广告法》（2021 年修正）](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2023/art_5474cf75173c45d6a0379730fb4e8d97.html) —— 全国人大常委会，2021-04-29；第九条（绝对化用语、国家机关名义、迷信等）、第十六至十八条（医疗、药品、器械、保健食品）、第二十四条（教育培训）、第二十五条（投资理财）、第二十六条（房地产）、第二十八条（虚假广告）等。
- [《广告绝对化用语执法指南》](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html) —— 市场监管总局，2023-03-20；绝对化用语的认定标准，以及第五条、第六条列举的豁免情形（自我比较、客观时空顺序、可证明的销量数据等）。
- [《广告引证内容执法指南》](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2026/art_8962fc1e4eb44a87b93d265af43b6940.html) —— 市场监管总局，2026-06-12；引证内容应真实、准确、合法并如实表明出处，广告主承担举证责任；对「大字吸睛、小字免责」等情形作出细化规定。
- [《化妆品标签管理办法》（国家药监局公告 2021 年第 77 号）](https://www.gov.cn/gongbao/content/2021/content_5631831.htm) —— 国家药监局，2021-05-31 发布，2022-05-01 施行；第十九条禁止标注与宣称的情形（医疗术语、绝对化用语、迷信内容等）。
- [《化妆品监督管理条例》（国务院令第 727 号）](https://www.gov.cn/gongbao/content/2020/content_5525087.htm) —— 国务院，2020-06-16 公布，2021-01-01 施行；第三十七条禁止明示或暗示医疗作用，功效宣称应有充分科学依据。
- [《化妆品通用标签》强制性国家标准](http://news.cnr.cn/native/gd/20261229/t20261229_527919144.shtml) —— 2026-12-29 发布，2029 年 1 月实施；明确禁止「药妆」「快速美白」「零致敏」「修复激素脸」「食品级」等标注（据官方媒体通报，标准全文及标准号以正式文本为准）。
- [《药品、医疗器械、保健食品、特殊医学用途配方食品广告审查管理暂行办法》（市场监管总局令第 21 号）](https://www.gov.cn/gongbao/content/2020/content_5488918.htm) —— 2019-12-24 公布，2020-03-01 施行；「三品一械」广告未经审查不得发布并应标注批准文号，不得含有功效、安全性断言或保证。
- [GB 7718-2025《食品安全国家标准 预包装食品标签通则》](http://jckspj.customs.gov.cn/spj/attachDir/2026/03/GB%207718-2025%20%E9%A3%9F%E5%93%81%E5%AE%89%E5%85%A8%E5%9B%BD%E5%AE%B6%E6%A0%87%E5%87%86%20%E9%A2%84%E5%8C%85%E8%A3%85%E9%A3%9F%E5%93%81%E6%A0%87%E7%AD%BE%E9%80%9A%E5%88%99.pdf) —— 国家卫健委、市场监管总局，2025-03-16 发布，2027-03-16 实施；对「零添加」「不添加」等声称作出限制。
- [《明码标价和禁止价格欺诈规定》（市场监管总局令第 56 号）](https://www.gov.cn/gongbao/content/2022/content_5699926.htm) —— 2022-04-14 公布，2022-07-01 施行；规范原价、划线价等被比较价格。
- [《房地产广告发布规定》（2021 年修改）](https://www.gov.cn/zhengce/2021-04/22/content_5723680.htm) —— 市场监管总局，2021-04-22；不得承诺升值或投资回报，不得以到达参照物的时间表示位置等。
- [《中华人民共和国商标法》（2019 年修正）](https://sbj.cnipa.gov.cn/sbj/zcwj/202106/t20210609_6488.html) —— 全国人大常委会，2019-04-23 修正，2019-11-01 施行；第十四条：驰名商标不得用于广告宣传等商业活动。

> 词库为人工整理的**风险提示**，并非对法条的逐字转述；个案判断请以现行有效的法律法规原文、监管部门口径和执业律师意见为准。

## 免责声明

**本工具仅作广告文案自查参考，不构成法律意见，也不能替代市场监管部门的认定或执业律师的意见。** 词库为开源社区整理，可能存在遗漏、滞后或误报；是否违法需结合商品或服务类别、资质、证据与具体语境判断。自动改写稿由机器按词表拼接，不保证语义通顺或合法。因使用本工具产生的任何后果，由使用者自行承担。

**平台规则部分**：依据各平台公开的社区规范、电商规则与治理公告整理，平台规则会持续调整，具体处置以平台最新公示及个案审核为准；本工具仅作文案自查参考，不构成法律意见。

## 参与贡献

非常欢迎补充词条、修正误报或新增类目！请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，Issue 模板在 `.github/ISSUE_TEMPLATE/`（误报反馈 / 新词条建议）。

本地开发与校验：

```bash
python tools/build.py                        # 校验词库并同步 index.html 与 extension/（含内嵌 opencc-js、vendor 副本、industries.js 与许可证）
python tools/build.py --check                # 只校验 + 检查同步（CI 用）
node tools/gen_t2s.mjs --check               # 检查 data/t2s.json 与 opencc-js 生成结果是否同步（CI 用）
python -m unittest discover -s tests -v      # 运行 112 个 Python 单元测试（含 --explain、句子语境、评测集门禁与 v0.5 行业/自定义/批量）
python tools/eval_fp.py                      # 运行误报评测集（指标 / FP 明细 / 门禁）
node --test tests/engine.test.mjs            # 运行 33 个 Node 引擎测试
npm ci && npm run test:browser               # 浏览器冒烟测试（Playwright 仅开发依赖，需先 npx playwright install chromium 或本机 Edge/Chrome）
```

> 修改 `data/words.json`、`data/platforms.json`、`data/industries.json`、`src/engine.js` 后必须运行 `python tools/build.py`，它会同步 `index.html`、`extension/engine.js`、`extension/data.js`、`extension/platforms.js`、`extension/industries.js`、`extension/vendor/opencc-js/` 并校验 `extension/manifest.json` 版本号、内容脚本顺序与许可证文件齐全。升级 `vendor/opencc-js/` 后需运行 `node tools/gen_t2s.mjs` 重新生成 `data/t2s.json`。

## 更新日志

见 [CHANGELOG.md](CHANGELOG.md)。

- **v0.5.0**：行业模式（9 个行业、49 条专项规则）、自定义词库（竖线行 / CSV / TSV / JSON，网页版 + 扩展弹窗 + CLI，始终生效）、批量检测（网页版多文件汇总 + CLI `--batch/--out-dir/--extensions/--format csv` + docx/xlsx 读取）、GitHub Action（`action.yml` + Step Summary + artifact）、扩展自定义词库同步到当前标签页；句子级语境识别（`data/context`）按句剔除他人转述 / 个人叙述、第一人称体验比较与法规 / 清单引用中的绝对化用语，营销信号 guard 按逗号分句防误剔；`--explain` 升至 schema 1.1（`dropped_context` / `reason=context`）；评测集 `fp_count` 1 → 0、`recall` 100%；`abs-180` 补充 `exclude: 绝对化`。
- **v0.4.0**：文本归一化——引入并内置 `opencc-js`（MIT / Apache-2.0）做繁体、异体字转简体，配套全角字母数字/符号转半角（保留中文全角标点）；网页版、扩展、CLI 三端统一；命中位置映射回原文，改写捕获组按归一化文本展开；新增 `THIRD_PARTY_NOTICES.md`、`data/t2s.json`、`tools/gen_t2s.mjs`、`--no-normalize` 与 Playwright 浏览器冒烟测试。
- **v0.3.0**：多平台规则包（10 个平台、139 条平台规则、33 项平台来源）；网页版/扩展/CLI 平台选择与平台报告；扩展站点自动识别。
- **v0.2.0**：浏览器扩展；结构化证据链与误报反馈闭环；481 条替换建议、自动改写稿、Markdown 审稿报告。
- **v0.1.0**：832 条词库、网页版、命令行版与 CI。

## 路线图

- [x] 浏览器扩展版（Chrome / Edge，网页输入框悬浮球实时检测 + 右键选中检测 + 弹窗）
- [x] 证据链与误报反馈闭环（结构化来源、类目豁免、GitHub Issue 预填）
- [x] 改写建议升级（替换建议、一键改写稿、Markdown 审稿报告）
- [x] 多平台规则包（小红书、抖音、微信、微博、B站、知乎、快手、淘宝/天猫、京东、拼多多）
- [x] 繁体、异体、全角/半角归一化（`opencc-js` + 全角映射，v0.4.0）
- [x] 支持导入自定义词库 / 行业模式（只显示相关类目，v0.5.0）
- [x] 批量检测多个文件 / 目录，输出汇总报告（v0.5.0）
- [x] GitHub Action 发布前文案检查（v0.5.0）
- [x] 汉字词条间隔符号与零宽字符检测（v0.6.0）
- [x] 指定谐音、拆字和拼音缩写识别（v0.7.0）
- [ ] 词库版本化与逐条规则变更记录
- [x] 更多类目：酒类、母婴、招聘、医疗器械（v0.5.0 行业专项规则）

## 许可

[MIT](LICENSE) © 2026 ad-law-checker contributors

本项目内置第三方组件与开发依赖的许可证与分发位置见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)：运行时依赖 `opencc-js`（`MIT AND Apache-2.0`，已内置于 `index.html` 与 `extension/vendor/opencc-js/`）；开发期依赖 `Playwright`（`Apache-2.0`，不随运行时产物分发）。