#!/usr/bin/env node
// 浏览器冒烟测试：npm run test:browser（需要先 npm install；没有 Playwright 浏览器时自动回退到本机 Edge / Chrome）
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from 'playwright';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));

async function launchBrowser() {
  const attempts = [{}, { channel: 'msedge' }, { channel: 'chrome' }];
  let lastError = null;
  for (const options of attempts) {
    try {
      return await chromium.launch({ headless: true, ...options });
    } catch (err) {
      lastError = err;
    }
  }
  throw lastError;
}

const browser = await launchBrowser();
const page = await browser.newPage();
const pageErrors = [];
page.on('pageerror', (err) => pageErrors.push(String(err)));

try {
  // 1) 网页版：双击打开即可用，opencc-js 内嵌，繁体 + 全角 文案应命中并映射回原文
  await page.goto(pathToFileURL(path.join(ROOT, 'index.html')).href);
  await page.waitForFunction(() => !!window.OpenCC && !!window.ADCheckEngine && !!window.ADCHECK_DATA);
  const env = await page.evaluate(() => ({
    opencc: typeof window.OpenCC === 'object' && typeof window.OpenCC.Converter === 'function',
    version: document.getElementById('footer-version').textContent
  }));
  assert.equal(env.opencc, true, 'index.html 应内嵌 opencc-js');
  assert.equal(env.version, 'v0.4.0');

  const sample = '這款藥妝級配方，7天見效，全網最低價，１００％安全！看我主頁，加我微信領福利';
  await page.fill('#input', sample);
  await page.waitForFunction(() => document.getElementById('summary-headline').textContent.includes('共命中'));
  const result = await page.evaluate(() => ({
    headline: document.getElementById('summary-headline').textContent,
    marks: Array.from(document.querySelectorAll('#highlight mark')).map((el) => el.textContent),
    normalized: Array.from(document.querySelectorAll('.hit-sample'))
      .map((el) => el.textContent)
      .filter((text) => text.includes('归一化后命中'))
  }));
  assert.ok(result.headline.includes('共命中 6 处'), result.headline);
  assert.ok(result.headline.includes('广告法 4 处') && result.headline.includes('平台规则 2 处'), result.headline);
  for (const term of ['藥妝', '7天見效', '全網最低價', '１００％', '看我主頁', '加我微信']) {
    assert.ok(result.marks.includes(term), `高亮应保留原文：${term}`);
  }
  for (const term of ['药妆', '7天见效', '全网最低价', '100%', '看我主页']) {
    assert.ok(result.normalized.some((text) => text.includes(term)), `应显示归一化命中：${term}`);
  }

  // 2) 扩展弹窗：vendor/opencc-js/t2cn.js 先于 engine.js 加载，?demo=1 正常出结果
  const popup = await browser.newPage();
  popup.on('pageerror', (err) => pageErrors.push('popup: ' + String(err)));
  await popup.goto(pathToFileURL(path.join(ROOT, 'extension', 'popup.html')).href + '?demo=1');
  await popup.waitForFunction(() => document.querySelectorAll('#results .hit').length > 0);
  const popupState = await popup.evaluate(() => ({
    opencc: typeof window.OpenCC === 'object' && typeof window.OpenCC.Converter === 'function',
    version: document.getElementById('ver').textContent,
    hits: document.querySelectorAll('#results .hit').length
  }));
  assert.equal(popupState.opencc, true, '扩展弹窗应加载 opencc-js');
  assert.equal(popupState.version, 'v0.4.0');
  assert.ok(popupState.hits >= 10, '扩展弹窗示例应命中');
  await popup.close();

  assert.deepEqual(pageErrors, [], '页面不应有未捕获异常：' + pageErrors.join(' | '));
  console.log('✓ 浏览器冒烟测试通过：网页版繁体/全角归一化 + 扩展弹窗');
} finally {
  await browser.close();
}
