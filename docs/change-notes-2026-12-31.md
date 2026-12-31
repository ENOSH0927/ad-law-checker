# 变更说明：Windows 输入编码修复、`--file` 错误处理与 CI 矩阵扩展

- 日期：2026-12-31
- 适用版本：v0.4.0 之上（**未改版本号**，`data/words.json`、`data/platforms.json`、`manifest.json` 仍为 `0.4.0`；发布时再并入 `CHANGELOG.md`）
- 涉及文件：`cli/adcheck.py`、`tests/test_adcheck.py`、`.github/workflows/ci.yml`、`README.md`、`docs/change-notes-2026-12-31.md`
- 变更性质：仅命令行输入/错误处理与 CI，不涉及匹配引擎、词库、网页版、扩展与构建脚本

## 1. 背景

| 现象（改造前实测） | 根因 |
| --- | --- |
| `cmd` 下 `type utf8.txt \| python cli/adcheck.py`：输出乱码、exit 0 且 0 命中（静默漏检） | `sys.stdin` 默认按控制台代码页（中文 Windows 为 cp936/GBK）解码，UTF-8 字节被错误解码 |
| PowerShell 5.1 设置 `$OutputEncoding=UTF8` 后管道：乱码、0 命中 | 同上 |
| PowerShell 5.1 默认管道：输入变成 `??????7???`，静默 0 命中 | PowerShell 5.1 默认 `$OutputEncoding` 为 ASCII，中文在进入 Python 前已被替换成 `?`，进程内无法还原 |
| `--file` 读取 GBK（记事本 ANSI）或 UTF-16（记事本 Unicode）文件：`UnicodeDecodeError` traceback，exit 1 | `--file` 固定按 `utf-8-sig` 读取 |
| `--file` 路径不存在：`FileNotFoundError` traceback，exit 1 | `read_text()` 未捕获读取错误；且 exit 1 与「1 仅表示触发 `--fail-on`、2 表示参数/输入错误」的约定冲突 |
| `--file` 传入目录（Linux `IsADirectoryError` / Windows `PermissionError`）：traceback，exit 1 | 同上，未覆盖其它 `OSError` |
| `sys.stdin is None`（如 `pythonw`、无标准输入的环境）：`AttributeError` | `read_text()` 直接调用 `sys.stdin.isatty()` |
| CI 只在 `ubuntu-latest` + Python 3.12 运行 | README 声明支持 Python 3.9+，且主要使用场景在 Windows，均无覆盖 |

### 1.1 PowerShell 5.1 管道限制详解

**背景**

- Windows 上并存两个 PowerShell：系统自带的 **Windows PowerShell 5.1**（`powershell.exe`）与跨平台的 **PowerShell 7+**（`pwsh`）。二者的管道编码默认值不同。
- PowerShell 把字符串写给**原生进程**（如 `python.exe`）的标准输入时，使用 `$OutputEncoding` 指定的编码：
  - Windows PowerShell 5.1：默认是 `System.Text.ASCIIEncoding`（本机实测 `$OutputEncoding.WebName = us-ascii`，`$PSVersionTable.PSVersion = 5.1.26100.10248`，控制台 `[Console]::OutputEncoding = gb2312`）；
  - PowerShell 7+：默认改为无 BOM 的 UTF-8。
- 注意 `$OutputEncoding`（写入子进程 stdin 的编码）与 `[Console]::OutputEncoding`（读取原生进程 stdout 的编码）是两个独立设置；仅调整后者不能解决本问题。

**具体表现**

- 执行 `'这款面霜全网最好用，7天见效' | python cli/adcheck.py --no-color` 时，CLI 接收到的 stdin 内容不是原文，而是 `??????7???`。
- 因为输入里已没有任何可命中的词条，CLI 正常退出（退出码 0）并输出「未发现命中词条」——是**静默漏检**，而非报错。
- 退出码、输出格式、检测逻辑均无异常，用户很容易误以为文案已通过自查。

**触发条件**

- 使用 Windows PowerShell 5.1（`powershell.exe`），且满足以下两点：
  1. 通过管道（`|`）把字符串或 `Get-Content` 等命令的输出传给 `python`（包括 `Get-Content 文案.txt | python cli/adcheck.py`）；
  2. 文案含非 ASCII 字符（中文、全角标点等），且当前会话未修改 `$OutputEncoding`。
