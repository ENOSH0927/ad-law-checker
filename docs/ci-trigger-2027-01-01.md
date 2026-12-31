# CI 触发与检查记录（2027-01-01）

- 仓库：`ENOSH0927/ad-law-checker`，分支 `main`
- 触发方式：GitHub API `POST /actions/workflows/ci.yml/dispatches`（`workflow_dispatch`，ref=`main`）
- 触发时 `main` 提交：`f7da8c9a43dc`（`feat(cli): 新增 --explain 诊断视图与误报评测集… [skip ci]`）
- Workflow：`CI`（`.github/workflows/ci.yml`，workflow id `474056352`）

## 1. 首次触发结果（运行 52998924864）

- 链接：<https://github.com/ENOSH0927/ad-law-checker/actions/runs/52998924864>
- 事件：`workflow_dispatch`；创建 `2026-12-31T16:23:31Z`，结束 `2026-12-31T16:24:32Z`
- 运行结论：**failure**（6 个 job 中 5 个成功、1 个失败）

| Job | 结果 | 说明 |
| --- | --- | --- |
| `test (ubuntu-latest, 3.9)` | **failure** | 在 `actions/setup-python@v5` 步骤失败（其余步骤 skipped） |
| `test (ubuntu-latest, 3.12)` | success | 全部步骤通过（含 Playwright 浏览器冒烟测试） |
| `test (ubuntu-latest, 3.13)` | success | 全部步骤通过（含 Playwright 浏览器冒烟测试） |
| `test (windows-latest, 3.9)` | success | 全部步骤通过；浏览器步骤按条件 skipped |
| `test (windows-latest, 3.12)` | success | 全部步骤通过；浏览器步骤按条件 skipped |
| `test (windows-latest, 3.13)` | success | 全部步骤通过；浏览器步骤按条件 skipped |

### 失败原因与输出

失败 job 的 check-run 注解原文：

```text
The version '3.9' with architecture 'x64' was not found for Ubuntu 26.04.
The list of all available versions can be found here: https://raw.githubusercontent.com/actions/python-versions/main/versions-manifest.json
```

原因：`ubuntu-latest` 当前指向 **Ubuntu 26.04** 镜像，而 `actions/python-versions` 版本清单中 Python 3.9 的 Linux 构建只覆盖到 **Ubuntu 24.04**（清单中 `linux 24.04` 有 14 个 3.9 构建，`linux 26.04` 无条目）。Windows 的 3.9 构建存在，所以 `windows-latest, 3.9` 通过。这不是代码或测试失败，而是 runner 镜像与 Python 3.9 的可用性不匹配。

## 2. 修复

`.github/workflows/ci.yml` 的矩阵增加 `exclude` / `include`，把 Python 3.9 的 Ubuntu 任务固定到 `ubuntu-24.04`，其余组合保持不变：

```yaml
matrix:
  os: [ubuntu-latest, windows-latest]
  python-version: ["3.9", "3.12", "3.13"]
  exclude:
    - os: ubuntu-latest
      python-version: "3.9"
  include:
    - os: ubuntu-24.04
      python-version: "3.9"
```

同时把两个 Playwright 步骤的条件由 `matrix.os == 'ubuntu-latest'` 改为 `startsWith(matrix.os, 'ubuntu')`，保证 `ubuntu-24.04 + 3.9` 仍运行浏览器冒烟测试。矩阵仍为 6 个 job：`ubuntu-24.04+3.9`、`ubuntu-latest+3.12`、`ubuntu-latest+3.13`、`windows-latest+3.9/3.12/3.13`。

## 3. 修复后验证运行

- 触发方式：推送包含上述修复的提交到 `main`（提交信息不含 `[skip ci]`，由 `push` 事件自动触发）
- 运行编号：`52999836926` — <https://github.com/ENOSH0927/ad-law-checker/actions/runs/52999836926>
- 触发提交：`05f61ef17967`（`docs: 升级计划补充封面与自动目录，修复 CI Python 3.9 矩阵，补充验证输出`）
- 事件：`push`；创建 `2026-12-31T16:29:43Z`，结束 `2026-12-31T16:30:47Z`
- 运行结论：**success**（6 / 6 job 全部通过）

| Job | 结果 |
| --- | --- |
| `test (ubuntu-24.04, 3.9)` | success（含 Playwright 浏览器冒烟测试） |
| `test (ubuntu-latest, 3.12)` | success（含 Playwright 浏览器冒烟测试） |
| `test (ubuntu-latest, 3.13)` | success（含 Playwright 浏览器冒烟测试） |
| `test (windows-latest, 3.9)` | success（浏览器步骤 skipped） |
| `test (windows-latest, 3.12)` | success（浏览器步骤 skipped） |
| `test (windows-latest, 3.13)` | success（浏览器步骤 skipped） |

## 4. 结论

- CI 能够正常启动：`workflow_dispatch`（首次）与 `push`（修复后）两种触发方式均成功创建运行并执行 6 个 job。
- 首次运行暴露的 `ubuntu-latest + Python 3.9` 失败属于 runner 镜像可用性问题（Ubuntu 26.04 无 3.9 构建），已通过把 3.9 的 Ubuntu 任务固定到 `ubuntu-24.04` 修复，修复后 6/6 全部通过。
- 评测与 `--explain` 本地运行无异常：误报 1 条（`neg-007` / `abs-040` 最快，已知残余），`fp_rate` 1.28%，`recall` 100%，门禁通过；输出见 `docs/explain-output-2027-01-01.txt` 与 `docs/eval-output-2027-01-01.json`。

