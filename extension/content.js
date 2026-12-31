'use strict';

/* 广告法违禁词检测器 · 页面内检测脚本
 * - 监听网页中的输入框 / 文本域 / 可编辑区域，本地实时检测（文案不上传）
 * - 右下角「查」悬浮球显示命中数量；点击打开侧边面板查看明细、改写稿并复制报告
 * - 支持右键「用广告法检测器检查选中文字」
 */
(function () {
  if (window.__ADCHECK_CONTENT_LOADED__) return;
  if (typeof window.ADCheckEngine === 'undefined' || !window.ADCHECK_DATA) return;
  window.__ADCHECK_CONTENT_LOADED__ = true;

  var INDUSTRIES_DATA = window.ADCHECK_INDUSTRIES || { industries: [] };
  var engine = window.ADCheckEngine.create(window.ADCHECK_DATA, window.ADCHECK_PLATFORMS || {}, { industries: INDUSTRIES_DATA });
  var REPO_URL = window.ADCheckEngine.REPO_URL;
  var LEVEL_ORDER = ['high', 'medium', 'low'];
  var LEVEL_NAME = {};
  var CAT_NAME = {};
  engine.levels.forEach(function (l) { LEVEL_NAME[l.id] = l.name; });
  engine.categories.forEach(function (c) { CAT_NAME[c.id] = c.name; });
  (engine.platformCategories || []).forEach(function (c) { CAT_NAME[c.id] = c.name; });
  var PLATFORMS = engine.platforms || [];
  var PLATFORM_MAP = engine.platformMap || {};
  var INDUSTRY_LIST = engine.industries || [];
  var INDUSTRY_MAP = engine.industryMap || {};
  var MAX_LEN = 20000;

  // 根据当前网页域名自动匹配平台；未识别时为 all（全部平台）
  function detectPlatform() {
    var host = '';
    try { host = String(location.hostname || '').toLowerCase(); } catch (err) { host = ''; }
    if (host.indexOf('xiaohongshu.com') !== -1) return 'xiaohongshu';
    if (host.indexOf('douyin.com') !== -1) return 'douyin';
    if (host.indexOf('weixin.qq.com') !== -1 || host.indexOf('mp.weixin.qq.com') !== -1) return 'wechat';
    if (host.indexOf('weibo.com') !== -1 || host.indexOf('weibo.cn') !== -1) return 'weibo';
    if (host.indexOf('bilibili.com') !== -1) return 'bilibili';
    if (host.indexOf('zhihu.com') !== -1) return 'zhihu';
    if (host.indexOf('kuaishou.com') !== -1) return 'kuaishou';
    if (host.indexOf('taobao.com') !== -1 || host.indexOf('tmall.com') !== -1) return 'taobao';
    if (host.indexOf('jd.com') !== -1) return 'jd';
    if (host.indexOf('pinduoduo.com') !== -1 || host.indexOf('yangkeduo.com') !== -1) return 'pdd';
    return 'all';
  }

  var state = {
    text: '',
    source: '',
    matches: [],
    nationalMatches: [],
    platformMatches: [],
    platform: detectPlatform(),
    autoPlatform: true,
    industry: 'all',
    customRules: [],
    rewrite: null,
    tab: 'hits',
    open: false,
    activeEl: null,
    truncated: false
  };

  function isPlatformRule(rule) { return !!(rule && rule.platforms && rule.platforms.length); }
  function platformTagText(rule) {
    if (!isPlatformRule(rule)) return '';
    var names = (engine.platformsOf(rule) || []).map(function (p) { return p.short || p.name; });
    if (names.length > 3) names = names.slice(0, 3).concat(['等' + names.length + '个平台']);
    return names.join(' / ');
  }
  function platformLabel() {
    if (state.platform === 'all') return '全部平台';
    var p = PLATFORM_MAP[state.platform];
    return p ? p.name : state.platform;
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }
  function safeHref(u) {
    return /^https?:\/\//i.test(String(u || '')) ? String(u) : '#';
  }

  // ---------- 读取可编辑元素 ----------
  function editableFrom(target) {
    if (!target || target.nodeType !== 1) return null;
    var tag = target.tagName;
    if (tag === 'TEXTAREA') return target;
    if (tag === 'INPUT') {
      var type = (target.getAttribute('type') || 'text').toLowerCase();
      if (['text', 'search', 'url', 'tel'].indexOf(type) !== -1) return target;
      return null;
    }
    if (target.isContentEditable) {
      var ed = target;
      while (ed.parentElement && ed.parentElement.isContentEditable) ed = ed.parentElement;
      return ed;
    }
    return null;
  }
  function readEditable(el) {
    if (!el) return '';
    if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') return el.value || '';
    return el.innerText || el.textContent || '';
  }
  function labelFor(el) {
    if (!el) return '';
    var tag = el.tagName;
    if (tag === 'TEXTAREA') return '输入框';
    if (tag === 'INPUT') return '输入框';
    return '可编辑区域';
  }

  // ---------- 构建 Shadow DOM UI ----------
  var host = document.createElement('div');
  host.id = 'adcheck-ext-root';
  host.style.all = 'initial';
  var shadow = host.attachShadow({ mode: 'open' });

  var CSS = [
    ':host, * { box-sizing: border-box; }',
    '.root { position: fixed; inset: 0; pointer-events: none; z-index: 2147483647;',
    '  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif; }',
    '[hidden] { display: none !important; }',
    '.orb { position: fixed; right: 22px; bottom: 22px; width: 46px; height: 46px; border-radius: 50%;',
    '  border: 1px solid rgba(255,255,255,.35); background: linear-gradient(145deg,#c62828,#8f1414); color: #fff;',
    '  box-shadow: 0 6px 18px rgba(143,20,20,.35), 0 1px 3px rgba(0,0,0,.2); cursor: pointer; pointer-events: auto;',
    '  display: flex; align-items: center; justify-content: center; padding: 0; opacity: .88; transition: transform .15s, opacity .15s; }',
    '.orb:hover { opacity: 1; transform: translateY(-2px); }',
    '.orb-mark { font: 700 19px/1 "Songti SC", "SimSun", "Noto Serif SC", serif; letter-spacing: 0; }',
    '.orb-badge { position: absolute; top: -6px; right: -6px; min-width: 20px; height: 20px; padding: 0 5px; border-radius: 10px;',
    '  background: #fff; color: #8f1414; border: 1.5px solid #8f1414; font: 700 11px/17px -apple-system, "Segoe UI", sans-serif; text-align: center; }',
    '.orb-badge.lv-high { background: #b91c1c; color: #fff; border-color: #fff; }',
    '.orb-badge.lv-medium { background: #b45309; color: #fff; border-color: #fff; }',
    '.orb-badge.lv-low { background: #0e7490; color: #fff; border-color: #fff; }',
    '.orb-badge.lv-clean { background: #15803d; color: #fff; border-color: #fff; }',
    '.orb.risk { animation: pulse 1.8s ease-in-out infinite; }',
    '@keyframes pulse { 0%,100% { box-shadow: 0 6px 18px rgba(143,20,20,.35); } 50% { box-shadow: 0 6px 24px rgba(185,28,28,.65); } }',
    '.panel { position: fixed; right: 20px; bottom: 80px; width: 392px; max-width: calc(100vw - 24px); max-height: min(78vh, 760px);',
    '  display: flex; flex-direction: column; pointer-events: auto; background: #fffdf8; color: #2b2620;',
    '  border: 1px solid #e2d7c5; border-radius: 16px; overflow: hidden;',
    '  box-shadow: 0 18px 48px rgba(35,25,12,.28), 0 2px 8px rgba(35,25,12,.12); font-size: 13px; line-height: 1.55; }',
    '.head { background: #231f1a; color: #f8f1e4; padding: 12px 14px 0; flex: none; }',
    '.head-top { display: flex; align-items: center; gap: 10px; }',
    '.seal { width: 30px; height: 30px; border-radius: 8px; background: #b91c1c; color: #fff; display: flex; align-items: center; justify-content: center;',
    '  font: 700 15px/1 "Songti SC", "SimSun", serif; flex: none; }',
    '.head-title { flex: 1; min-width: 0; }',
    '.head-title strong { display: block; font-size: 14px; letter-spacing: .02em; }',
    '.head-title .sub { display: block; font-size: 11px; color: #c9bca6; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }',
    '.x { background: transparent; border: 0; color: #c9bca6; font-size: 22px; line-height: 1; cursor: pointer; padding: 2px 6px; border-radius: 6px; }',
    '.x:hover { color: #fff; background: rgba(255,255,255,.12); }',
    '.plat-row { display: flex; align-items: center; gap: 6px; margin-top: 8px; font-size: 11.5px; color: #c9bca6; }',
    '.plat-row select { flex: 1; min-width: 0; background: #332d26; color: #f8f1e4; border: 1px solid #4d4438; border-radius: 6px; padding: 3px 6px; font-size: 11.5px; }',
    '.plat-row .auto { flex: none; color: #9f927e; white-space: nowrap; }',
    '.summary { margin: 10px 0 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; }',
    '.summary .headline { font-weight: 700; color: #f8f1e4; margin-right: 2px; }',
    '.summary .headline.clean { color: #86efac; }',
    '.summary .headline .num { color: #fca5a5; font-size: 15px; }',
    '.chip { display: inline-flex; align-items: center; gap: 4px; padding: 1px 7px; border-radius: 999px; font-size: 11px; background: rgba(255,255,255,.1); }',
    '.chip .dot { width: 6px; height: 6px; border-radius: 50%; display: inline-block; }',
    '.chip.high .dot { background: #f87171; } .chip.medium .dot { background: #fbbf24; } .chip.low .dot { background: #67e8f9; }',
    '.chip.zero { opacity: .45; }',
    '.tabs { display: flex; gap: 2px; }',
    '.tab { flex: 1; background: transparent; border: 0; color: #c9bca6; padding: 8px 4px 9px; font-size: 12.5px; font-weight: 600; cursor: pointer;',
    '  border-bottom: 2px solid transparent; }',
    '.tab:hover { color: #fff; }',
    '.tab.active { color: #fff; border-bottom-color: #ef4444; }',
    '.tab .n { font-weight: 400; opacity: .75; margin-left: 2px; }',
    '.body { padding: 12px 14px; overflow-y: auto; flex: 1; min-height: 80px; }',
    '.body::-webkit-scrollbar { width: 8px; } .body::-webkit-scrollbar-thumb { background: #ddd1bd; border-radius: 4px; }',
    '.empty { color: #7a6e5d; padding: 14px 4px; } .empty b { color: #2b2620; }',
    '.empty ul { margin: 8px 0 0; padding-left: 18px; } .empty li { margin: 4px 0; }',
    '.hit { border: 1px solid #eadfcd; border-left: 4px solid #cbd5e1; border-radius: 10px; padding: 10px 12px; margin-bottom: 10px; background: #fff; }',
    '.hit.lv-high { border-left-color: #b91c1c; } .hit.lv-medium { border-left-color: #b45309; } .hit.lv-low { border-left-color: #0e7490; }',
    '.hit .top { display: flex; align-items: center; gap: 6px; margin-bottom: 3px; }',
    '.badge { font-size: 11px; font-weight: 700; padding: 1px 7px; border-radius: 999px; }',
    '.badge.lv-high { background: #fee2e2; color: #991b1b; } .badge.lv-medium { background: #fef3c7; color: #92400e; } .badge.lv-low { background: #cffafe; color: #155e75; }',
    '.hit .cat { color: #7a6e5d; font-size: 11.5px; } .hit .count { margin-left: auto; color: #7a6e5d; font-size: 11.5px; }',
    '.hit .term { font-size: 15px; font-weight: 700; margin: 2px 0 5px; }',
    '.hit .sample { font-size: 11.5px; color: #7a6e5d; margin-bottom: 4px; }',
    '.hit code { background: #f5efe3; border-radius: 4px; padding: 1px 5px; font-size: 11.5px; }',
    '.hit p { margin: 3px 0; font-size: 12px; }',
    '.hit p .label { font-weight: 700; color: #574c3d; margin-right: 4px; }',
    '.hit .rw span.v { color: #92400e; font-weight: 600; }',
    '.hit .links { font-size: 11.5px; color: #7a6e5d; margin-top: 5px; }',
    '.hit .links a { color: #8f1414; text-decoration: none; margin-right: 6px; } .hit .links a:hover { text-decoration: underline; }',
    '.hit .actions { margin-top: 4px; text-align: right; } .hit .actions a { color: #7a6e5d; font-size: 11.5px; text-decoration: none; }',
    '.hit .actions a:hover { color: #8f1414; text-decoration: underline; }',
    '.more { color: #7a6e5d; font-size: 12px; text-align: center; padding: 4px 0 8px; }',
    '.rw-note { font-size: 12px; color: #7a6e5d; margin-bottom: 8px; }',
    '.rw-box { border: 1px solid #eadfcd; border-radius: 10px; background: #fff; padding: 12px; font-size: 13px; line-height: 1.85; white-space: pre-wrap; word-break: break-word; }',
    '.rw-ok { background: #dcfce7; color: #166534; border-radius: 4px; padding: 1px 4px; }',
    '.rw-warn { background: transparent; color: inherit; border-bottom: 2px dashed #b91c1c; }',
    '.rw-legend { margin-top: 8px; font-size: 11.5px; color: #7a6e5d; display: flex; flex-wrap: wrap; gap: 10px; }',
    '.sw { display: inline-block; width: 10px; height: 10px; border-radius: 3px; vertical-align: -1px; margin-right: 3px; }',
    '.foot { flex: none; display: flex; align-items: center; gap: 6px; padding: 9px 12px; border-top: 1px solid #eadfcd; background: #faf5ea; }',
    '.foot button { border: 1px solid #d9cbb4; background: #fff; color: #2b2620; border-radius: 8px; padding: 5px 10px; font-size: 12px; cursor: pointer; }',
    '.foot button:hover:not(:disabled) { border-color: #b91c1c; color: #8f1414; }',
    '.foot button:disabled { opacity: .45; cursor: default; }',
    '.foot a { margin-left: auto; color: #8f1414; text-decoration: none; font-size: 12px; white-space: nowrap; }',
    '.foot a:hover { text-decoration: underline; }',
    '@media (max-width: 480px) { .panel { right: 12px; left: 12px; width: auto; bottom: 76px; } }'
  ].join('\n');

  var shadowHtml = '' +
    '<style>' + CSS + '</style>' +
    '<div class="root">' +
      '<button type="button" class="orb" id="orb" title="广告法违禁词检测器：检查当前输入文案" aria-label="打开广告法违禁词检测面板">' +
        '<span class="orb-mark">查</span>' +
        '<span class="orb-badge" id="orb-badge" hidden></span>' +
      '</button>' +
      '<aside class="panel" id="panel" hidden role="dialog" aria-label="广告法违禁词检测">' +
        '<div class="head">' +
          '<div class="head-top">' +
            '<span class="seal">查</span>' +
            '<div class="head-title"><strong>广告法违禁词检测器</strong><span class="sub" id="p-source">本地离线检测 · 文案不上传</span></div>' +
            '<button type="button" class="x" id="p-close" aria-label="关闭">×</button>' +
          '</div>' +
          '<div class="plat-row"><span>平台规则</span><select id="p-platform" aria-label="选择平台规则"></select><span class="auto" id="p-plat-auto"></span></div>' +
          '<div class="plat-row"><span>行业模式</span><select id="p-industry" aria-label="选择行业模式"></select><span class="auto" id="p-industry-note"></span></div>' +
          '<div class="summary" id="p-summary"></div>' +
          '<div class="tabs">' +
            '<button type="button" class="tab active" data-tab="hits" id="tab-hits">命中明细</button>' +
            '<button type="button" class="tab" data-tab="rewrite" id="tab-rewrite">改写稿</button>' +
          '</div>' +
        '</div>' +
        '<div class="body" id="p-hits"></div>' +
        '<div class="body" id="p-rewrite" hidden></div>' +
        '<div class="foot">' +
          '<button type="button" id="p-copy-report">复制报告</button>' +
          '<button type="button" id="p-copy-rewrite">复制改写稿</button>' +
          '<a href="' + esc(REPO_URL) + '" target="_blank" rel="noopener noreferrer">网页版 ↗</a>' +
        '</div>' +
      '</aside>' +
    '</div>';

  shadow.innerHTML = shadowHtml;
  var orbEl = shadow.getElementById('orb');
  var badgeEl = shadow.getElementById('orb-badge');
  var panelEl = shadow.getElementById('panel');
  var sourceEl = shadow.getElementById('p-source');
  var summaryEl = shadow.getElementById('p-summary');
  var hitsEl = shadow.getElementById('p-hits');
  var rewriteEl = shadow.getElementById('p-rewrite');
  var tabHitsEl = shadow.getElementById('tab-hits');
  var tabRewriteEl = shadow.getElementById('tab-rewrite');
  var copyReportBtn = shadow.getElementById('p-copy-report');
  var copyRewriteBtn = shadow.getElementById('p-copy-rewrite');
  var platformSelectEl = shadow.getElementById('p-platform');
  var platformAutoEl = shadow.getElementById('p-plat-auto');
  var industrySelectEl = shadow.getElementById('p-industry');
  var industryNoteEl = shadow.getElementById('p-industry-note');

  function renderPlatformSelect() {
    if (!platformSelectEl) return;
    var html = '<option value="all">全部平台（' + engine.platformRules.length + ' 条规则）</option>';
    PLATFORMS.forEach(function (p) {
      html += '<option value="' + esc(p.id) + '">' + esc(p.short || p.name) + '</option>';
    });
    platformSelectEl.innerHTML = html;
    platformSelectEl.value = state.platform;
    if (platformAutoEl) platformAutoEl.textContent = state.autoPlatform && state.platform !== 'all' ? '已自动识别当前平台' : '';
  }

  function renderIndustrySelect() {
    if (!industrySelectEl) return;
    var html = '<option value="all">全部行业</option>';
    INDUSTRY_LIST.forEach(function (p) {
      html += '<option value="' + esc(p.id) + '">' + esc(p.short || p.name) + '</option>';
    });
    industrySelectEl.innerHTML = html;
    industrySelectEl.value = state.industry;
    if (industryNoteEl) {
      var ip = INDUSTRY_MAP[state.industry];
      industryNoteEl.textContent = ip ? (ip.name || ip.short) : '';
    }
  }

  // ---------- 渲染 ----------
  function maxLevelOf(s) {
    if (s.byLevel.high) return 'high';
    if (s.byLevel.medium) return 'medium';
    if (s.byLevel.low) return 'low';
    return 'clean';
  }

  function updateOrb() {
    var s = engine.summarize(state.matches);
    if (!state.text.trim()) {
      badgeEl.hidden = true;
      orbEl.classList.remove('risk');
      orbEl.title = '广告法违禁词检测器：在输入框输入文案，或选中文字后右键检测';
      return;
    }
    badgeEl.hidden = false;
    if (s.total > 0) {
      badgeEl.textContent = s.total > 99 ? '99+' : String(s.total);
      badgeEl.className = 'orb-badge lv-' + maxLevelOf(s);
      orbEl.classList.add('risk');
      orbEl.title = '发现 ' + s.total + ' 处风险，点击查看明细与改写稿';
    } else {
      badgeEl.textContent = '✓';
      badgeEl.className = 'orb-badge lv-clean';
      orbEl.classList.remove('risk');
      orbEl.title = '未发现命中词条，点击查看报告';
    }
  }

  function renderSummary() {
    var s = engine.summarize(state.matches);
    var ns = engine.summarize(state.nationalMatches);
    var ps = engine.summarize(state.platformMatches);
    var truncated = state.truncated ? '（文本较长，仅检测前 ' + MAX_LEN + ' 字）' : '';
    if (s.total === 0) {
      summaryEl.innerHTML = '<span class="headline clean">未发现命中词条</span>' + (truncated ? '<span class="chip low">' + esc(truncated) + '</span>' : '');
      return;
    }
    var chips = '';
    LEVEL_ORDER.forEach(function (lv) {
      var n = s.byLevel[lv] || 0;
      chips += '<span class="chip ' + lv + (n === 0 ? ' zero' : '') + '"><span class="dot"></span>' + esc(LEVEL_NAME[lv]) + ' ' + n + '</span>';
    });
    if (state.truncated) chips += '<span class="chip low">仅检测前 ' + MAX_LEN + ' 字</span>';
    summaryEl.innerHTML = '<span class="headline">命中 <span class="num">' + s.total + '</span> 处 · 广告法 ' + ns.total + ' · 平台 ' + ps.total + '</span>' + chips;
  }

  function renderHits() {
    var s = engine.summarize(state.matches);
    if (s.total === 0) {
      hitsEl.innerHTML = '<div class="empty"><b>未发现命中词条。</b><br>未命中不代表一定合规，请结合商品类别、资质、证据与具体语境复核。</div>';
      return;
    }
    var groups = engine.sortedGroups(state.matches);
    var limit = 60;
    var shown = groups.slice(0, limit);
    var html = shown.map(function (g) {
      var r = g.rule;
      var matched = g.firstMatched || g.firstText;
      var rw = engine.expandRewrite(r, matched);
      var sample = r.pattern ? '<div class="sample">正则规则 · 命中示例：<code>' + esc(matched) + '</code></div>' : '';
      if (g.firstMatched && g.firstMatched !== g.firstText) {
        sample += '<div class="sample">繁简/全角归一化后命中：<code>' + esc(g.firstMatched) + '</code></div>';
      }
      var rwLine = rw ? '<p class="rw"><span class="label">建议替换</span>「<span class="v">' + esc(rw) + '</span>」</p>' : '';
      var srcs = engine.sourcesForRule(r);
      var srcHtml = '';
      if (srcs.length) {
        srcHtml = '<div class="links"><span>来源：</span>' + srcs.map(function (src) {
          var label = esc(src.short || src.name);
          return src.url ? '<a href="' + esc(safeHref(src.url)) + '" target="_blank" rel="noopener noreferrer">' + label + ' ↗</a>' : '<span>' + label + '</span>';
        }).join('') + '</div>';
      }
      var fb = engine.buildIssueUrl(r, matched, '浏览器扩展');
      var platTag = platformTagText(r);
      var catName = (engine.categoryOf(r) || {}).name || CAT_NAME[r.category] || r.category;
      var tags = [];
      if (platTag) tags.push('平台：' + platTag);
      if (r.custom) tags.push('自定义规则');
      else if (r.industryName) tags.push('行业专项·' + r.industryName);
      var catText = catName + (tags.length ? ' · ' + tags.join(' · ') : '');
      return '' +
        '<div class="hit lv-' + r.level + (isPlatformRule(r) ? ' plat' : '') + '">' +
          '<div class="top">' +
            '<span class="badge lv-' + r.level + '">' + esc(LEVEL_NAME[r.level]) + '</span>' +
            '<span class="cat">' + esc(catText) + '</span>' +
            '<span class="count">×' + g.count + '</span>' +
          '</div>' +
          '<div class="term">' + esc(r.term) + '</div>' +
          sample +
          '<p><span class="label">改写建议</span>' + esc(engine.adviceOf(r)) + '</p>' +
          rwLine +
          '<p><span class="label">' + (isPlatformRule(r) ? '规则依据' : '法律依据') + '</span>' + esc(engine.basisOf(r)) + '</p>' +
          srcHtml +
          '<div class="actions"><a href="' + esc(fb) + '" target="_blank" rel="noopener noreferrer">误报反馈 ↗</a></div>' +
        '</div>';
    }).join('');
    if (groups.length > limit) {
      html += '<div class="more">还有 ' + (groups.length - limit) + ' 个词条未显示，请到网页版查看全部。</div>';
    }
    hitsEl.innerHTML = html;
  }

  function renderRewrite() {
    var rw = state.rewrite;
    if (!rw || !state.matches.length) {
      rewriteEl.innerHTML = '<div class="empty"><b>没有需要改写的命中词条。</b><br>改写稿由规则内置的替换建议自动生成；没有命中时与原文一致，不会改动文案。</div>';
      return;
    }
    var html = '';
    rw.segments.forEach(function (seg) {
      if (seg.kind === 'plain') {
        html += esc(seg.text);
      } else if (seg.kind === 'replaced') {
        html += '<span class="rw-ok" title="' + esc('原词：' + seg.original + ' · 规则：' + seg.rule.term) + '">' + esc(seg.text) + '</span>';
      } else {
        html += '<mark class="rw-warn" title="' + esc('暂无自动替换建议：' + seg.rule.term + '，请参考命中明细人工改写') + '">' + esc(seg.text) + '</mark>';
      }
    });
    var note = '自动替换 ' + rw.replaced + ' 处' + (rw.unresolved ? '，仍有 ' + rw.unresolved + ' 处需人工改写' : '') + '。以下为机器建议，请务必人工复核语义与事实依据。';
    rewriteEl.innerHTML = '' +
      '<div class="rw-note">' + esc(note) + '</div>' +
      '<div class="rw-box">' + html + '</div>' +
      '<div class="rw-legend"><span><span class="sw" style="background:#dcfce7;border:1px solid #86efac;"></span>已替换</span>' +
      '<span><span class="sw" style="border-bottom:2px dashed #b91c1c;"></span>需人工改写</span></div>';
  }

  function setTab(tab) {
    state.tab = tab;
    var isHits = tab === 'hits';
    hitsEl.hidden = !isHits;
    rewriteEl.hidden = isHits;
    tabHitsEl.classList.toggle('active', isHits);
    tabRewriteEl.classList.toggle('active', !isHits);
  }

  function renderPanel() {
    var sourceText = state.source ? ('来源：' + state.source + ' · 平台：' + (state.platform === 'all' ? '全部平台' : platformLabel())) : '本地离线检测 · 文案不上传';
    sourceEl.textContent = sourceText;
    renderSummary();
    renderHits();
    renderRewrite();
    var s = engine.summarize(state.matches);
    tabHitsEl.innerHTML = '命中明细' + (s.total ? '<span class="n">(' + s.total + ')</span>' : '');
    tabRewriteEl.innerHTML = '改写稿' + (state.rewrite && state.matches.length ? '<span class="n">(' + state.rewrite.replaced + '/' + state.matches.length + ')</span>' : '');
    setTab(state.tab);
    var hasText = !!state.text.trim();
    copyReportBtn.disabled = !hasText;
    copyRewriteBtn.disabled = !(hasText && state.matches.length);
  }

  function openPanel() {
    state.open = true;
    panelEl.hidden = false;
    state.tab = 'hits';
    renderPanel();
  }
  function closePanel() {
    state.open = false;
    panelEl.hidden = true;
  }

  // ---------- 核心：检测 ----------
  function runCheck(text, source, opts) {
    opts = opts || {};
    text = String(text || '');
    var truncated = text.length > MAX_LEN;
    if (truncated) text = text.slice(0, MAX_LEN);
    state.text = text;
    state.source = source || '';
    state.truncated = truncated;
    state.platform = state.platform || 'all';
    state.matches = engine.findAll(text, {
      platforms: state.platform === 'all' ? [] : [state.platform],
      industry: state.industry === 'all' ? '' : state.industry
    });
    state.nationalMatches = state.matches.filter(function (m) { return m.scope !== 'platform'; });
    state.platformMatches = state.matches.filter(function (m) { return m.scope === 'platform'; });
    state.rewrite = engine.buildRewrite(text, state.matches);
    if (platformSelectEl) platformSelectEl.value = state.platform;
    updateOrb();
    if (opts.open) openPanel();
    else if (state.open) renderPanel();
  }

  // ---------- 复制 ----------
  function fallbackCopy(text, cb) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    ta.style.top = '0';
    document.body.appendChild(ta);
    ta.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (err) { ok = false; }
    document.body.removeChild(ta);
    cb(ok);
  }
  function copyText(text, cb) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { cb(true); }, function () { fallbackCopy(text, cb); });
    } else {
      fallbackCopy(text, cb);
    }
  }
  function flashButton(btn, ok, okText, failText) {
    var old = btn.getAttribute('data-label') || btn.textContent;
    btn.setAttribute('data-label', old);
    btn.textContent = ok ? okText : failText;
    clearTimeout(btn._t);
    btn._t = setTimeout(function () { btn.textContent = btn.getAttribute('data-label'); }, 1600);
  }

  copyReportBtn.addEventListener('click', function () {
    var btn = this;
    if (!state.text.trim()) return;
    var ip = INDUSTRY_MAP[state.industry];
    copyText(engine.buildTextReport(state.text, state.nationalMatches, state.platformMatches, {
      industryName: ip ? (ip.name || ip.short || ip.id) : '',
      customRuleCount: state.customRules.length
    }), function (ok) {
      flashButton(btn, ok, '已复制 ✓', '复制失败');
    });
  });
  copyRewriteBtn.addEventListener('click', function () {
    var btn = this;
    if (!state.rewrite || !state.text.trim()) return;
    copyText(state.rewrite.text, function (ok) {
      flashButton(btn, ok, '已复制改写稿 ✓', '复制失败');
    });
  });

  // ---------- 交互 ----------
  orbEl.addEventListener('click', function () {
    if (state.open) {
      closePanel();
      return;
    }
    // 若有焦点输入框，先读取最新文案
    if (state.activeEl && document.contains(state.activeEl)) {
      var t = readEditable(state.activeEl);
      if (t.trim() && t !== state.text) runCheck(t, labelFor(state.activeEl));
    }
    openPanel();
  });
  shadow.getElementById('p-close').addEventListener('click', closePanel);
  if (platformSelectEl) {
    platformSelectEl.addEventListener('change', function () {
      state.platform = platformSelectEl.value;
      state.autoPlatform = false;
      if (platformAutoEl) platformAutoEl.textContent = '已手动切换';
      if (state.text.trim()) {
        runCheck(state.text, state.source);
      } else {
        renderPlatformSelect();
      }
    });
  }
  if (industrySelectEl) {
    industrySelectEl.addEventListener('change', function () {
      state.industry = industrySelectEl.value;
      renderIndustrySelect();
      if (state.text.trim()) runCheck(state.text, state.source);
    });
  }
  tabHitsEl.addEventListener('click', function () { setTab('hits'); });
  tabRewriteEl.addEventListener('click', function () { setTab('rewrite'); });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && state.open) closePanel();
  }, true);

  // ---------- 监听网页编辑框 ----------
  var debounceTimer = null;
  var composing = false;

  function evTarget(e) {
    if (e.composedPath && e.composedPath().length) return e.composedPath()[0];
    return e.target;
  }
  function scheduleFrom(el, delay) {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(function () {
      if (composing) return;
      var text = readEditable(el);
      if (text === state.text && state.activeEl === el) return;
      runCheck(text, labelFor(el));
    }, delay == null ? 280 : delay);
  }

  document.addEventListener('focusin', function (e) {
    var ed = editableFrom(evTarget(e));
    if (!ed) return;
    state.activeEl = ed;
    scheduleFrom(ed, 120);
  }, true);

  document.addEventListener('input', function (e) {
    if (composing) return;
    var ed = editableFrom(evTarget(e));
    if (!ed) return;
    state.activeEl = ed;
    scheduleFrom(ed, 280);
  }, true);

  document.addEventListener('compositionstart', function (e) {
    if (editableFrom(evTarget(e))) composing = true;
  }, true);
  document.addEventListener('compositionend', function (e) {
    var ed = editableFrom(evTarget(e));
    if (!ed) return;
    composing = false;
    state.activeEl = ed;
    scheduleFrom(ed, 160);
  }, true);

  // 选中文字后右键检测（由 background.js 转发）
  if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.onMessage) {
    chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
      if (msg && msg.type === 'ADCHECK_CHECK_TEXT') {
        var text = String(msg.text || '').trim();
        if (text) {
          // 选区检测与输入框内容相互独立：清空 activeEl，避免之后点悬浮球时又读回旧输入框
          state.activeEl = null;
          runCheck(text, '选中文字', { open: true });
        }
        sendResponse({ ok: true, total: state.matches.length });
      }
      return false;
    });
  }

  // 接收扩展弹窗同步来的自定义词库（v0.5）；仅保存在本页内存，不落盘、不联网
  if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.onMessage) {
    chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
      if (!msg || msg.type !== 'adcheck:customRules') return;
      var source = Array.isArray(msg.rules) ? msg.rules : (msg.text || '');
      var parsed = window.ADCheckEngine.parseCustomRules(source);
      state.customRules = parsed.rules || [];
      engine = window.ADCheckEngine.create(window.ADCHECK_DATA, window.ADCHECK_PLATFORMS || {}, {
        industries: INDUSTRIES_DATA,
        customRules: state.customRules
      });
      if (state.text && state.text.trim()) runCheck(state.text, state.source, { open: false });
      else updateOrb();
      try { sendResponse({ ok: true, count: state.customRules.length }); } catch (err) { /* ignore */ }
    });
  }

  renderPlatformSelect();
  renderIndustrySelect();

  // 挂载（documentElement 可能尚未就绪时等待）
  function mount() {
    var parent = document.body || document.documentElement;
    if (parent) parent.appendChild(host);
  }
  if (document.body) mount();
  else document.addEventListener('DOMContentLoaded', mount, { once: true });

  // 暴露给本地测试页面使用（不影响正常网页）
  window.__ADCHECK_CONTENT_API__ = { runCheck: runCheck, openPanel: openPanel, closePanel: closePanel, state: state };
})();