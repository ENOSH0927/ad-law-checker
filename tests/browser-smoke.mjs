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
const context = await browser.newContext();
const page = await context.newPage({ acceptDownloads: true });
const pageErrors = [];
page.on('pageerror', (err) => pageErrors.push(String(err)));

try {
  // 1) 网页版：双击打开即可用，opencc-js 内嵌，繁体 + 全角 文案应命中并映射回原文
  await page.goto(pathToFileURL(path.join(ROOT, 'index.html')).href);
  await page.waitForFunction(() => !!window.OpenCC && !!window.ADCheckEngine && !!window.ADCHECK_DATA && !!window.ADCHECK_INDUSTRIES);
  const env = await page.evaluate(() => ({
    opencc: typeof window.OpenCC === 'object' && typeof window.OpenCC.Converter === 'function',
    version: document.getElementById('footer-version').textContent,
    industries: (window.ADCHECK_INDUSTRIES.industries || []).length,
    industryChips: document.querySelectorAll('#industry-chips .platform-chip').length
  }));
  assert.equal(env.opencc, true, 'index.html 应内嵌 opencc-js');
  assert.equal(env.version, 'v0.8.0');
  assert.equal(env.industries, 9, '网页版应加载 9 个行业模式');
  assert.equal(env.industryChips, 10, '行业模式栏应有「全部行业」+ 9 个行业');

  const sample = '這款藥妝級配方，7天見效，全 網·醉​低-價，１００％安全！看我主頁，加我微信領福利';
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
  for (const term of ['藥妝', '7天見效', '全 網·醉​低-價', '１００％', '看我主頁', '加我微信']) {
    assert.ok(result.marks.includes(term), `高亮应保留原文：${term}`);
  }
  for (const term of ['药妆', '7天见效', '全网最低价', '100%', '看我主页']) {
    assert.ok(result.normalized.some((text) => text.includes(term)), `应显示归一化命中：${term}`);
  }

  assert.ok((await page.locator('#hit-abs-154').textContent()).includes('识别可信度中'));
  assert.ok((await page.locator('#rewrite-text').textContent()).includes('全 網·醉​低-價'));

  // 2) v0.5 行业模式：教育模式过滤掉化妆品类目并启用行业专项规则
  await page.fill('#input', '包上名校，美白祛斑');
  await page.waitForFunction(() => document.getElementById('summary-headline').textContent.includes('共命中 2 处'));
  await page.click('#industry-chips [data-industry="education"]');
  await page.waitForFunction(() => document.getElementById('summary-headline').textContent.includes('共命中 1 处'));
  const industryState = await page.evaluate(() => ({
    headline: document.getElementById('summary-headline').textContent,
    terms: Array.from(document.querySelectorAll('#hit-list .hit-term')).map((el) => el.textContent),
    tags: Array.from(document.querySelectorAll('#hit-list .hit-industry-tag')).map((el) => el.textContent),
    note: document.getElementById('industry-note').textContent
  }));
  assert.deepEqual(industryState.terms, ['包上名校']);
  assert.ok(industryState.tags.some((t) => t.includes('行业专项')), industryState.tags.join('|'));
  assert.ok(industryState.note.includes('教育培训') && industryState.note.includes('行业专项规则 5 条'), industryState.note);

  // 3) v0.5 自定义词库：本地解析并生效，命中卡片带「自定义规则」标签
  await page.click('#custom-dict summary');
  await page.fill('#custom-input', '自家特供 | high | 正规渠道产品 | authority\n领跑行业 | medium | 行业前列');
  await page.click('#btn-custom-apply');
  await page.waitForFunction(() => document.getElementById('custom-status').textContent.includes('2 条'));
  await page.fill('#input', '自家特供，行业领跑');
  await page.waitForFunction(() => Array.from(document.querySelectorAll('#hit-list .hit-term')).some((el) => el.textContent === '自家特供'));
  const customState = await page.evaluate(() => ({
    summary: document.getElementById('custom-summary-text').textContent,
    terms: Array.from(document.querySelectorAll('#hit-list .hit-term')).map((el) => el.textContent),
    tags: Array.from(document.querySelectorAll('#hit-list .hit-industry-tag')).map((el) => el.textContent),
    cats: Array.from(document.querySelectorAll('#hit-list .hit-cat')).map((el) => el.textContent)
  }));
  assert.ok(customState.summary.includes('2 条'), customState.summary);
  assert.deepEqual(customState.terms, ['自家特供']);
  assert.ok(customState.tags.includes('自定义规则'), customState.tags.join('|'));
  assert.ok(customState.cats.includes('权威背书与特供') || customState.cats.includes('自定义词库'), customState.cats.join('|'));

  // 无效自定义词库应给出错误提示且不应用
  await page.fill('#custom-input', '坏词条 | 超高风险 | 改写');
  await page.click('#btn-custom-apply');
  await page.waitForFunction(() => !document.getElementById('custom-errors').hidden);
  const errorText = await page.textContent('#custom-errors');
  assert.ok(errorText.includes('等级'), errorText);
  // 重新应用合法词库，供批量检测复用
  await page.fill('#custom-input', '自家特供 | high | 正规渠道产品 | authority');
  await page.click('#btn-custom-apply');
  await page.waitForFunction(() => document.getElementById('custom-summary-text').textContent.includes('1 条'));

  // 4) v0.5 批量检测：多文件汇总、下载汇总 Markdown、载入编辑
  await page.setInputFiles('#batch-files', [
    { name: 'a.txt', mimeType: 'text/plain', buffer: Buffer.from('自家特供，包上名校！') },
    { name: 'b.md', mimeType: 'text/markdown', buffer: Buffer.from('# 标题\n今天天气不错，适合散步。') }
  ]);
  await page.waitForFunction(() => !document.getElementById('batch-result').hidden && document.querySelectorAll('#batch-result tbody tr').length === 2);
  const batchState = await page.evaluate(() => ({
    summary: document.querySelector('#batch-result .batch-summary-line').textContent,
    rows: Array.from(document.querySelectorAll('#batch-result tbody tr')).map((tr) => Array.from(tr.querySelectorAll('td')).map((td) => td.textContent.trim()))
  }));
  assert.ok(batchState.summary.includes('共 2 个文件') && batchState.summary.includes('有命中 1 个'), batchState.summary);
  assert.ok(batchState.rows[0][0].includes('a.txt') && batchState.rows[0][6].includes('载入编辑'), JSON.stringify(batchState.rows));
  assert.ok(batchState.rows[1][0].includes('b.md') && batchState.rows[1][5].includes('未命中'), JSON.stringify(batchState.rows));

  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.click('#btn-batch-md')
  ]);
  const now = new Date();
  const stamp = String(now.getFullYear()) + String(now.getMonth() + 1).padStart(2, '0') + String(now.getDate()).padStart(2, '0');
  assert.equal(download.suggestedFilename(), 'adcheck-batch-' + stamp + '.md');
  const dlPath = await download.path();
  const fs = await import('node:fs');
  const batchMd = fs.readFileSync(dlPath, 'utf8');
  assert.ok(batchMd.includes('广告法违禁词批量检测报告') && batchMd.includes('a.txt') && batchMd.includes('包上名校'), batchMd.slice(0, 300));
  assert.ok(batchMd.includes('行业模式：教育培训'), batchMd.slice(0, 400));
  assert.ok(batchMd.includes('自定义词库：1 条'), batchMd.slice(0, 400));

  await page.click('#batch-result .load-btn');
  await page.waitForFunction(() => document.getElementById('input').value.includes('包上名校'));
  const loaded = await page.inputValue('#input');
  assert.ok(loaded.includes('自家特供'));

  // 清空批量结果
  await page.click('#btn-batch-clear');
  await page.waitForFunction(() => document.getElementById('batch-result').hidden);

  // 5) 扩展弹窗：vendor/opencc-js/t2cn.js 先于 engine.js 加载，?demo=1 正常出结果，行业模式可选
  const popup = await context.newPage();
  popup.on('pageerror', (err) => pageErrors.push('popup: ' + String(err)));
  await popup.goto(pathToFileURL(path.join(ROOT, 'extension', 'popup.html')).href + '?demo=1');
  await popup.waitForFunction(() => document.querySelectorAll('#results .hit').length > 0);
  const popupState = await popup.evaluate(() => ({
    opencc: typeof window.OpenCC === 'object' && typeof window.OpenCC.Converter === 'function',
    version: document.getElementById('ver').textContent,
    hits: document.querySelectorAll('#results .hit').length,
    industries: document.querySelectorAll('#industry-select option').length
  }));
  assert.equal(popupState.opencc, true, '扩展弹窗应加载 opencc-js');
  assert.equal(popupState.version, 'v0.8.0');
  assert.ok(popupState.hits >= 10, '扩展弹窗示例应命中');
  assert.equal(popupState.industries, 10, '扩展弹窗行业选择应有全部行业 + 9 个行业');
  await popup.click('#custom-dict summary');
  await popup.fill('#custom-input', '自家特供 | high | 正规渠道产品 | authority');
  await popup.click('#btn-custom-apply');
  await popup.waitForFunction(() => document.getElementById('custom-summary').textContent.includes('1 条'));
  await popup.fill('#input', '自家特供');
  await popup.waitForFunction(() => document.querySelector('#results .term') && document.querySelector('#results .term').textContent === '自家特供');
  const popupCustom = await popup.evaluate(() => ({
    terms: Array.from(document.querySelectorAll('#results .term')).map((el) => el.textContent),
    tags: Array.from(document.querySelectorAll('#results .plat-tag')).map((el) => el.textContent),
    summary: document.getElementById('custom-summary').textContent
  }));
  assert.deepEqual(popupCustom.terms, ['自家特供']);
  assert.ok(popupCustom.tags.includes('自定义规则'), popupCustom.tags.join('|'));
  assert.ok(popupCustom.summary.includes('1 条'));
  await popup.close();

  assert.deepEqual(pageErrors, [], '页面不应有未捕获异常：' + pageErrors.join(' | '));
  console.log('✓ 浏览器冒烟测试通过：网页版繁简/全角归一化 + 行业模式 + 自定义词库 + 批量检测 + 扩展弹窗');
} finally {
  await browser.close();
}
