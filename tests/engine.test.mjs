// Node 测试：node --test tests/engine.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const require = createRequire(import.meta.url);
const ADCheckEngine = require(path.join(ROOT, 'src', 'engine.js'));
const DATA = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'words.json'), 'utf8'));
const PDATA = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'platforms.json'), 'utf8'));
const engine = ADCheckEngine.create(DATA, PDATA);

const DEMO = '姐妹们冲！这款「焕颜修护精华」是药妆级配方，纯天然植物萃取，7天见效，28天美白淡斑，还能根治痘痘、淡化痘印。\n' +
  '原价599，今天现价199，全网最低价，最后一天，错过再等一年！\n' +
  '无刺激、零添加，100%安全，闭眼入不踩雷～';

test('词库与版本信息', () => {
  assert.equal(engine.meta.version, '0.3.0');
  assert.equal(PDATA.meta.version, '0.3.0');
  assert.equal(engine.rules.length, engine.meta.rule_count);
  assert.ok(engine.rules.filter((r) => r.rewrite).length >= 400);
  assert.ok(engine.categories.every((c) => Array.isArray(c.source_ids) && c.source_ids.length && c.exemption));
  assert.ok(engine.meta.sources.every((s) => s.id && s.short && s.name && s.authority && s.published && s.note));
});

test('核心匹配：示例文案与预期命中', () => {
  const matches = engine.findMatches(DEMO);
  const hits = new Set(matches.map((m) => m.text));
  for (const expected of ['药妆', '纯天然', '7天见效', '28天美白', '淡斑', '根治', '全网最低价', '最后一天', '100%', '无刺激', '零添加', '闭眼入']) {
    assert.ok(hits.has(expected), `应命中：${expected}`);
  }
  const s = engine.summarize(matches);
  assert.ok(s.total >= 12);
  assert.ok(s.categoryCount >= 5);
  assert.equal(s.total, s.byLevel.high + s.byLevel.medium + s.byLevel.low);
});

test('重叠消解：原价 X / 现价 Y 只保留更长的正则命中', () => {
  const ms = engine.findMatches('原价599，今天现价199');
  assert.equal(ms.length, 1);
  assert.equal(ms[0].rule.id, 'sale-042');
  assert.equal(ms[0].rule.level, 'medium');
});

test('语境豁免与正常文案不误报', () => {
  assert.deepEqual(engine.findMatches('最高人民法院发布指导意见，市第一人民医院和第一时间回复了群众关切。'), []);
  assert.deepEqual(engine.findMatches('请确保本次活动的说明完整；打包过程不超过10分钟，环保上也要注意。'), []);
  assert.deepEqual(engine.findMatches('今天天气不错，周末去公园散步，顺便买了一杯拿铁。'), []);
});

test('等级与类目过滤', () => {
  const high = engine.findMatches(DEMO, { minLevel: 'high' });
  assert.ok(high.length > 0 && high.every((m) => m.rule.level === 'high'));
  const beauty = engine.findMatches(DEMO, { categories: ['beauty'] });
  assert.ok(beauty.length > 0 && beauty.every((m) => m.rule.category === 'beauty'));
});

test('expandRewrite 支持正则捕获组 $1', () => {
  const sale = engine.rules.find((r) => r.id === 'sale-042');
  assert.equal(engine.expandRewrite(sale, '原价599，今天现价199'), '活动价 199 元（优惠真实、规则清晰）');
  const plain = engine.rules.find((r) => r.id === 'abs-001');
  assert.equal(engine.expandRewrite(plain, '最好'), plain.rewrite);
});

test('buildRewrite 改写稿：替换与未解决计数一致', () => {
  const matches = engine.findMatches(DEMO);
  const rw = engine.buildRewrite(DEMO, matches);
  assert.equal(rw.replaced + rw.unresolved, matches.length);
  assert.ok(rw.replaced >= 10);
  assert.notEqual(rw.text, DEMO);
  assert.ok(!rw.text.includes('药妆'));
  assert.ok(rw.text.includes('活动价 199 元'));
  assert.equal(rw.segments.map((s) => s.text).join(''), rw.text);
  assert.equal(engine.buildRewrite('今天天气不错', []).text, '今天天气不错');
});

test('所有字面词条的 rewrite 替换后不再命中规则', () => {
  const bad = [];
  for (const rule of engine.rules) {
    if (rule.pattern || !rule.rewrite) continue;
    const hits = engine.findMatches(rule.rewrite);
    if (hits.length) bad.push(`${rule.id} → ${rule.rewrite}（仍命中 ${hits[0].rule.id}）`);
  }
  assert.deepEqual(bad, [], `存在替换后仍命中的词条：${bad.slice(0, 5).join('; ')}`);
});