- 纯 ASCII 文案不触发（ASCII 编码可无损表示）。
- **不触发**的场景：命令行参数 `python cli/adcheck.py "文案"`（argv 以 Unicode 传递，不经 `$OutputEncoding`）；`python cli/adcheck.py --file 文案.txt`（文件由 Python 直接读取）；PowerShell 7（默认 UTF-8）；`cmd` 的 `type 文案.txt | python ...`（cmd 透传文件原始字节）；Git Bash / Linux / macOS 管道。

**影响范围**

- 受影响：在 PowerShell 5.1 中经管道向 CLI 传入含中文文案的所有用法（原 README 第 84 行推荐的 `Get-Content 文案.txt | python cli/adcheck.py` 正属此列）；`--file -` 从 stdin 读取时同样受影响（输入已在进程外损坏）。
- 不受影响：`--file PATH`、位置参数文案、网页版 `index.html`、浏览器扩展、Node 引擎、CI 中使用位置参数的演示步骤。
- 危害等级：不崩溃、不报错、退出码正常，但结论错误（漏检），属于「静默失败」。

**本次改动如何应对**

Python 进程收到的是字面上的 `?` 字节，原始字符信息已不可逆丢失，因此无法在 CLI 内部「修好」这类输入；改动从三方面处理：

1. **消除其余管道编码问题，让能正常工作的管道真正可用**：`_read_stdin_text()` 直接读 `sys.stdin.buffer` 并按 UTF-16（带 BOM）→ UTF-8（含 BOM）→ GB18030 解码，不再受 `sys.stdin` 默认代码页影响。用户在 PowerShell 5.1 中执行一次 `$OutputEncoding = [System.Text.UTF8Encoding]::new()` 后的管道（以及 PowerShell 7、cmd、Git Bash、Linux/macOS 管道）都能正确检测。
2. **把 PowerShell 5.1 默认管道从「静默漏检」变为「可识别并给出指引」**：新增 `_warn_if_ascii_mangled()`——当输入含连续 `??` 且不含任何 CJK 字符（`\u4e00`–`\u9fff`）时向 stderr 输出提示，说明原因并给出两条可执行路径：改用 `python cli/adcheck.py --file 文案.txt`，或先执行 `$OutputEncoding = [System.Text.UTF8Encoding]::new()`。提示只写 stderr，不改变 stdout、退出码与检测结果，不干扰脚本/CI 解析。
3. **给出不受该限制影响的推荐入口**：README 的 Windows 示例改为 `--file` 优先（顺带修复 `--file` 对 GBK / UTF-16 文件的解码，以及路径不存在/目录/无权限时的清晰报错与退出码 2），并在 PowerShell 管道用法旁注明需先设置 `$OutputEncoding`。
4. **CI 增加 `windows-latest` × Python 3.9 / 3.12 / 3.13**，防止 Windows 输入编码相关回归。

**该启发式的边界与局限**

- 若文案本身不含中文、却恰好含连续 `??`（极少见），会多打印一次提示，不影响结果与退出码。
- 若文案在 PowerShell 5.1 中已被替换成单个交错的 `?`（如 `a?b?c`），不满足 `??` 条件，不会提示，仍会静默漏检；此时需依赖 `--file` 或设置 `$OutputEncoding`。
- 提示仅在 stdin 来源（管道或 `--file -`）生效，不影响 `--file PATH` 与位置参数。

## 2. 变更内容

### 2.1 输入解码（`cli/adcheck.py`）

- 新增 `_decode_text(raw: bytes) -> str`：按 **UTF-16（带 BOM）→ `utf-8-sig` → `gb18030`** 顺序解码，均失败时 `utf-8` + `errors="replace"` 兜底。不再依赖随控制台代码页变化的 `sys.stdin` 默认编码。
- 新增 `_read_stdin_text() -> str`：优先读 `sys.stdin.buffer` 的原始字节交给 `_decode_text()`；没有 `.buffer` 的文本流（如测试中的 `StringIO`）退回 `sys.stdin.read()`；`OSError`/`ValueError` 返回空串。
- 新增 `_warn_if_ascii_mangled(text) -> str`：当输入含 `??` 且不含任何 CJK 字符（`\u4e00`–`\u9fff`）时，向 **stderr** 打印一行提示，引导改用 `--file` 或先执行 `$OutputEncoding = [System.Text.UTF8Encoding]::new()`。不改变 stdout、退出码与检测逻辑。
- `read_text()`：
  - `--file -` 与管道 stdin → `_read_stdin_text()` + `_warn_if_ascii_mangled()`；
  - `--file PATH` → `_read_input_file()`（见 2.2）；
  - `sys.stdin is None` 或 `isatty()` 为真 → 视为无输入（`""`），由 `main()` 打印 usage 并返回 2。

