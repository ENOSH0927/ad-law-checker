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
const IDATA = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'industries.json'), 'utf8'));
const OpenCC = require(path.join(ROOT, 'vendor', 'opencc-js', 't2cn.js'));
const engine = ADCheckEngine.create(DATA, PDATA);
const openEngine = ADCheckEngine.create(DATA, PDATA, { opencc: OpenCC });

const DEMO = '姐妹们冲！这款「焕颜修护精华」是药妆级配方，纯天然植物萃取，7天见效，28天美白淡斑，还能根治痘痘、淡化痘印。\n' +
  '原价599，今天现价199，全网最低价，最后一天，错过再等一年！\n' +
  '无刺激、零添加，100%安全，闭眼入不踩雷～';

test('词库与版本信息', () => {
  assert.equal(engine.meta.version, '0.9.0');
  assert.equal(PDATA.meta.version, '0.9.0');
  assert.equal(IDATA.meta.version, '0.9.0');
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

test('v0.4 未加载 opencc 时仍做全角转半角，并保留中文全角标点', () => {
  assert.equal(engine.normalizer.enabled, true);
  assert.equal(engine.normalizer.opencc, false);
  assert.equal(engine.normalize('你好，世界！１００％（活动）'), '你好，世界！100%（活动）');
  const ms = engine.findMatches('１００％安全');
  const hit = ms.find((m) => m.text === '１００％');
  assert.ok(hit, '全角 100% 应命中');
  assert.equal(hit.matchedText, '100%');
  assert.equal(hit.normalized, true);
  assert.equal('１００％安全'.slice(hit.start, hit.end), '１００％');
});

test('v0.4 加载 opencc-js 后繁体/异体归一化并映射回原文', () => {
  assert.equal(openEngine.normalizer.enabled, true);
  assert.equal(openEngine.normalizer.opencc, true);
  assert.equal(openEngine.normalize('全網最低價 １００％ 藥妝 7天見效'), '全网最低价 100% 药妆 7天见效');
  const text = '這款藥妝級配方，7天見效，全網最低價，１００％安全！';
  const ms = openEngine.findMatches(text);
  const matched = new Set(ms.map((m) => m.matchedText));
  for (const expected of ['药妆', '7天见效', '全网最低价', '100%']) {
    assert.ok(matched.has(expected), `应归一化命中：${expected}`);
  }
  for (const m of ms) {
    assert.equal(text.slice(m.start, m.end), m.text, 'start/end 必须落在原文上');
    if (m.text !== m.matchedText) assert.equal(m.normalized, true);
  }
  const low = ms.find((m) => m.matchedText === '全网最低价');
  assert.equal(low.text, '全網最低價');
  assert.equal(low.start, 13);
  assert.equal(low.end, 18);
});

test('v0.4 归一化保留全角逗号，不破坏正则排除语境', () => {
  const text = '项目距地铁站步行5分钟，20分钟直达市中心，年升值20%。';
  const terms = openEngine.findMatches(text).map((m) => m.text);
  assert.ok(terms.includes('距地铁站步行5分钟'));
  assert.ok(terms.includes('20分钟直达'));
  assert.ok(terms.includes('年升值20%'));
  assert.ok(!terms.includes('距地铁站步行5分钟，20分钟'));
});

test('v0.4 归一化下改写捕获组、平台规则与报告', () => {
  const text = '原價５９９，今天現價１９９';
  const ms = openEngine.findMatches(text);
  assert.equal(ms.length, 1);
  assert.equal(ms[0].rule.id, 'sale-042');
  assert.equal(ms[0].matchedText, '原价599，今天现价199');
  const rw = openEngine.buildRewrite(text, ms);
  assert.equal(rw.text, '活动价 199 元（优惠真实、规则清晰）');
  assert.equal(rw.replaced, 1);
  assert.equal(rw.unresolved, 0);
  assert.ok(openEngine.buildTextReport(text, ms).includes('活动价 199 元（优惠真实、规则清晰）'));
  const all = openEngine.findAll('看我主頁，加我微信領福利', { platforms: ['xiaohongshu'] });
  const main = all.find((m) => m.rule.id === 'xhs-001');
  assert.ok(main, '繁体平台规则应命中');
  assert.equal(main.scope, 'platform');
  assert.equal(main.text, '看我主頁');
  assert.equal(main.matchedText, '看我主页');
  const md = openEngine.buildMarkdownReport('全網最低價', openEngine.findMatches('全網最低價'), {});
  assert.ok(md.includes('优惠价'));
});

test('v0.4 全角微信号与微信号正则匹配', () => {
  const ms = openEngine.findPlatformMatches('ＶＸ：ａｂｃｄ１２３４', { platforms: ['douyin'] });
  assert.ok(ms.some((m) => m.rule.id === 'dy-013'), ms.map((m) => m.rule.id).join(','));
});

test('v0.4 normalize:false 可关闭归一化，且不依赖 OpenCC', () => {
  const raw = ADCheckEngine.create(DATA, PDATA, { normalize: false, opencc: OpenCC });
  assert.equal(raw.normalizer.enabled, false);
  assert.equal(raw.findMatches('全網最低價').length, 0);
  assert.equal(raw.findPlatformMatches('ＶＸ：ａｂｃｄ１２３４', { platforms: ['douyin'] }).length, 0);
  const standalone = ADCheckEngine.create(DATA, PDATA);
  assert.equal(standalone.normalizer.enabled, true);
  assert.equal(standalone.normalizer.opencc, false);
});

// ---------- v0.5 行业模式与自定义词库 ----------
const industryEngine = ADCheckEngine.create(DATA, PDATA, { industries: IDATA });
const IND_ID = 'education';
const customParsed = ADCheckEngine.parseCustomRules('全网第一 | high | 深受用户喜爱 | absolute\n自家特供 | 中 | 正规渠道产品\n# 注释行\n');
const customEngine = ADCheckEngine.create(DATA, PDATA, { industries: IDATA, customRules: customParsed.rules });

test('v0.5 行业数据加载与统计', () => {
  assert.equal(industryEngine.industries.length, 9);
  assert.equal(industryEngine.industryRuleCount, 49);
  const edu = industryEngine.industryMap.education;
  assert.ok(edu && edu.name === '教育培训');
  assert.equal(industryEngine.industryRules.education.length, 5);
  assert.ok(industryEngine.industryRules.education.every((r) => r.industry === 'education' && r.industryName === '教育培训'));
});

test('v0.5 行业模式：类目过滤 + 专项规则', () => {
  const text = '全网最低价，美白祛斑，包上名校！';
  const full = industryEngine.findMatches(text);
  const edu = industryEngine.findMatches(text, { industry: IND_ID });
  assert.ok(full.some((m) => m.rule.category === 'beauty'), '完整模式应命中化妆品类目');
  assert.ok(!edu.some((m) => m.rule.category === 'beauty'), '教育模式不应命中化妆品类目');
  assert.ok(edu.some((m) => m.rule.id === 'ind-edu-001' && m.rule.industryName === '教育培训'));
  assert.ok(!full.some((m) => m.rule.id === 'ind-edu-001'), '未选行业不应启用行业专项规则');
  assert.equal(industryEngine.findMatches('包上名校').length, 0);
  const unknown = industryEngine.findMatches(text, { industry: 'nope' });
  assert.deepEqual(unknown.map((m) => m.rule.id), full.map((m) => m.rule.id), '未知行业按完整词库处理');
});

test('v0.5 自定义词库解析：竖线 / CSV / JSON / 错误提示', () => {
  assert.deepEqual(customParsed.errors, []);
  assert.equal(customParsed.rules.length, 2);
  assert.equal(customParsed.rules[0].term, '全网第一');
  assert.equal(customParsed.rules[0].level, 'high');
  assert.equal(customParsed.rules[0].category, 'absolute');
  assert.equal(customParsed.rules[0].rewrite, '深受用户喜爱');
  assert.equal(customParsed.rules[1].level, 'medium', '中文字段应映射为 medium');
  assert.equal(customParsed.rules[1].category, 'custom');

  const csv = ADCheckEngine.parseCustomRules('term,level,rewrite,category,advice\n领跑行业,high,行业前列,custom,按实际排名改写\n');
  assert.equal(csv.rules.length, 1);
  assert.equal(csv.rules[0].term, '领跑行业');
  assert.equal(csv.rules[0].advice, '按实际排名改写');

  const json = ADCheckEngine.parseCustomRules(JSON.stringify({ rules: [{ term: '顶级工艺', level: 'medium', rewrite: '成熟工艺', category: 'authority' }] }));
  assert.equal(json.rules.length, 1);
  assert.equal(json.rules[0].term, '顶级工艺');

  const dup = ADCheckEngine.parseCustomRules('重复词 | high | 甲\n重复词 | low | 乙');
  assert.equal(dup.rules.length, 1);
  assert.ok(dup.errors.some((e) => e.includes('重复')));

  const badLevel = ADCheckEngine.parseCustomRules('某词 | 超高风险 | 改写');
  assert.equal(badLevel.rules.length, 0);
  assert.ok(badLevel.errors.some((e) => e.includes('等级')));

  const lookbehind = ADCheckEngine.parseCustomRules(JSON.stringify([{ term: '后顾', level: 'high', pattern: '(?<=a)b' }]));
  assert.equal(lookbehind.rules.length, 0, '应拒绝 lookbehind 正则');
  assert.ok(lookbehind.errors.length > 0);
});

test('v0.5 自定义词库检测、优先与报告元信息', () => {
  assert.equal(customEngine.customRuleCount, 2);
  const hits = customEngine.findMatches('我们是全网第一，自家特供');
  const terms = hits.map((m) => m.rule.term);
  assert.ok(terms.includes('全网第一'));
  assert.ok(terms.includes('自家特供'));
  const customHit = hits.find((m) => m.rule.term === '自家特供');
  assert.equal(customHit.rule.id, 'custom-002');
  assert.equal(customHit.rule.custom, true);
  assert.equal(customEngine.categoryOf(customHit.rule).name, '自定义词库');
  assert.deepEqual(customEngine.sourcesForRule(customHit.rule), []);

  const eduCustom = customEngine.findMatches('包上名校，自家特供', { industry: IND_ID });
  assert.ok(eduCustom.some((m) => m.rule.term === '自家特供'), '自定义规则在行业模式下仍应生效');
  assert.ok(eduCustom.some((m) => m.rule.id === 'ind-edu-001'));

  const md = customEngine.buildMarkdownReport('自家特供', customEngine.findMatches('自家特供'), { industryName: '教育培训', customRuleCount: 2 });
  assert.ok(md.includes('行业模式：教育培训'));
  assert.ok(md.includes('自定义词库：2 条'));
  const txt = customEngine.buildTextReport('自家特供', customEngine.findMatches('自家特供'), [], { industryName: '教育培训', customRuleCount: 2 });
  assert.ok(txt.includes('行业模式：教育培训'));
  assert.ok(txt.includes('自定义词库：2 条'));
});

test('句子级语境识别：叙述 / 体验 / 引用类绝对化用语剔除', () => {
  assert.deepEqual(engine.findMatches('我最近在学游泳，教练说我是他带过学得最快的学员。'), []);
  assert.deepEqual(engine.findMatches('《广告法》第九条规定，广告不得使用“国家级”“最高级”“最佳”等用语。'), []);
  assert.deepEqual(engine.findMatches('绝对化用语包括“最”“第一”“国家级”等，写文案时要避开。'), []);
  // 第一人称体验比较（experience）与逗号分句（guard 只看命中所在分句）
  assert.deepEqual(engine.findMatches('这是我用过最好的面霜'), []);
  assert.deepEqual(engine.findMatches('这家店的服务是我见过最好的，下次还来。'), []);
  assert.deepEqual(engine.findMatches('教练说我是学得最快的，快来报名！'), []);
  assert.deepEqual(engine.findMatches('闺蜜说我的皮肤最好，全靠这款精华'), []);
  // 繁体归一化后仍按句子语境剔除，且命中位置映射回原文
  assert.deepEqual(openEngine.findMatches('我最近在學游泳，教練說我是他帶過學得最快的學員。'), []);
});

test('句子级语境识别：反例（自称 / 同分句营销信号 / 无补语 / 引用后转折）仍命中', () => {
  const ids = (t) => engine.findMatches(t).map((m) => m.rule.id);
  assert.deepEqual(ids('我敢说这是全网最低价'), ['abs-154']);
  assert.deepEqual(ids('我朋友说面霜最好用'), ['abs-001']);
  assert.deepEqual(ids('这款面霜是我用过最好的，敏感肌也能用'), ['abs-001']);
  assert.deepEqual(ids('我们家用过最好的面霜'), ['abs-001']);
  assert.deepEqual(ids('朋友用过最好的面霜'), ['abs-001']);
  assert.deepEqual(ids('我推荐你用最好的面霜'), ['abs-001']);
  assert.deepEqual(ids('《广告法》规定不能用“最”字，但XX牌面霜最好用'), ['abs-001']);
  assert.deepEqual(ids('本产品符合国家标准，是行业最好的选择'), ['abs-001']);
});

test('句子级语境识别：仅作用于 absolute 类目，且缺少 context 配置时关闭', () => {
  assert.deepEqual(engine.findMatches('我妈让我帮她看看这个理财产品，说是保本的。').map((m) => m.rule.id), ['fin-001']);
  const noCtx = Object.assign({}, DATA);
  delete noCtx.context;
  const legacy = ADCheckEngine.create(noCtx, PDATA);
  assert.deepEqual(legacy.findMatches('教练说我是他带过学得最快的学员。').map((m) => m.rule.id), ['abs-040']);
});

test('汉字间隔检测保留原文范围和语境豁免', () => {
  const raw = '全 網·最\u200b低-價';
  const text = '🎉' + raw + '！';
  const [m] = openEngine.findMatches(text);
  assert.deepEqual([m.text, m.matchedText, text.slice(m.start, m.end)], [raw, '全网最低价', raw]);
  for (const s of ['最\n高', '最，高', '最    高', '最 高 人民法院', '第 一时间']) {
    assert.deepEqual(openEngine.findMatches(s), [], s);
  }
  assert.deepEqual(openEngine.findMatches('最·高', { normalize: false }), []);
});

test('规避写法专项评测与 CLI 共用样本', () => {
  for (const name of ['positives', 'negatives']) {
    const rows = fs.readFileSync(path.join(ROOT, 'eval', name + '.jsonl'), 'utf8').trim().split(/\r?\n/);
    const samples = rows.map(line => JSON.parse(line)).filter(row => row.id.startsWith('evasion-'));
    assert.ok(samples.length >= 25);
    for (const row of samples) {
      const hits = openEngine.findAll(row.text, { platforms: [] });
      assert.deepEqual(hits.map(m => m.rule.id), row.expect.rule_ids || [], row.text);
    }
  }
});

test('别名保留原文、表情与标点，关闭归一化或过滤类目时不命中', () => {
  for (const raw of ['全网醉低价', 'ＱｗＺＤＪ', '全网最亻 氐价']) {
    const text = '🎉' + raw + '！';
    const hits = openEngine.findMatches(text);
    assert.deepEqual(hits.map(m => [m.text, m.matchedText]), [[raw, '全网最低价']]);
    assert.equal(hits[0].reviewRequired, true);
    assert.equal(openEngine.buildRewrite(text, hits).text, text);
    assert.deepEqual(openEngine.findMatches(text, { normalize: false }), []);
    assert.deepEqual(openEngine.findMatches(text, { categories: ['medical'] }), []);
  }
});

test('扩展小写字符不改变命中范围', () => {
  const text = '🎉İ全网最低价';
  const [hit] = openEngine.findMatches(text);
  assert.deepEqual([hit.start, hit.end, hit.text], [3, text.length, '全网最低价']);
  assert.equal(openEngine.buildRewrite(text, [hit]).text, '🎉İ优惠价');
});
