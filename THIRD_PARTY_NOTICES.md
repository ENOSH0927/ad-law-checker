# 第三方依赖与许可声明

`ad-law-checker` 的运行时产物（`index.html`、`extension/`、`cli/adcheck.py`）均为离线自包含，不加载任何外部网络资源。本文件列出仓库中引入的第三方组件、许可证及分发位置，供审计与再分发时保留。

## 运行时依赖（已内置于仓库 / 产物）

### opencc-js 1.4.2

- **用途**：网页版与浏览器扩展中的繁体 / 异体字 → 简体中文归一化（`t2cn` 精简构建，包含词组级转换）。
- **项目地址**：<https://github.com/nk2028/opencc-js>（npm 包 `opencc-js@1.4.2`）
- **许可证**：`MIT AND Apache-2.0`
  - `opencc-js` 代码：MIT License，Copyright (c) 2020-2021 The nk2028 Project；
  - 转换词典数据来自 [`opencc-data`](https://github.com/nk2028/opencc-data)：Apache License 2.0。
- **仓库中的原始文件**（从 npm 包原样复制，未修改源码）：
  - `vendor/opencc-js/t2cn.js`（来自 `dist/umd/t2cn.js`，约 109 KB）
  - `vendor/opencc-js/LICENSE`
  - `vendor/opencc-js/LICENSES/Apache-2.0.txt`
  - `vendor/opencc-js/THIRD_PARTY_LICENSES.md`
  - `vendor/opencc-js/VERSION.txt`（来源与文件清单说明）
- **构建产物中的分发位置**（均由 `python tools/build.py` 同步生成）：
  - `index.html`：内嵌在 `/* @adcheck-opencc:start */` … `/* @adcheck-opencc:end */` 脚本块中，实现单文件离线可用；
  - `extension/vendor/opencc-js/`：`t2cn.js` 副本及 `LICENSE`、`LICENSES/Apache-2.0.txt`、`THIRD_PARTY_LICENSES.md`，随扩展目录一起分发；`extension/manifest.json` 的 `content_scripts` 与 `extension/popup.html` 在 `engine.js` 之前加载它。
- **由 opencc-js 派生的数据文件**：
  - `data/t2s.json`：由 `tools/gen_t2s.mjs` 调用 `vendor/opencc-js/t2cn.js` 的 `Converter({ from: 't', to: 'cn' })` 逐字转换生成（3616 条单字映射），供 Python 命令行在不引入第三方 Python 包的情况下做繁简归一化。该映射数据属于 `opencc-data` 的衍生作品，按 Apache License 2.0 分发。
- **全角转半角**：由本项目自行实现的 `FULLWIDTH_MAP` / `normalizeWidthChar` 完成（只转换全角字母、数字与常见符号，保留中文全角标点），未使用额外第三方库。

## 开发依赖（不随运行时产物分发）

### Playwright 1.66.1

- **用途**：仅用于开发期及 CI 的浏览器冒烟测试（`tests/browser-smoke.mjs`），验证 `index.html` 与扩展弹窗在真实浏览器中的加载与繁体 / 全角检测流程。
- **项目地址**：<https://github.com/microsoft/playwright>
- **许可证**：Apache License 2.0
- **引入方式**：`package.json` 的 `devDependencies` + `package-lock.json`；`node_modules/` 已在 `.gitignore` 中忽略，不进入 `index.html`、`extension/` 或命令行运行路径。未安装开发依赖时，网页版、扩展与命令行均可正常使用。

## 许可证全文位置

- 本项目自身许可证：[LICENSE](LICENSE)（MIT）
- opencc-js 的 MIT 许可证：[vendor/opencc-js/LICENSE](vendor/opencc-js/LICENSE)
- Apache License 2.0：[vendor/opencc-js/LICENSES/Apache-2.0.txt](vendor/opencc-js/LICENSES/Apache-2.0.txt)
- opencc-js 随包第三方许可说明：[vendor/opencc-js/THIRD_PARTY_LICENSES.md](vendor/opencc-js/THIRD_PARTY_LICENSES.md)