test('证据链：规则来源、类目豁免与反馈链接', () => {
  const cos = engine.rules.find((r) => r.id === 'cos-001');
  const ids = engine.sourcesForRule(cos).map((s) => s.id);
  assert.ok(ids.includes('nmpa-cos-label-2021'));
  assert.ok(ids.includes('ad-law-2021'));
  assert.ok(engine.sourcesForRule(cos).every((s) => /^https?:\/\//.test(s.url)));
  assert.ok(engine.exemptionOf(cos).length > 10);
  const url = engine.buildIssueUrl(cos, '医学护肤品', '浏览器扩展');
  assert.ok(url.startsWith('https://github.com/ENOSH0927/ad-law-checker/issues/new?'));
  assert.ok(url.includes('template=false-positive.yml'));
  assert.ok(url.includes('rule-id=cos-001'));
  assert.ok(url.includes('channel=' + encodeURIComponent('浏览器扩展')));
});

test('buildTextReport 纯文本报告', () => {
  const matches = engine.findMatches('原价599今天现价199，全网最低价');
  const report = engine.buildTextReport('原价599今天现价199，全网最低价', matches);
  assert.ok(report.includes('可替换为：活动价 199 元'));
  assert.ok(report.includes('依据：'));
  assert.ok(report.includes('来源：'));
  assert.ok(report.includes('不构成法律意见'));
});

test('buildMarkdownReport 审稿报告', () => {
  const matches = engine.findMatches(DEMO);
  const md = engine.buildMarkdownReport(DEMO, matches, { generatedAt: '2026-12-30' });
  assert.ok(md.includes('| 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 法律依据 |'));
  assert.ok(md.includes('## 改写稿（机器建议）'));
  assert.ok(md.includes('活动价 199 元'));
  assert.ok(md.includes('## 依据来源'));
  assert.ok(md.includes('https://www.samr.gov.cn'));
  assert.ok(md.includes('## 免责声明'));
  assert.ok(md.includes('2026-12-30'));
});

test('v0.3 平台数据加载与基本统计', () => {
  assert.equal(engine.platforms.length, 10);
  assert.equal(engine.platformRules.length, PDATA.rules.length);
  assert.equal(engine.platformCategories.length, PDATA.categories.length);
  assert.equal(engine.platformSources.length, PDATA.sources.length);
  assert.ok(engine.platformRules.length >= 100);
  const ids = new Set(engine.platformRules.map((r) => r.id));
  assert.equal(ids.size, engine.platformRules.length);
  for (const r of engine.platformRules) {
    assert.ok(Array.isArray(r.platforms) && r.platforms.length, `${r.id} 缺少 platforms`);
    for (const p of r.platforms) assert.ok(engine.platformMap[p], `${r.id} 平台未知：${p}`);
    assert.ok(engine.categoryOf(r).name, `${r.id} 缺少类目`);
    assert.ok(engine.sourcesForRule(r).length, `${r.id} 缺少来源`);
    assert.ok(engine.sourcesForRule(r).every((s) => /^https?:\/\//.test(s.url)));
  }
});

test('v0.3 平台规则按平台过滤', () => {
  const text = '姐妹们看我主页，加我微信领福利，评论区扣1';
  const xhs = engine.findPlatformMatches(text, { platforms: ['xiaohongshu'] });
  const xhsIds = new Set(xhs.map((m) => m.rule.id));
  assert.ok(xhsIds.has('xhs-001'));
  assert.ok(xhsIds.has('xhs-005'));
  assert.ok(xhsIds.has('xhs-017'));
  const dyIds = new Set(engine.findPlatformMatches(text, { platforms: ['douyin'] }).map((m) => m.rule.id));
  assert.ok(!dyIds.has('xhs-001'));
  assert.ok(dyIds.has('all-001'));
  const allIds = new Set(engine.findPlatformMatches(text).map((m) => m.rule.id));
  assert.ok(allIds.has('xhs-001'));
  assert.ok(allIds.has('xhs-005'));
  assert.ok(allIds.has('xhs-017'));
});

test('v0.3 电商规则按平台隔离', () => {
  const text = '会员到手价199，好评返现';
  const tbIds = new Set(engine.findPlatformMatches(text, { platforms: ['taobao'] }).map((m) => m.rule.id));
  const jdIds = new Set(engine.findPlatformMatches(text, { platforms: ['jd'] }).map((m) => m.rule.id));
  assert.ok(tbIds.has('tb-001'));
  assert.ok(tbIds.has('ec-001'));
  assert.ok(!jdIds.has('tb-001'));
  assert.ok(jdIds.has('ec-001'));
  assert.equal(engine.findPlatformMatches(text, { platforms: ['xiaohongshu'] }).length, 0);
});

test('v0.3 findAll 合并国家法与平台命中并去重', () => {
  const text = '姐妹们看我主页，加我微信领福利，7天见效';
  const all = engine.findAll(text, { platforms: ['xiaohongshu'] });
  const nat = all.filter((m) => m.scope === 'national');
  const plat = all.filter((m) => m.scope === 'platform');
  assert.ok(nat.length > 0);
  assert.ok(plat.some((m) => m.rule.id === 'xhs-001'));
  assert.ok(plat.every((m) => m.scope === 'platform'));
  // 仅开启广告法扫描时不会混入平台规则
  const natOnly = engine.findMatches(text);
  assert.ok(natOnly.length > 0 && natOnly.every((m) => !m.rule.platforms));
  // 不传平台过滤时扫描全部平台，同位置优先保留更具体的平台规则
  const allPlatforms = engine.findAll(text, { platforms: [] }).filter((m) => m.scope === 'platform');
  assert.ok(allPlatforms.some((m) => m.rule.id === 'xhs-001'));
  assert.ok(!allPlatforms.some((m) => m.rule.id === 'all-001'));
  // 位置不重叠
  const sorted = all.slice().sort((a, b) => a.start - b.start);
  for (let i = 1; i < sorted.length; i++) assert.ok(sorted[i].start >= sorted[i - 1].end);
});

test('v0.3 平台规则 API：platformsOf / categoryOf / sourcesForRule', () => {
  const rule = engine.platformRules.find((r) => r.id === 'xhs-001');
  assert.deepEqual(engine.platformsOf(rule).map((p) => p.id), rule.platforms);
  assert.equal(engine.categoryOf(rule).id, rule.category);
  const srcIds = engine.sourcesForRule(rule).map((s) => s.id);
  assert.ok(srcIds.includes('xhs-pgy-diversion'));
  assert.equal(engine.sourceById('xhs-community').id, 'xhs-community');
  assert.ok(engine.exemptionOf(rule));
  const tbRule = engine.platformRules.find((r) => r.id === 'tb-001');
  const tbPlatforms = engine.platformsOf(tbRule).map((p) => p.id);
  assert.ok(tbPlatforms.includes('taobao'));
});

test('v0.3 所有平台字面规则 rewrite 替换后不再命中自身', () => {
  const bad = [];
  for (const rule of engine.platformRules) {
    if (rule.pattern || !rule.rewrite) continue;
    const hits = engine.findPlatformMatches(rule.rewrite, { platforms: rule.platforms });
    if (hits.some((h) => h.rule.id === rule.id)) bad.push(`${rule.id} → ${rule.rewrite}`);
  }
  assert.deepEqual(bad, [], `平台规则改写后仍命中：${bad.slice(0, 5).join('; ')}`);
});

test('v0.3 平台报告：纯文本与 Markdown 含平台明细/来源/免责声明', () => {
  const text = '姐妹们看我主页，加我微信领福利，7天见效';
  const all = engine.findAll(text, { platforms: ['xiaohongshu'] });
  const nat = all.filter((m) => m.scope === 'national');
  const plat = all.filter((m) => m.scope === 'platform');
  const report = engine.buildTextReport(text, nat, plat);
  assert.ok(report.includes('平台规则命中'));
  assert.ok(report.includes('小红书'));
  assert.ok(report.includes('xhs-001') || report.includes('看我主页'));
  const md = engine.buildMarkdownReport(text, nat, { generatedAt: '2026-12-30', platformMatches: plat, platformNames: ['小红书'] });
  assert.ok(md.includes('平台规则命中明细'));
  assert.ok(md.includes('小红书'));
  assert.ok(md.includes('平台规则改写稿'));
  assert.ok(md.includes('## 依据来源'));
  assert.ok(md.includes('小红书蒲公英内容合作规范'));
  assert.ok(md.includes('## 免责声明'));
});

test('v0.3 平台改写稿：替换与未解决计数一致', () => {
  const text = '姐妹们看我主页，加我微信领福利，7天见效';
  const matches = engine.findAll(text, { platforms: ['xiaohongshu'] });
  const rw = engine.buildRewrite(text, matches);
  assert.equal(rw.replaced + rw.unresolved, matches.length);
  assert.ok(!rw.text.includes('加我微信'));
  assert.ok(!rw.text.includes('7天见效'));
  assert.equal(rw.segments.map((s) => s.text).join(''), rw.text);
});

test('无命中时报告仍包含免责声明与未命中提示', () => {
  const text = '今天天气不错';
  assert.equal(engine.findMatches(text).length, 0);
  const md = engine.buildMarkdownReport(text, [], {});
  assert.ok(md.includes('未发现广告法命中词条'));
  assert.ok(md.includes('## 依据来源'));
  assert.ok(md.includes('## 免责声明'));
});