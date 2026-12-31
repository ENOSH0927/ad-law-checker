'use strict';

(function () {
  var ENGINE = window.ADCheckEngine;
  var DATA = window.ADCHECK_DATA;
  var REPO_URL = (ENGINE && ENGINE.REPO_URL) || 'https://github.com/ENOSH0927/ad-law-checker';

  var $ = function (id) { return document.getElementById(id); };
  var inputEl = $('input');
  var countEl = $('count');
  var resultsEl = $('results');

  if (!ENGINE || !DATA || !Array.isArray(DATA.rules)) {
    resultsEl.innerHTML = '<div class="empty"><b>扩展资源未加载</b><br>请重新运行 python tools/build.py 并刷新扩展。</div>';
    return;
  }

  var PDATA = window.ADCHECK_PLATFORMS || {};
  var INDUSTRIES = window.ADCHECK_INDUSTRIES || { industries: [] };
  var CUSTOM_STORAGE_KEY = 'adcheck.customRules.v1';
  var engine = ENGINE.create(DATA, PDATA, { industries: INDUSTRIES });
  var LEVEL_ORDER = ['high', 'medium', 'low'];
  var LEVEL_NAME = {};
  engine.levels.forEach(function (l) { LEVEL_NAME[l.id] = l.name; });
  var PLATFORMS = engine.platforms || [];
  var PLATFORM_MAP = engine.platformMap || {};
  var INDUSTRY_LIST = engine.industries || [];
  var INDUSTRY_MAP = engine.industryMap || {};

  function isPlatformRule(rule) { return !!(rule && rule.platforms && rule.platforms.length); }
  function platformTagText(rule) {
    if (!isPlatformRule(rule)) return '';
    var names = (engine.platformsOf(rule) || []).map(function (p) { return p.short || p.name; });
    if (names.length > 3) names = names.slice(0, 3).concat(['等' + names.length + '个平台']);
    return names.join(' / ');
  }

  var state = { text: '', matches: [], nationalMatches: [], platformMatches: [], platform: 'all', industry: 'all', customRules: [], rewrite: null, tab: 'hits' };
  var MAX_LEN = 20000;

  var DEMO_TEXT = '姐妹们冲！这款「焕颜修护精华」是药妆级配方，纯天然植物萃取，7天见效，28天美白淡斑，还能根治痘痘、淡化痘印。\n' +
    '原价599，今天现价199，全网最低价，最后一天，错过再等一年！\n' +
    '无刺激、零添加，100%安全，闭眼入不踩雷～\n' +
    '（小红书种草话术：姐妹们看我主页，加我微信领福利，评论区扣1，记得点个小关小注，好评返现哦）';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }
  function safeHref(u) {
    return /^https?:\/\//i.test(String(u || '')) ? String(u) : '#';
  }

  // ---------- 静态信息 ----------
  var meta = DATA.meta || {};
  $('ver').textContent = 'v' + (meta.version || '?');
  var totalRuleCount = Number(meta.rule_count || 0) + engine.platformRules.length;
  var sub = document.querySelector('.head-text p');
  if (sub) sub.textContent = '本地离线检测 · 文案不上传 · ' + totalRuleCount + ' 条规则 · ' + INDUSTRY_LIST.length + ' 个行业模式';
  $('disclaimer').textContent = meta.disclaimer || '';
  var regexCount = engine.rules.filter(function (r) { return !!r.pattern; }).length;
  var rewriteCount = engine.rules.filter(function (r) { return !!r.rewrite; }).length;
  $('foot-stats').textContent = '广告法 ' + meta.rule_count + ' + 平台 ' + engine.platformRules.length + ' · ' + PLATFORMS.length + ' 平台 · ' + INDUSTRY_LIST.length + ' 行业';
  $('link-repo').href = REPO_URL;
  $('link-feedback').href = REPO_URL + '/issues/new/choose';

  // 平台选择
  var platformSelectEl = $('platform-select');
  var platNoteEl = $('plat-note');
  function renderPlatformSelect() {
    if (!platformSelectEl) return;
    var html = '<option value="all">全部平台（' + engine.platformRules.length + ' 条平台规则）</option>';
    PLATFORMS.forEach(function (p) {
      html += '<option value="' + esc(p.id) + '">' + esc(p.short || p.name) + '</option>';
    });
    platformSelectEl.innerHTML = html;
    platformSelectEl.value = state.platform;
    if (platNoteEl) platNoteEl.textContent = PLATFORMS.length + ' 个平台';
  }
  renderPlatformSelect();
  if (platformSelectEl) {
    platformSelectEl.addEventListener('change', function () {
      state.platform = platformSelectEl.value;
      runCheck(true);
    });
  }

  // 行业模式选择
  var industrySelectEl = $('industry-select');
  var industryNoteEl = $('industry-note');
  function renderIndustrySelect() {
    if (!industrySelectEl) return;
    var html = '<option value="all">全部行业（完整词库）</option>';
    INDUSTRY_LIST.forEach(function (p) {
      html += '<option value="' + esc(p.id) + '">' + esc(p.name || p.short || p.id) + '（' + ((p.extra_rules || []).length) + ' 条专项）</option>';
    });
    industrySelectEl.innerHTML = html;
    industrySelectEl.value = state.industry;
    if (industryNoteEl) {
      var ip = INDUSTRY_MAP[state.industry];
      industryNoteEl.textContent = ip ? (ip.short || ip.name) : (INDUSTRY_LIST.length + ' 个模式');
    }
  }
  renderIndustrySelect();
  if (industrySelectEl) {
    industrySelectEl.addEventListener('change', function () {
      state.industry = industrySelectEl.value;
      renderIndustrySelect();
      runCheck(true);
    });
  }

  // 自定义词库（v0.5）：仅保存在本机扩展弹窗，并同步到当前标签页的悬浮球检测
  var customInputEl = $('custom-input');
  var customSummaryEl = $('custom-summary');
  var customStatusEl = $('custom-status');
  var customErrorsEl = $('custom-errors');
  function makeEngine() {
    return ENGINE.create(DATA, PDATA, { industries: INDUSTRIES, customRules: state.customRules });
  }
  function showCustomErrors(errors) {
    if (!customErrorsEl) return;
    if (!errors || !errors.length) {
      customErrorsEl.hidden = true;
      customErrorsEl.textContent = '';
      return;
    }
    customErrorsEl.hidden = false;
    customErrorsEl.textContent = '未应用：' + errors.slice(0, 6).join('；');
  }
  function updateCustomUi() {
    var n = state.customRules.length;
    if (customSummaryEl) customSummaryEl.textContent = n ? ('已启用 ' + n + ' 条') : '未启用';
    if (customStatusEl) customStatusEl.textContent = n ? ('当前检测含 ' + n + ' 条自定义规则') : '';
  }
  function broadcastCustomRules() {
    if (typeof chrome === 'undefined' || !chrome.tabs || !chrome.tabs.query || !chrome.tabs.sendMessage) return;
    try {
      chrome.tabs.query({ active: true, currentWindow: true }, function (tabs) {
        if (chrome.runtime && chrome.runtime.lastError) return;
        if (!tabs || !tabs[0] || tabs[0].id == null) return;
        try {
          chrome.tabs.sendMessage(tabs[0].id, { type: 'adcheck:customRules', rules: state.customRules }, function () {
            if (chrome.runtime && chrome.runtime.lastError) { /* 当前页面没有注入检测脚本时忽略 */ }
          });
        } catch (err) { /* ignore */ }
      });
    } catch (err) { /* ignore */ }
  }
  function applyCustom(text, persist) {
    var parsed = ENGINE.parseCustomRules(String(text || ''));
    if (parsed.errors && parsed.errors.length) {
      showCustomErrors(parsed.errors);
      return false;
    }
    state.customRules = parsed.rules || [];
    showCustomErrors([]);
    engine = makeEngine();
    if (persist) {
      try {
        if (String(text || '').trim()) localStorage.setItem(CUSTOM_STORAGE_KEY, String(text || ''));
        else localStorage.removeItem(CUSTOM_STORAGE_KEY);
      } catch (err) { /* 无法写入本地存储时仍在本弹窗生效 */ }
    }
    updateCustomUi();
    broadcastCustomRules();
    if (state.text.trim()) runCheck(true);
    return true;
  }
  if (customInputEl) {
    $('btn-custom-apply').addEventListener('click', function () {
      applyCustom(customInputEl.value, true);
    });
    $('btn-custom-clear').addEventListener('click', function () {
      customInputEl.value = '';
      applyCustom('', true);
    });
    var savedCustom = '';
    try { savedCustom = localStorage.getItem(CUSTOM_STORAGE_KEY) || ''; } catch (err) { savedCustom = ''; }
    if (savedCustom) {
      customInputEl.value = savedCustom;
      var parsedSaved = ENGINE.parseCustomRules(savedCustom);
      if (parsedSaved.rules && parsedSaved.rules.length && !(parsedSaved.errors || []).length) {
        state.customRules = parsedSaved.rules;
        engine = makeEngine();
      }
    }
    updateCustomUi();
    broadcastCustomRules();
  }

  // 扩展弹窗内统一用 chrome.tabs 打开外部链接，避免弹窗被链接导航覆盖
  document.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('a[href^="http"]') : null;
    if (!a) return;
    if (typeof chrome !== 'undefined' && chrome.tabs && chrome.tabs.create) {
      e.preventDefault();
      chrome.tabs.create({ url: a.href });
    }
  });

  // ---------- 渲染 ----------
  function render() {
    var text = state.text;
    countEl.textContent = text.length + ' 字' + (text.length > MAX_LEN ? '（仅检测前 ' + MAX_LEN + ' 字）' : '');
    if (!text.trim()) {
      resultsEl.innerHTML = '<div class="empty"><b>在上方粘贴一段文案</b><br>检测结果、改写稿与审稿报告会显示在这里</div>';
      return;
    }
    var s = engine.summarize(state.matches);
    var ns = engine.summarize(state.nationalMatches);
    var ps = engine.summarize(state.platformMatches);
    var html = '';
    if (s.total === 0) {
      html += '<div class="summary"><span class="headline clean">未发现广告法或平台规则命中</span>' +
        '<span class="chip"><span class="dot"></span>未命中</span></div>';
      html += '<div class="empty" style="padding:10px 4px 6px;">未命中不代表一定合规，请结合商品类别、资质、证据与具体语境复核。</div>';
      resultsEl.innerHTML = html;
      return;
    }
    html += '<div class="summary"><span class="headline">命中 <span class="num">' + s.total + '</span> 处 · 广告法 ' + ns.total + ' · 平台 ' + ps.total + '</span>';
    LEVEL_ORDER.forEach(function (lv) {
      var n = s.byLevel[lv] || 0;
      html += '<span class="chip ' + lv + (n === 0 ? ' zero' : '') + '"><span class="dot"></span>' + esc(LEVEL_NAME[lv]) + ' ' + n + '</span>';
    });
    html += '</div>';

    html += '<div class="tabs">' +
      '<button type="button" class="tab' + (state.tab === 'hits' ? ' active' : '') + '" data-tab="hits">命中明细<span class="n">(' + s.total + ')</span></button>' +
      '<button type="button" class="tab' + (state.tab === 'rewrite' ? ' active' : '') + '" data-tab="rewrite">改写稿<span class="n">(' + state.rewrite.replaced + '/' + s.total + ')</span></button>' +
      '</div>';

    if (state.tab === 'hits') {
      var groups = engine.sortedGroups(state.matches);
      var limit = 60;
      html += groups.slice(0, limit).map(function (g) {
        var r = g.rule;
        var matched = g.firstMatched || g.firstText;
        var rw = engine.expandRewrite(r, matched);
        var sample = r.pattern ? '<p><span class="label">命中示例</span><code>' + esc(matched) + '</code></p>' : '';
        if (g.firstMatched && g.firstMatched !== g.firstText) {
          sample += '<p><span class="label">归一化命中</span><code>' + esc(g.firstMatched) + '</code></p>';
        }
        var rwLine = rw ? '<p><span class="label">建议替换</span>「<span class="rw-v">' + esc(rw) + '</span>」</p>' : '';
        var srcs = engine.sourcesForRule(r);
        var srcHtml = '';
        if (srcs.length) {
          srcHtml = '<div class="links"><span>来源：</span>' + srcs.map(function (src) {
            var label = esc(src.short || src.name);
            return src.url ? '<a href="' + esc(safeHref(src.url)) + '" target="_blank" rel="noopener noreferrer">' + label + ' ↗</a>' : '<span>' + label + '</span>';
          }).join('') + '</div>';
        }
        var fb = engine.buildIssueUrl(r, matched, '扩展弹窗');
        var tagTexts = [];
        var platTag = platformTagText(r);
        if (platTag) tagTexts.push(platTag);
        if (r.custom) tagTexts.push('自定义规则');
        else if (r.industryName) tagTexts.push('行业专项·' + r.industryName);
        var tagsHtml = tagTexts.map(function (t) { return '<span class="plat-tag">' + esc(t) + '</span>'; }).join('');
        var catHtml = esc(engine.categoryOf(r).name) + tagsHtml;
        return '<div class="hit lv-' + r.level + '">' +
          '<div class="hit-top">' +
            '<span class="badge lv-' + r.level + '">' + esc(LEVEL_NAME[r.level]) + '</span>' +
            '<span class="cat">' + catHtml + '</span>' +
            '<span class="times">×' + g.count + '</span>' +
          '</div>' +
          '<div class="term">' + esc(r.term) + '</div>' +
          sample +
          '<p><span class="label">改写建议</span>' + esc(engine.adviceOf(r)) + '</p>' +
          rwLine +
          '<p><span class="label">' + (isPlatformRule(r) ? '规则依据' : '法律依据') + '</span>' + esc(engine.basisOf(r)) + '</p>' +
          srcHtml +
          '<div class="hit-actions"><a href="' + esc(fb) + '" target="_blank" rel="noopener noreferrer">误报反馈 ↗</a></div>' +
        '</div>';
      }).join('');
      if (groups.length > limit) {
        html += '<div class="more">还有 ' + (groups.length - limit) + ' 个词条未显示，请到网页版查看全部。</div>';
      }
    } else {
      html += renderRewriteHtml();
    }
    resultsEl.innerHTML = html;
  }

  function renderRewriteHtml() {
    var rw = state.rewrite;
    var note = '自动替换 ' + rw.replaced + ' 处' + (rw.unresolved ? '，仍有 ' + rw.unresolved + ' 处需人工改写' : '') +
      '。以下为机器建议，请务必人工复核语义与事实依据。';
    var body = '';
    rw.segments.forEach(function (seg) {
      if (seg.kind === 'plain') {
        body += esc(seg.text);
      } else if (seg.kind === 'replaced') {
        body += '<span class="rw-ok" title="' + esc('原词：' + seg.original + ' · 规则：' + seg.rule.term) + '">' + esc(seg.text) + '</span>';
      } else {
        body += '<mark class="rw-warn" title="' + esc('暂无自动替换建议：' + seg.rule.term + '，请参考命中明细人工改写') + '">' + esc(seg.text) + '</mark>';
      }
    });
    return '<div class="rw-note">' + esc(note) + '</div>' +
      '<div class="rw-box">' + body + '</div>' +
      '<div class="rw-legend"><span><span class="sw" style="background:#dcfce7;border:1px solid #86efac;"></span>已替换</span>' +
      '<span><span class="sw" style="border-bottom:2px dashed #b91c1c;"></span>需人工改写</span></div>' +
      '<div class="rw-tools"><button type="button" class="btn" id="btn-copy-rewrite">复制改写稿</button>' +
      '<button type="button" class="btn" id="btn-copy-report2">复制完整报告</button></div>';
  }

  // ---------- 核心检测 ----------
  var timer = null;
  function runCheck(immediate) {
    clearTimeout(timer);
    var go = function () {
      var text = inputEl.value || '';
      state.text = text.length > MAX_LEN ? text.slice(0, MAX_LEN) : text;
      state.matches = engine.findAll(state.text, {
        platforms: state.platform === 'all' ? [] : [state.platform],
        industry: state.industry === 'all' ? '' : state.industry
      });
      state.nationalMatches = state.matches.filter(function (m) { return m.scope !== 'platform'; });
      state.platformMatches = state.matches.filter(function (m) { return m.scope === 'platform'; });
      state.rewrite = engine.buildRewrite(state.text, state.matches);
      if (!state.matches.length) state.tab = 'hits';
      render();
    };
    if (immediate) go();
    else timer = setTimeout(go, 140);
  }

  inputEl.addEventListener('input', function () { runCheck(false); });
  inputEl.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      runCheck(true);
    }
  });
  $('btn-check').addEventListener('click', function () { runCheck(true); });
  $('btn-clear').addEventListener('click', function () {
    inputEl.value = '';
    runCheck(true);
    inputEl.focus();
  });
  $('btn-demo').addEventListener('click', function () {
    inputEl.value = DEMO_TEXT;
    state.tab = 'hits';
    runCheck(true);
    inputEl.focus();
  });

  // 结果区：切换 tab
  resultsEl.addEventListener('click', function (e) {
    var tabBtn = e.target.closest ? e.target.closest('.tab') : null;
    if (tabBtn) {
      state.tab = tabBtn.getAttribute('data-tab');
      render();
      return;
    }
    var copyRw = e.target.closest ? e.target.closest('#btn-copy-rewrite') : null;
    if (copyRw) {
      copyWithFeedback(copyRw, state.rewrite ? state.rewrite.text : '', '已复制改写稿 ✓');
      return;
    }
    var copyRep = e.target.closest ? e.target.closest('#btn-copy-report2') : null;
    if (copyRep) {
      copyWithFeedback(copyRep, engine.buildTextReport(state.text, state.nationalMatches, state.platformMatches, reportOpts()), '已复制报告 ✓');
    }
  });

  function fallbackCopy(text, cb) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (err) { ok = false; }
    document.body.removeChild(ta);
    cb(ok);
  }
  function copyWithFeedback(btn, text, okText) {
    if (!text) return;
    var old = btn.getAttribute('data-label') || btn.textContent;
    btn.setAttribute('data-label', old);
    var done = function (ok) {
      btn.textContent = ok ? okText : '复制失败，请手动复制';
      clearTimeout(btn._t);
      btn._t = setTimeout(function () { btn.textContent = btn.getAttribute('data-label'); }, 1600);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, function () { fallbackCopy(text, done); });
    } else {
      fallbackCopy(text, done);
    }
  }

  function reportOpts() {
    var ip = INDUSTRY_MAP[state.industry];
    return {
      industryName: ip ? (ip.name || ip.short || ip.id) : '',
      customRuleCount: state.customRules.length
    };
  }

  $('btn-copy-report').addEventListener('click', function () {
    if (!state.text.trim()) { flashHint(this, '请先输入文案'); return; }
    copyWithFeedback(this, engine.buildTextReport(state.text, state.nationalMatches, state.platformMatches, reportOpts()), '已复制 ✓');
  });

  function flashHint(btn, msg) {
    var old = btn.getAttribute('data-label') || btn.textContent;
    btn.setAttribute('data-label', old);
    btn.textContent = msg;
    clearTimeout(btn._t);
    btn._t = setTimeout(function () { btn.textContent = btn.getAttribute('data-label'); }, 1600);
  }

  $('btn-download').addEventListener('click', function () {
    var btn = this;
    if (!state.text.trim()) { flashHint(btn, '请先输入文案'); return; }
    var now = new Date();
    var stamp = now.getFullYear() + ('0' + (now.getMonth() + 1)).slice(-2) + ('0' + now.getDate()).slice(-2);
    var platformNames = state.platform === 'all' ? ['全部平台'] : [(PLATFORM_MAP[state.platform] || {}).name || state.platform];
    var md = engine.buildMarkdownReport(state.text, state.nationalMatches, {
      generatedAt: stamp,
      platformMatches: state.platformMatches,
      platformNames: platformNames,
      industryName: reportOpts().industryName,
      customRuleCount: reportOpts().customRuleCount
    });
    var blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'adcheck-report-' + stamp + '.md';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
    flashHint(btn, '已下载 ✓');
  });

  // ?demo=1 便于截图 / 演示
  try {
    var params = new URLSearchParams(window.location.search);
    if (params.get('demo') === '1') {
      inputEl.value = DEMO_TEXT;
      runCheck(true);
    } else {
      render();
    }
  } catch (err) {
    render();
  }
})();