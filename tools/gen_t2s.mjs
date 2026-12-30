#!/usr/bin/env node
/**
 * 从 vendor/opencc-js/t2cn.js 生成 Python 命令行使用的繁简单字映射表 data/t2s.json。
 *
 * 浏览器端（网页版 / 扩展）直接使用完整的 opencc-js 转换器（含词组级转换）；
 * Python 命令行不引入第三方包，只读取本脚本生成的逐字映射 + 自带有全角转半角表。
 *
 * 用法：
 *   node tools/gen_t2s.mjs          # 重新生成 data/t2s.json
 *   node tools/gen_t2s.mjs --check  # 只检查 data/t2s.json 是否与 opencc-js 同步（CI 用）
 */
import { createRequire } from 'node:module';
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const OPENCC_PATH = join(ROOT, 'vendor', 'opencc-js', 't2cn.js');
const OUT_PATH = join(ROOT, 'data', 't2s.json');
const require = createRequire(import.meta.url);
const OpenCC = require(OPENCC_PATH);
const convert = OpenCC.Converter({ from: 't', to: 'cn' });

const map = {};
for (let cp = 0x20; cp <= 0xffff; cp++) {
  if (cp >= 0xd800 && cp <= 0xdfff) continue; // 跳过代理项
  const ch = String.fromCodePoint(cp);
  const out = convert(ch);
  if (out !== ch && Array.from(out).length === 1) map[ch] = out;
}

const count = Object.keys(map).length;
const meta = {
  source: 'opencc-js',
  version: '1.4.2',
  license: 'MIT AND Apache-2.0',
  from: 't',
  to: 'cn',
  note: '由 tools/gen_t2s.mjs 从 vendor/opencc-js/t2cn.js 生成的逐字繁简映射；浏览器端使用完整 opencc-js，Python 命令行使用本表 + 全角转半角。',
  entry_count: count
};

const pairs = Object.entries(map).map(([k, v]) => JSON.stringify(k) + ':' + JSON.stringify(v));
const content = '{\n  "meta": ' + JSON.stringify(meta) + ',\n  "map": {' + pairs.join(',') + '}\n}\n';

if (process.argv.includes('--check')) {
  const current = existsSync(OUT_PATH) ? readFileSync(OUT_PATH, 'utf8') : '';
  if (current !== content) {
    console.error('✗ data/t2s.json 与 opencc-js 生成结果不一致，请运行 node tools/gen_t2s.mjs');
    process.exit(1);
  }
  console.log(`✓ data/t2s.json 已同步（${count} 条繁简单字映射）`);
  process.exit(0);
}

writeFileSync(OUT_PATH, content, 'utf8');
console.log(`✓ 已生成 data/t2s.json（${count} 条繁简单字映射）`);
