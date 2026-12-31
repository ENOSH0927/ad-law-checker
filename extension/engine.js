/* 自动生成文件：源文件见仓库，请勿手改；修改后运行 python tools/build.py 同步。 */
/* 广告法违禁词检测器 · 共享匹配引擎（网页版 / 浏览器插件 / Node 测试共用）
 * 唯一源文件：src/engine.js
 * 由 tools/build.py 同步到 index.html 的内嵌块与 extension/engine.js，请勿手改副本。
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.ADCheckEngine = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  var LEVEL_WEIGHT = { high: 3, medium: 2, low: 1 };
  var LEVEL_ORDER = ['high', 'medium', 'low'];
  var REPO_URL = 'https://github.com/ENOSH0927/ad-law-checker';

  function create(data, platformData, options) {
    if (!data || !Array.isArray(data.rules)) throw new Error('词库数据格式不正确');
    options = options || {};
    var meta = data.meta || {};

    // ---------- 文本归一化（v0.4：繁简 / 异体 / 全角 → 扫描归一化文本，结果映射回原文） ----------
    // 浏览器端 / 扩展加载 vendor/opencc-js/t2cn.js 后全局存在 OpenCC；Node 调用方可通过
    // options.opencc 传入，或用 options.convert 直接传入自定义转换函数；options.normalize=false 可关闭。
    var normalizationEnabled = options.normalize !== false;
    var converter = null;
    var normalizerName = '';
    if (normalizationEnabled) {
      if (typeof options.convert === 'function') {
        converter = options.convert;
        normalizerName = options.normalizerName || '自定义归一化 + 全角转半角';
      } else {
        var oc = options.opencc;
        if (!oc && typeof globalThis !== 'undefined' && globalThis.OpenCC) oc = globalThis.OpenCC;
        if (oc && typeof oc.Converter === 'function') {
          try {
            converter = oc.Converter({ from: 't', to: 'cn' });
            normalizerName = 'opencc-js 繁简转换 + 全角转半角';
          } catch (err) { converter = null; }
        }
      }
      if (!normalizerName) normalizerName = '全角转半角归一化';
    }
    var levels = data.levels || [];
    var categories = data.categories || [];
    var rules = data.rules || [];
    var levelMap = {}, catMap = {}, sourceMap = {};
    levels.forEach(function (l) { levelMap[l.id] = l; });
    categories.forEach(function (c) { catMap[c.id] = c; });
    (meta.sources || []).forEach(function (s) { if (s && s.id) sourceMap[s.id] = s; });

    // ---------- 平台规则数据（v0.3 可选） ----------
    platformData = platformData || {};
    var platformMeta = platformData.meta || {};
    var platforms = platformData.platforms || [];
    var platformCategories = platformData.categories || [];
    var platformRules = platformData.rules || [];
    var platformSources = platformData.sources || [];
    var platformMap = {}, platformCatMap = {}, platformSourceMap = {};
    platforms.forEach(function (p) { if (p && p.id) platformMap[p.id] = p; });
    platformCategories.forEach(function (c) { if (c && c.id) platformCatMap[c.id] = c; });
    platformSources.forEach(function (s) { if (s && s.id) platformSourceMap[s.id] = s; });

    // ---------- 预编译规则 ----------
    var compiled = rules.map(function (rule) {
      var isRegex = !!rule.pattern;
      return {
        rule: rule,
        isRegex: isRegex,
        re: isRegex ? new RegExp(rule.pattern, 'gi') : null,
        lower: isRegex ? '' : String(rule.term).toLowerCase(),
        excludeRe: rule.exclude ? new RegExp(rule.exclude, 'i') : null
      };
    });
    var pCompiled = platformRules.map(function (rule) {
      var isRegex = !!rule.pattern;
      return {
        rule: rule,
        isRegex: isRegex,
        re: isRegex ? new RegExp(rule.pattern, 'gi') : null,
        lower: isRegex ? '' : String(rule.term).toLowerCase(),
        excludeRe: rule.exclude ? new RegExp(rule.exclude, 'i') : null
      };
    });

    // ---------- 句子级语境识别（可选：data.context，与 cli/adcheck.py 保持一致） ----------
    var contextCfg = null;
    if (data.context && Array.isArray(data.context.signals) && data.context.signals.length) {
      var ctxCats = {};
      (data.context.categories || []).forEach(function (c) { ctxCats[c] = true; });
      contextCfg = {
        cats: ctxCats,
        guardRe: data.context.guard ? new RegExp(data.context.guard, 'i') : null,
        signals: data.context.signals.map(function (s) {
          return {
            id: s.id,
            label: s.label || s.id,
            all: (s.sentence_all || []).map(function (p) { return new RegExp(p, 'i'); }),
            any: (s.sentence_any || []).map(function (p) { return new RegExp(p, 'i'); }),
            before: s.near_before ? new RegExp(s.near_before, 'i') : null
          };
        })
      };
    }
    var SENTENCE_DELIMS = '。！？!?；;\n\r';
    var CLAUSE_DELIMS = '，,'; // guard 与 near_before 以逗号分句为界（句级标记仍看整句）
    var CONTEXT_PREFIX_WINDOW = 32; // near_before 只匹配候选之前至多 32 个字符（不跨分句）

    // 按句末标点 / 换行切分文本，返回各句 [start, end]（标点归入前一句，覆盖全文）
    function sentenceSpans(text) {
      var spans = [], start = 0, i;
      for (i = 0; i < text.length; i++) {
        if (SENTENCE_DELIMS.indexOf(text.charAt(i)) !== -1) { spans.push([start, i + 1]); start = i + 1; }
      }
      if (start < text.length) spans.push([start, text.length]);
      return spans;
    }

    // 把句子 [sStart, sEnd) 按中英文逗号切分为分句，返回各分句 [start, end]（不含逗号本身）
    function clauseSpans(text, sStart, sEnd) {
      var spans = [], start = sStart, i;
      for (i = sStart; i < sEnd; i++) {
        if (CLAUSE_DELIMS.indexOf(text.charAt(i)) !== -1) { spans.push([start, i]); start = i + 1; }
      }
      spans.push([start, sEnd]);
      return spans;
    }

    function sentenceBounds(spans, pos) {
      var lo = 0, hi = spans.length - 1, ans = 0;
      while (lo <= hi) {
        var mid = (lo + hi) >> 1;
        if (spans[mid][0] <= pos) { ans = mid; lo = mid + 1; } else { hi = mid - 1; }
      }
      return spans[ans];
    }

    // 按句子缓存：返回句子级条件满足的信号数组与该句的逗号分句列表（不含 guard 判断）
    function contextSentence(scanText, sStart, sEnd, cache) {
      var key = sStart + ':' + sEnd;
      if (Object.prototype.hasOwnProperty.call(cache, key)) return cache[key];
      var sentence = scanText.slice(sStart, sEnd);
      var matched = [];
      for (var si = 0; si < contextCfg.signals.length; si++) {
        var sig = contextCfg.signals[si], ok = true, k;
        for (k = 0; k < sig.all.length; k++) {
          if (!sig.all[k].test(sentence)) { ok = false; break; }
        }
        if (!ok) continue;
        if (sig.any.length) {
          var anyHit = false;
          for (k = 0; k < sig.any.length; k++) {
            if (sig.any[k].test(sentence)) { anyHit = true; break; }
          }
          if (!anyHit) continue;
        }
        matched.push(sig);
      }
      var entry = { signals: matched, clauses: clauseSpans(scanText, sStart, sEnd) };
      cache[key] = entry;
      return entry;
    }

    function contextSignal(rule, scanText, start, spans, cache) {
      if (!contextCfg || !contextCfg.cats[rule.category]) return null;
      var b = sentenceBounds(spans, start);
      var entry = contextSentence(scanText, b[0], b[1], cache);
      if (!entry.signals.length) return null;
      var c = sentenceBounds(entry.clauses, start);
      if (contextCfg.guardRe && contextCfg.guardRe.test(scanText.slice(c[0], c[1]))) return null;
      var prefix = scanText.slice(Math.max(c[0], start - CONTEXT_PREFIX_WINDOW), start);
      for (var si = 0; si < entry.signals.length; si++) {
        var sig = entry.signals[si];
        if (sig.before && !sig.before.test(prefix)) continue;
        return sig;
      }
      return null;
    }

    // 全角字母 / 数字 / 常见符号 → 半角；保留中文全角标点（，。！？：；（）等），避免改变正则规则的排除语境
    var FULLWIDTH_MAP = {
      '\uFF05': '%', '\uFF0B': '+', '\uFF0D': '-', '\uFF0E': '.', '\uFF0F': '/',
      '\uFF1D': '=', '\uFF04': '$', '\uFF06': '&', '\uFF1C': '<', '\uFF1E': '>',
      '\uFF20': '@', '\uFF3F': '_', '\u3000': ' '
    };
    function normalizeWidthChar(c) {
      if (!c) return c;
      var cp = c.charCodeAt(0);
      if ((cp >= 0xFF10 && cp <= 0xFF19) || (cp >= 0xFF21 && cp <= 0xFF3A) || (cp >= 0xFF41 && cp <= 0xFF5A)) {
        return String.fromCharCode(cp - 0xFEE0);
      }
      if (Object.prototype.hasOwnProperty.call(FULLWIDTH_MAP, c)) return FULLWIDTH_MAP[c];
      return c;
    }

    // ---------- 文本归一化 ----------
    // 返回 { text, startMap, endMap }：text 为归一化后的扫描文本；startMap/endMap 以 UTF-16 码元为单位，
    // 把归一化文本中的位置映射回原文位置（例如「全網最低價」→「全网最低价」、「１００％」→「100%」）。
    function normalizeText(text) {
      text = String(text || '');
      if (!text) return { text: '', startMap: null, endMap: null };
      var orig = Array.from(text);
      var n = orig.length;
      var origStart = new Array(n), origEnd = new Array(n);
      var pos = 0, i, k;
      for (i = 0; i < n; i++) { origStart[i] = pos; pos += orig[i].length; origEnd[i] = pos; }

      var simp;
      if (converter) {
        var converted = null;
        try { converted = converter(text); } catch (err) { converted = null; }
        if (converted == null || converted === text) {
          simp = orig;
        } else {
          var conv = Array.from(converted);
          if (conv.length === n) {
            simp = conv;
          } else {
            // 极少数情况下整段转换改变了码点数量（如异体字 ↔ 扩展区汉字）：退回逐字转换，保证位置映射稳定
            simp = new Array(n);
            for (i = 0; i < n; i++) {
              var one;
              try { one = converter(orig[i]); } catch (err) { one = orig[i]; }
              var oneChars = Array.from(one || '');
              simp[i] = oneChars.length === 1 ? oneChars[0] : orig[i];
            }
          }
        }
      } else {
        simp = orig;
      }

      var out = '';
      var startMap = [], endMap = [];
      for (i = 0; i < n; i++) {
        var c = simp[i];
        var nf = normalizeWidthChar(c);
        if (!nf) nf = c;
        out += nf;
        for (k = 0; k < nf.length; k++) { startMap.push(origStart[i]); endMap.push(origEnd[i]); }
      }
      return { text: out, startMap: startMap, endMap: endMap };
    }

    var normCacheRaw = null, normCacheVal = null;
    function getNormalized(text) {
      if (normCacheRaw === text && normCacheVal) return normCacheVal;
      normCacheRaw = text;
      normCacheVal = normalizeText(text);
      return normCacheVal;
    }

    // ---------- 核心匹配引擎（与 cli/adcheck.py 保持一致） ----------
    function scan(text, opts, list) {
      opts = opts || {};
      if (!text) return [];
      var useNorm = normalizationEnabled && opts.normalize !== false;
      var norm = useNorm ? getNormalized(text) : null;
      var scanText = norm ? norm.text : text;
      if (!scanText) return [];
      var minWeight = LEVEL_WEIGHT[opts.minLevel || 'low'] || 1;
      var catSet = null;
      if (opts.categories && opts.categories.length) {
        catSet = {};
        opts.categories.forEach(function (c) { catSet[c] = true; });
      }
      var platformSet = null;
      if (opts.platforms && opts.platforms.length) {
        platformSet = {};
        opts.platforms.forEach(function (p) { platformSet[p] = true; });
      }
      var lowerText = scanText.toLowerCase();
      var candidates = [];
      var i, c, idx, from, m, re;

      for (i = 0; i < list.length; i++) {
        c = list[i];
        if (LEVEL_WEIGHT[c.rule.level] < minWeight) continue;
        if (catSet && !catSet[c.rule.category]) continue;
        if (platformSet && c.rule.platforms) {
          var applies = false;
          for (var pi = 0; pi < c.rule.platforms.length; pi++) {
            if (platformSet[c.rule.platforms[pi]]) { applies = true; break; }
          }
          if (!applies) continue;
        }
        if (!c.isRegex) {
          if (!c.lower) continue;
          from = 0;
          while ((idx = lowerText.indexOf(c.lower, from)) !== -1) {
            candidates.push({ start: idx, end: idx + c.lower.length, rule: c.rule, excludeRe: c.excludeRe });
            from = idx + c.lower.length;
          }
        } else {
          re = new RegExp(c.re.source, c.re.flags);
          while ((m = re.exec(scanText)) !== null) {
            if (m[0].length === 0) { re.lastIndex++; continue; }
            candidates.push({ start: m.index, end: m.index + m[0].length, rule: c.rule, excludeRe: c.excludeRe });
          }
        }
      }

      // 排除语境白名单（如“最高人民法院”“第一时间”）与句子级语境识别（data.context）
      var ctxSpans = contextCfg ? sentenceSpans(scanText) : null;
      var ctxCache = {};
      var kept = [];
      for (i = 0; i < candidates.length; i++) {
        var cand = candidates[i];
        if (cand.excludeRe) {
          var ctx = scanText.slice(Math.max(0, cand.start - 10), Math.min(scanText.length, cand.end + 12));
          if (cand.excludeRe.test(ctx)) continue;
        }
        if (ctxSpans && contextSignal(cand.rule, scanText, cand.start, ctxSpans, ctxCache)) continue;
        kept.push(cand);
      }

      // 重叠消解：优先保留更长、等级更高的命中
      kept.sort(function (a, b) {
        var la = a.end - a.start, lb = b.end - b.start;
        if (lb !== la) return lb - la;
        var wa = LEVEL_WEIGHT[a.rule.level], wb = LEVEL_WEIGHT[b.rule.level];
        if (wb !== wa) return wb - wa;
        return a.start - b.start;
      });
      var chosen = [];
      for (i = 0; i < kept.length; i++) {
        var item = kept[i];
        var overlap = false;
        for (var j = 0; j < chosen.length; j++) {
          if (item.start < chosen[j].end && item.end > chosen[j].start) { overlap = true; break; }
        }
        if (!overlap) chosen.push(item);
      }
      chosen.sort(function (a, b) { return a.start - b.start; });
      chosen.forEach(function (h) {
        var ns = h.start, ne = h.end;
        var matched = scanText.slice(ns, ne);
        if (norm) { h.start = norm.startMap[ns]; h.end = norm.endMap[ne - 1]; }
        h.text = text.slice(h.start, h.end);
        h.matchedText = matched;
        if (matched !== h.text) h.normalized = true;
      });
      return chosen;
    }

    function findMatches(text, opts) {
      return scan(text, opts, compiled);
    }

    function findPlatformMatches(text, opts) {
      if (!pCompiled.length) return [];
      return scan(text, opts, pCompiled);
    }

    // 同时检测广告法规则与平台规则，并消解两类规则之间的位置重叠
    function findAll(text, opts) {
      var nat = findMatches(text, opts);
      var plat = findPlatformMatches(text, opts);
      nat.forEach(function (m) { m.scope = 'national'; });
      plat.forEach(function (m) { m.scope = 'platform'; });
      var all = nat.concat(plat);
      if (!plat.length || !nat.length) {
        return all.sort(function (a, b) { return a.start - b.start; });
      }
      var sorted = all.slice().sort(function (a, b) {
        var la = a.end - a.start, lb = b.end - b.start;
        if (lb !== la) return lb - la;
        var wa = LEVEL_WEIGHT[a.rule.level], wb = LEVEL_WEIGHT[b.rule.level];
        if (wb !== wa) return wb - wa;
        if (a.start !== b.start) return a.start - b.start;
        if (a.scope !== b.scope) return a.scope === 'national' ? -1 : 1;
        return 0;
      });
      var chosen = [];
      for (var i = 0; i < sorted.length; i++) {
        var item = sorted[i];
        var overlap = false;
        for (var j = 0; j < chosen.length; j++) {
          if (item.start < chosen[j].end && item.end > chosen[j].start) { overlap = true; break; }
        }
        if (!overlap) chosen.push(item);
      }
      chosen.sort(function (a, b) { return a.start - b.start; });
      return chosen;
    }

    function summarize(matches) {
      var byLevel = { high: 0, medium: 0, low: 0 };
      var byCategory = {};
      var rulesSeen = {};
      matches.forEach(function (m) {
        byLevel[m.rule.level] = (byLevel[m.rule.level] || 0) + 1;
        byCategory[m.rule.category] = (byCategory[m.rule.category] || 0) + 1;
        rulesSeen[m.rule.id] = true;
      });
      return {
        total: matches.length,
        uniqueRules: Object.keys(rulesSeen).length,
        categoryCount: Object.keys(byCategory).length,
        byLevel: byLevel,
        byCategory: byCategory
      };
    }

    // ---------- 规则元信息 ----------
    function categoryOf(rule) {
      return catMap[rule.category] || platformCatMap[rule.category] || { id: rule.category, name: rule.category, advice: '', basis: '', source_ids: [] };
    }
    function levelOf(rule) {
      return levelMap[rule.level] || { id: rule.level, name: rule.level };
    }
    function adviceOf(rule) { return rule.advice || categoryOf(rule).advice || ''; }
    function basisOf(rule) { return rule.basis || categoryOf(rule).basis || ''; }
    function rewriteOf(rule) { return typeof rule.rewrite === 'string' ? rule.rewrite : ''; }
    function exemptionOf(rule) { return categoryOf(rule).exemption || ''; }

    function sourceById(id) { return sourceMap[id] || platformSourceMap[id] || null; }

    function sourcesForRule(rule) {
      var cat = categoryOf(rule);
      var ids = (rule.source_ids && rule.source_ids.length) ? rule.source_ids : (cat.source_ids || []);
      var out = [];
      ids.forEach(function (id) {
        var s = sourceMap[id] || platformSourceMap[id];
        if (s) out.push(s);
      });
      return out;
    }

    function platformsOf(rule) {
      var out = [];
      (rule.platforms || []).forEach(function (id) {
        if (platformMap[id]) out.push(platformMap[id]);
      });
      return out;
    }

    function platformRulesFor(platformIds) {
      if (!platformIds || !platformIds.length) return platformRules.slice();
      var set = {};
      platformIds.forEach(function (id) { set[id] = true; });
      return platformRules.filter(function (rule) {
        return (rule.platforms || []).some(function (id) { return set[id]; });
      });
    }

    // 支持 rewrite 模板中的 $1…$9（从正则规则命中文本里取捕获组）
    function expandRewrite(rule, matchedText) {
      var tpl = rewriteOf(rule);
      if (!tpl || !rule.pattern || tpl.indexOf('$') === -1) return tpl;
      try {
        var re = new RegExp(rule.pattern, 'i');
        var mm = re.exec(matchedText || '');
        if (mm) {
          tpl = tpl.replace(/\$(\d)/g, function (_, n) {
            var v = mm[Number(n)];
            return v == null ? '' : v;
          });
        }
      } catch (err) { /* ignore */ }
      return tpl;
    }

    // ---------- 改写稿 ----------
    function buildRewrite(text, matches) {
      text = text || '';
      matches = matches || [];
      var segments = [];
      var out = '';
      var pos = 0;
      var replaced = 0;
      var unresolved = 0;
      var replacedRules = {}, unresolvedRules = {};

      matches.forEach(function (m) {
        if (m.start < pos) return;
        if (m.start > pos) {
          var plain = text.slice(pos, m.start);
          segments.push({ kind: 'plain', text: plain });
          out += plain;
        }
        var rw = expandRewrite(m.rule, m.matchedText || m.text);
        if (rw) {
          segments.push({ kind: 'replaced', text: rw, original: m.text, rule: m.rule });
          out += rw;
          replaced++;
          replacedRules[m.rule.id] = true;
        } else {
          segments.push({ kind: 'unresolved', text: m.text, original: m.text, rule: m.rule });
          out += m.text;
          unresolved++;
          unresolvedRules[m.rule.id] = true;
        }
        pos = m.end;
      });
      if (pos < text.length) {
        var tail = text.slice(pos);
        segments.push({ kind: 'plain', text: tail });
        out += tail;
      }
      return {
        text: out,
        replaced: replaced,
        unresolved: unresolved,
        replacedRules: Object.keys(replacedRules).length,
        unresolvedRules: Object.keys(unresolvedRules).length,
        segments: segments
      };
    }

    // ---------- 按词条聚合 ----------
    function groupByRule(matches) {
      var groups = {};
      matches.forEach(function (m, idx) {
        var id = m.rule.id;
        if (!groups[id]) groups[id] = { rule: m.rule, count: 0, firstIndex: idx, firstText: m.text, firstMatched: m.matchedText || m.text, starts: [] };
        groups[id].count++;
        groups[id].starts.push(m.start);
      });
      return Object.keys(groups).map(function (k) { return groups[k]; });
    }

    function sortedGroups(matches) {
      return groupByRule(matches).sort(function (a, b) {
        var wa = LEVEL_WEIGHT[a.rule.level], wb = LEVEL_WEIGHT[b.rule.level];
        if (wb !== wa) return wb - wa;
        return a.firstIndex - b.firstIndex;
      });
    }

    // ---------- 反馈链接 ----------
    function buildIssueUrl(rule, snippet, channel) {
      var params = [
        'template=false-positive.yml',
        'title=' + encodeURIComponent('[误报] ' + rule.id + ' ' + rule.term),
        'rule-id=' + encodeURIComponent(rule.id),
        'term=' + encodeURIComponent(rule.term),
        'snippet=' + encodeURIComponent(String(snippet || '').slice(0, 160)),
        'channel=' + encodeURIComponent(channel || '网页版')
      ];
      return REPO_URL + '/issues/new?' + params.join('&');
    }

    // ---------- 纯文本报告（复制到聊天/文档） ----------
    function buildTextReport(text, matches, platformMatches) {
      var s = summarize(matches);
      var hasPlatform = Array.isArray(platformMatches);
      var ps = hasPlatform ? summarize(platformMatches) : null;
      var lines = [];
      lines.push('【广告法违禁词检测报告】');
      lines.push('原文 ' + text.length + ' 字 · 广告法命中 ' + s.total + ' 处（高风险 ' + s.byLevel.high + ' / 中风险 ' + s.byLevel.medium + ' / 提示 ' + s.byLevel.low + '）');
      if (hasPlatform) {
        lines.push('平台规则命中 ' + ps.total + ' 处（高风险 ' + ps.byLevel.high + ' / 中风险 ' + ps.byLevel.medium + ' / 提示 ' + ps.byLevel.low + '）');
      }
      lines.push('');
      var groups = sortedGroups(matches);
      if (groups.length === 0) {
        lines.push('【广告法命中】未发现命中词条。');
      } else {
        groups.forEach(function (g) {
          var r = g.rule;
          lines.push('[' + levelOf(r).name + '] ' + r.term + ' · ' + categoryOf(r).name + ' ×' + g.count + '（' + r.id + '）');
          lines.push('  建议：' + adviceOf(r));
          var rw = expandRewrite(r, g.firstMatched || g.firstText);
          if (rw) lines.push('  可替换为：' + rw);
          lines.push('  依据：' + basisOf(r));
          var srcs = sourcesForRule(r);
          if (srcs.length) lines.push('  来源：' + srcs.map(function (x) { return x.short || x.name; }).join('、'));
        });
      }
      if (hasPlatform) {
        lines.push('');
        var pGroups = sortedGroups(platformMatches);
        if (pGroups.length === 0) {
          lines.push('【平台规则命中】未发现命中词条。');
        } else {
          lines.push('【平台规则命中】');
          pGroups.forEach(function (g) {
            var r = g.rule;
            var plats = platformsOf(r).map(function (p) { return p.name; }).join(' / ');
            lines.push('[平台规则·' + levelOf(r).name + '] ' + r.term + ' · ' + categoryOf(r).name + ' ×' + g.count + '（' + r.id + '）');
            if (plats) lines.push('  适用平台：' + plats);
            lines.push('  建议：' + adviceOf(r));
            var rw = expandRewrite(r, g.firstMatched || g.firstText);
            if (rw) lines.push('  可替换为：' + rw);
            lines.push('  依据：' + basisOf(r));
            var srcs = sourcesForRule(r);
            if (srcs.length) lines.push('  来源：' + srcs.map(function (x) { return x.short || x.name; }).join('、'));
          });
        }
      }
      lines.push('');
      lines.push('声明：本结果仅作文案自查参考，不构成法律意见，不能替代监管部门认定或执业律师意见。');
      lines.push('由「广告法违禁词检测器」本地离线生成 · ' + (meta.repo || REPO_URL));
      return lines.join('\n');
    }

    function mdEscape(s) {
      return String(s == null ? '' : s).replace(/\|/g, '\\|').replace(/\r?\n/g, ' ');
    }

    // ---------- Markdown 审稿报告（可下载、可贴进 PR/文档） ----------
    function buildMarkdownReport(text, matches, opts) {
      opts = opts || {};
      var hasPlatform = Array.isArray(opts.platformMatches);
      var platformMatches = hasPlatform ? opts.platformMatches : [];
      var s = summarize(matches);
      var ps = hasPlatform ? summarize(platformMatches) : null;
      var groups = sortedGroups(matches);
      var pGroups = sortedGroups(platformMatches);
      var rw = buildRewrite(text, matches);
      var prw = buildRewrite(text, platformMatches);
      var lines = [];
      lines.push('# 广告法违禁词检测报告');
      lines.push('');
      lines.push('- 原文：' + text.length + ' 字');
      lines.push('- 广告法命中：' + s.total + ' 处（高风险 ' + s.byLevel.high + ' / 中风险 ' + s.byLevel.medium + ' / 提示 ' + s.byLevel.low + '）');
      if (hasPlatform) {
        lines.push('- 平台规则命中：' + ps.total + ' 处（高风险 ' + ps.byLevel.high + ' / 中风险 ' + ps.byLevel.medium + ' / 提示 ' + ps.byLevel.low + '）');
        if (opts.platformNames && opts.platformNames.length) {
          lines.push('- 检测平台：' + (Array.isArray(opts.platformNames) ? opts.platformNames.join('、') : String(opts.platformNames)));
        }
      }
      lines.push('- 涉及：' + s.uniqueRules + ' 个广告法词条、' + s.categoryCount + ' 个类目' +
        (hasPlatform ? '；' + ps.uniqueRules + ' 个平台规则、' + ps.categoryCount + ' 个平台类目' : ''));
      lines.push('- 工具：广告法违禁词检测器 v' + (meta.version || '?') + '（本地离线运行，文案不上传）');
      lines.push('');
      lines.push('## 广告法命中明细');
      lines.push('');
      if (groups.length === 0) {
        lines.push('未发现广告法命中词条。未命中不代表一定合规，请结合商品类别、资质与语境复核。');
      } else {
        lines.push('| 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 法律依据 |');
        lines.push('| --- | --- | --- | --- | --- | --- | --- |');
        groups.forEach(function (g) {
          var r = g.rule;
          var rwText = expandRewrite(r, g.firstMatched || g.firstText);
          lines.push('| ' + [
            levelOf(r).name,
            mdEscape(r.term),
            mdEscape(categoryOf(r).name),
            '×' + g.count,
            rwText ? mdEscape(rwText) : '—',
            mdEscape(adviceOf(r)),
            mdEscape(basisOf(r))
          ].join(' | ') + ' |');
        });
        if (opts.includeRewriteDraft !== false) {
          lines.push('');
          lines.push('## 改写稿（机器建议）');
          lines.push('');
          lines.push('> 自动替换 ' + rw.replaced + ' 处，仍有 ' + rw.unresolved + ' 处需人工改写；自动替换仅供参考，请务必人工复核语义与事实依据。');
          lines.push('');
          lines.push('```text');
          lines.push(rw.text);
          lines.push('```');
        }
      }
      if (hasPlatform) {
        lines.push('');
        lines.push('## 平台规则命中明细');
        lines.push('');
        if (pGroups.length === 0) {
          lines.push('未发现平台规则命中词条。不同平台规则会持续调整，请以平台最新公示为准。');
        } else {
          lines.push('| 平台 | 等级 | 词条 | 类目 | 次数 | 建议替换 | 改写建议 | 规则依据 |');
          lines.push('| --- | --- | --- | --- | --- | --- | --- | --- |');
          pGroups.forEach(function (g) {
            var r = g.rule;
            var rwText = expandRewrite(r, g.firstMatched || g.firstText);
            var plats = platformsOf(r).map(function (p) { return p.name; }).join(' / ');
            lines.push('| ' + [
              mdEscape(plats || '通用'),
              levelOf(r).name,
              mdEscape(r.term),
              mdEscape(categoryOf(r).name),
              '×' + g.count,
              rwText ? mdEscape(rwText) : '—',
              mdEscape(adviceOf(r)),
              mdEscape(basisOf(r))
            ].join(' | ') + ' |');
          });
          if (opts.includeRewriteDraft !== false) {
            lines.push('');
            lines.push('### 平台规则改写稿（机器建议）');
            lines.push('');
            lines.push('> 自动替换 ' + prw.replaced + ' 处，仍有 ' + prw.unresolved + ' 处需人工改写；平台规则改写稿仅处理平台规则命中，请与广告法改写稿结合并人工复核。');
            lines.push('');
            lines.push('```text');
            lines.push(prw.text);
            lines.push('```');
          }
        }
      }
      // 来源（广告法 + 平台规则）
      var usedIds = {};
      var hasAny = groups.length || pGroups.length;
      if (hasAny) {
        groups.forEach(function (g) {
          sourcesForRule(g.rule).forEach(function (src) { if (src.id) usedIds[src.id] = true; });
        });
        pGroups.forEach(function (g) {
          sourcesForRule(g.rule).forEach(function (src) { if (src.id) usedIds[src.id] = true; });
        });
      }
      var nationalSources = (meta.sources || []).filter(function (src) { return src && typeof src === 'object'; });
      var usedSources = nationalSources.filter(function (src) {
        return !src.id || !hasAny || usedIds[src.id];
      });
      if (hasPlatform && pGroups.length) {
        platformSources.forEach(function (src) {
          if (src && src.id && usedIds[src.id]) usedSources.push(src);
        });
      }
      if (usedSources.length) {
        lines.push('');
        lines.push('## 依据来源');
        lines.push('');
        usedSources.forEach(function (src) {
          var bits = [];
          if (src.authority) bits.push(src.authority);
          if (src.published) bits.push('发布 ' + src.published);
          if (src.effective) bits.push('施行 ' + src.effective);
          var line = '- ' + src.name + (bits.length ? '（' + bits.join('；') + '）' : '');
          if (src.url) line += ' ' + src.url;
          if (src.note) line += ' — ' + src.note;
          lines.push(line);
        });
      }
      lines.push('');
      lines.push('## 免责声明');
      lines.push('');
      lines.push('> ' + (meta.disclaimer || '本工具仅作文案自查参考，不构成法律意见。'));
      if (hasPlatform && platformMeta.disclaimer) {
        lines.push('>');
        lines.push('> 平台规则部分：' + platformMeta.disclaimer);
      }
      lines.push('');
      lines.push('由「广告法违禁词检测器」本地离线生成' + (opts.generatedAt ? ' · ' + opts.generatedAt : '') + '。');
      lines.push('');
      return lines.join('\n');
    }

    return {
      meta: meta,
      levels: levels,
      categories: categories,
      rules: rules,
      levelMap: levelMap,
      categoryMap: catMap,
      platforms: platforms,
      platformMap: platformMap,
      platformCategories: platformCategories,
      platformCategoryMap: platformCatMap,
      platformRules: platformRules,
      platformSources: platformSources,
      platformMeta: platformMeta,
      normalize: function (text) { return getNormalized(String(text || '')).text; },
      normalizer: { enabled: normalizationEnabled, opencc: !!converter, name: normalizerName },
      findMatches: findMatches,
      findPlatformMatches: findPlatformMatches,
      findAll: findAll,
      summarize: summarize,
      categoryOf: categoryOf,
      levelOf: levelOf,
      adviceOf: adviceOf,
      basisOf: basisOf,
      rewriteOf: rewriteOf,
      exemptionOf: exemptionOf,
      sourceById: sourceById,
      sourcesForRule: sourcesForRule,
      platformsOf: platformsOf,
      platformRulesFor: platformRulesFor,
      expandRewrite: expandRewrite,
      buildRewrite: buildRewrite,
      groupByRule: groupByRule,
      sortedGroups: sortedGroups,
      buildIssueUrl: buildIssueUrl,
      buildTextReport: buildTextReport,
      buildMarkdownReport: buildMarkdownReport,
      formatNum: function (n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }
    };
  }

  return {
    create: create,
    LEVEL_WEIGHT: LEVEL_WEIGHT,
    LEVEL_ORDER: LEVEL_ORDER,
    REPO_URL: REPO_URL
  };
});