### 2.2 `--file` 错误处理（`cli/adcheck.py`）

- 新增 `InputFileError(Exception)`：仅在 `read_text()` 与 `main()` 之间传递输入文件错误。
- 新增 `_read_input_file(path_str) -> str`：
  - `FileNotFoundError` → `InputFileError("找不到输入文件：{path}")`；
  - 其它 `OSError`（目录、无权限等，覆盖 Windows 对目录抛 `PermissionError` 的差异）→ `InputFileError("无法读取输入文件：{path}（{strerror}）")`；
  - 读取成功后交给 `_decode_text()` 解码。
- `main()` 中读取输入改为：

  ```python
  try:
      text = read_text(args)
  except InputFileError as exc:
      print(f"✗ {exc}", file=sys.stderr)
      return 2
  ```

  效果：stdout 为空、stderr 一行 `✗ …`、退出码 **2**（归入既有「参数或输入错误」），不再出现 traceback，也不会打印 usage 或进入检测。
- 退出码表不变：`0` 正常、`1` 触发 `--fail-on`、`2` 参数或输入错误（含 `--file` 不存在/不可读、无输入）、`3` 词库读取失败。

### 2.3 CI 矩阵（`.github/workflows/ci.yml`）

- 新增矩阵（`fail-fast: false`，互不影响）：

  | 维度 | 取值 |
  | --- | --- |
  | `os` | `ubuntu-latest`、`windows-latest`（Python 3.9 的 Ubuntu 任务改用 `ubuntu-24.04`，见下） |
  | `python-version` | `3.9`、`3.12`、`3.13` |

  共 6 个 job；`python-version` 保留原有 `3.12`。2027-01-01 实测发现 `ubuntu-latest` 已指向 Ubuntu 26.04，`actions/setup-python` 报 `The version '3.9' with architecture 'x64' was not found for Ubuntu 26.04`，因此用 `exclude` 去掉 `ubuntu-latest + 3.9`，再用 `include` 增加 `ubuntu-24.04 + 3.9`；浏览器冒烟测试条件同步改为 `startsWith(matrix.os, 'ubuntu')`，Ubuntu 的 3 个 Python 版本仍全部运行。
- job 级环境变量 `PYTHONIOENCODING: utf-8`：Windows runner 的管道默认代码页不是 UTF-8，避免 `tools/build.py --check` 等步骤输出中文时编码失败。
- `检查 JavaScript 语法`、`演示命令行检测` 两步显式 `shell: bash`（Windows runner 通过自带的 Git Bash 执行原 bash 循环与多行命令）。
- `安装浏览器冒烟测试依赖`、`运行浏览器冒烟测试` 两步加 `if: startsWith(matrix.os, 'ubuntu')`：`npx playwright install --with-deps` 依赖 apt/sudo，Windows 不可用；浏览器冒烟测试在 Ubuntu 的 3 个 Python 版本上运行。
- 触发条件新增 `workflow_dispatch`（Actions 页可手动 Run workflow，便于 `[skip ci]` 之后重新验证），原有 `push` / `pull_request` 保留；Node 22、`build.py --check`、`gen_t2s.mjs --check`、Python/Node 单元测试步骤保持不变。

### 2.4 测试（`tests/test_adcheck.py`）

新增两个测试类，共 10 条（49 → **59** 条）：

- `StdinEncodingTest`（8 条）：`run_cli()` 通过 `mock.patch.object(adcheck.sys, "stdin", …)` 注入带 `.buffer` 的 `TextIOWrapper(BytesIO(…))` 或 `StringIO`，走真实 `adcheck.main()`。
- `InputFileErrorTest`（2 条）：真实调用 `adcheck.main()` 并分别捕获 stdout/stderr。

### 2.5 文档（`README.md`）

- 「从文件或标准输入读取」示例：`type 文案.txt | python cli/adcheck.py` 注明为 cmd 管道（UTF-8 / GBK 文件均可）；补充 PowerShell 推荐用 `--file`，要用管道需先设置 `$OutputEncoding`（PowerShell 5.1 默认管道编码为 ASCII）。
- 新增「输入编码、文件读取与 CI（2026-12-31 变更）」章节：变更摘要、原因（含 PowerShell 5.1 管道限制说明）、使用影响对照表、验证要点（自动化步骤 + 手工验证场景 / 步骤 / 预期结果表，含退出码检查方式与 CI 触发说明）。
- 本地开发小节测试数由 49 更新为 59。
- 新增本文件 `docs/change-notes-2026-12-31.md`。

## 3. 影响范围

### 3.1 用户可见行为

| 场景 | 变化 |
| --- | --- |
| `cmd` 管道 UTF-8 / GBK 文本 | 均能正确检测（原先 UTF-8 乱码漏检；GBK 因碰巧按 cp936 解码可用） |
| Linux / macOS 管道、`--file` UTF-8（含 BOM） | 结果不变 |
| `--file` GBK / UTF-16 文本 | 新增可用（原先 `UnicodeDecodeError`） |
| `--file` 路径不存在 | exit 1 + traceback → **exit 2 + `✗ 找不到输入文件：<路径>`**（stderr），stdout 为空 |
| `--file` 传目录 / 无权限 | exit 1 + traceback → **exit 2 + `✗ 无法读取输入文件：<路径>（<系统原因>）`** |
| PowerShell 5.1 + `$OutputEncoding=UTF8` | 乱码 → 正常命中 |
| PowerShell 5.1 默认管道 | 仍无法还原（输入在进程外已损坏），但 stderr 会给出 `--file` / `$OutputEncoding` 提示，不再静默 |
| `sys.stdin is None` | `AttributeError` → 等同无输入，打印 usage 并返回 2 |

### 3.2 未改变

- 匹配引擎（`src/engine.js`、`Engine` 类）、词库与平台规则数据、30 类输出格式（text/json/md）、`--fail-on`、`--min-level`、`--category`、`--platform`、`--no-normalize` 等参数行为。
- `--data` / `--platform-data` 的读取方式与错误提示（消失的 `--platform-data` 仍被静默忽略，见第 5 节）。
- `index.html`、`extension/`、`tools/build.py`、`data/t2s.json`、`package.json` 与所有生成文件（`python tools/build.py --check` 结果不变）。
- 版本号、`CHANGELOG.md`。

### 3.3 兼容性与成本

- 无新增第三方依赖，仅用标准库 `pathlib` 与字节解码。
- Python 3.9+：改动文件已用 `ast.parse(..., feature_version=(3, 9))` 检查语法；无 3.10+ 运行时语法/API；CI 新增 3.9 与 3.13 覆盖。
- 外部调用方若直接 `import adcheck` 并调用 `read_text()`：正常输入返回值不变；仅新增「读取失败抛 `InputFileError`」这一错误语义（原先抛 `FileNotFoundError`/`OSError`）。
- 性能：读取方式由文本流读改为一次读全部字节再解码，与原先同量级；20k 字输入无感知差异。
- CI：由 1 个 job 变为 6 个（Ubuntu 3 个含 Playwright 浏览器冒烟，Windows 3 个不跑浏览器步骤）。

## 4. 验证要点

### 4.1 自动化

| 命令 | 预期 |
| --- | --- |
| `git apply --check fix-windows-stdin.patch` | 在干净 v0.4.0 工作区通过，无冲突 |
| `python -m unittest discover -s tests -v` | `Ran 59 tests` … `OK`（原 49 条全部保留 + 新增 10 条） |
| 新增 10 条测试跑在**旧版** `cli/adcheck.py` 上 | `FAILED (failures=2, errors=7)`；仅 `test_stdin_text_stream_without_buffer` 通过（它是 `StringIO` 兼容护栏，预期旧代码也通过） |
| `python tools/build.py --check` | `✓ 校验通过，index.html 与 extension 生成文件均已同步` |
| `node --test tests/engine.test.mjs` | 26 条全部通过（未受影响） |
| `node tools/gen_t2s.mjs --check` | `✓ data/t2s.json 已同步` |
| YAML 解析 `.github/workflows/ci.yml` | `matrix={os:[ubuntu-latest, windows-latest], python-version:[3.9, 3.12, 3.13]}`，Playwright 两步带 `if: matrix.os == 'ubuntu-latest'` |

新增 10 条的覆盖点：

| 测试 | 覆盖场景 / 断言 |
| --- | --- |
| `test_stdin_utf8_bytes_under_cp936_locale` | `TextIOWrapper(cp936)` 包 UTF-8 字节 → 命中 `abs-001`（最好）、`claim-052`（7天见效） |
| `test_file_dash_reads_stdin_bytes` | `--file -` 经同一解码器读取 stdin → 命中并显示「共 1 处」 |
| `test_stdin_gbk_bytes_fallback` | UTF-8 流中为 GBK 字节 → 回退 GB18030 后命中 |
| `test_stdin_utf8_bom_is_stripped` | 带 UTF-8 BOM 的输入 → 输出无 `\ufeff` 且命中 |
| `test_stdin_text_stream_without_buffer` | 无 `.buffer` 的 `StringIO` → 退回 `read()` 仍可用 |
| `test_stdin_none_behaves_like_no_input` | `sys.stdin=None` → 返回 2 并输出 usage，不抛 `AttributeError` |
| `test_powershell_ascii_mangled_stdin_warns` | 输入 `??????7???` → exit 0、stdout「未发现」、stderr 含 `$OutputEncoding` 与 `--file` |
| `test_file_gbk_utf16_utf8_encodings` | `--file` 分别读 GBK / UTF-16 / UTF-8-BOM 临时文件 → 均命中 |
| `test_missing_file_reports_clear_error` | 不存在的路径 → exit 2、stdout 为空、stderr 以 `✗ 找不到输入文件：` 开头且含路径、无 `Traceback` |
| `test_directory_as_file_is_rejected` | `--file <目录>` → exit 2、stdout 为空、stderr 以 `✗ 无法读取输入文件：` 开头且含路径、无 `Traceback` |

### 4.2 手工冒烟（本机已执行）

| 命令 | 结果 |
| --- | --- |
| `python cli/adcheck.py --file <不存在的路径>` | exit 2；stderr：`✗ 找不到输入文件：C:\…\不存在的文案.txt`；无 traceback |
| `python cli/adcheck.py --file <目录>` | exit 2；stderr：`✗ 无法读取输入文件：C:\…\adcl（Permission denied）`；无 traceback |
| `python cli/adcheck.py --file gbk_sample.txt --no-color --no-platform` | exit 0；`共 2 处 · 高风险 2`（GBK 文件可用） |
| `printf '全网最低价' \| python cli/adcheck.py --file - --no-color --no-platform` | exit 0；输出命中「全网最低价」 |
| 模拟 cp936 子进程（`PYTHONUTF8=0`，子进程 `sys.stdin.encoding=gbk`）传 UTF-8 字节 | 旧代码 0 命中 → 新代码命中 `abs-001` + `claim-052`；传 GBK 字节新旧均命中 |
| PowerShell 5.1：`$OutputEncoding = [System.Text.UTF8Encoding]::new()` 后管道输入 | 旧代码乱码 0 命中 → 新代码命中 `abs-001` + `claim-052` |
| PowerShell 5.1：默认管道输入 | 仍为 `??????7???`；stderr 出现 `$OutputEncoding` / `--file` 提示 |

### 4.3 合并前需在 GitHub Actions 上确认

本地无法运行 GitHub 托管 runner，且本次提交使用 `[skip ci]` 暂不触发 CI。本机实测环境：Windows PowerShell `5.1.26100.10248`，`$OutputEncoding=us-ascii`，`[Console]::OutputEncoding=gb2312`。待确认后，在 Actions 页对 `CI` 选择 `Run workflow`（`workflow_dispatch`）手动运行（或推送一个不带 `[skip ci]` 的提交），并确认：

- `ubuntu-latest` × 3.9 / 3.12 / 3.13：全部步骤通过，其中 3.12 行为与改动前一致；Playwright 冒烟测试正常。
- `windows-latest` × 3.9 / 3.12 / 3.13：`build.py --check`、`gen_t2s.mjs --check`、JS 语法检查、Python 59 条、Node 26 条、CLI 演示步骤通过；Playwright 两步显示为 skipped。
- 3.9 下无 `reconfigure` / 类型标注等兼容性报错。

## 5. 已知限制与后续（本次未处理）

- PowerShell 5.1 默认管道：中文在进入 Python 前已被替换为 `?`，只能在 stderr 提示，无法恢复原文；建议用 `--file` 或先设置 `$OutputEncoding`。
- `--file` 指向空文件：沿用原行为（视为无输入，打印 usage 并返回 2）。
- `--platform-data` 传入不存在的路径仍被 `Engine.from_file()` 的 `platform_path.exists()` 静默忽略（无报错），不属于本次范围。
- 未增加 lint/类型检查、未引入 Firefox 扩展测试；`CHANGELOG.md` 与版本号未修改，待发版时补充。
