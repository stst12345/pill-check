/* 💊 내 약·영양제 병용금기 체크기 (pill.1yeol.com) — core.js
 * 브라우저(public/core.js)와 Cloudflare Pages Functions(functions/_lib/core.js)가 함께 쓰는 순수 로직.
 * DOM·네트워크 없이 동작하며 QuickJS 테스트에서 그대로 검증한다.
 */
'use strict';

var MAX_BOX = 12;

function normText(s) {
  return String(s == null ? '' : s).toLowerCase().replace(/\s+/g, ' ').trim();
}

function compactText(s) {
  return normText(s).replace(/[\s()\-·・,./]/g, '');
}

function getItem(db, id) {
  if (!db || !Array.isArray(db.items)) return null;
  for (var i = 0; i < db.items.length; i++) {
    if (db.items[i].id === id) return db.items[i];
  }
  return null;
}

function sanitizeIds(db, ids) {
  var out = [];
  if (!Array.isArray(ids)) return out;
  for (var i = 0; i < ids.length; i++) {
    var id = String(ids[i] == null ? '' : ids[i]).trim();
    if (!id || out.indexOf(id) !== -1) continue;
    if (!getItem(db, id)) continue;
    out.push(id);
    if (out.length >= MAX_BOX) break;
  }
  return out;
}

function itemName(item, lang) {
  if (!item) return '';
  return lang === 'en' ? item.en : item.ko;
}

function itemSummary(item, lang) {
  if (!item) return '';
  return lang === 'en' ? item.summaryEn : item.summaryKo;
}

function itemCategoryLabel(db, item, lang) {
  var c = db && db.categories && db.categories[item.category];
  if (!c) return '';
  return lang === 'en' ? c.en : c.ko;
}

function itemIngredients(item, lang) {
  if (!item) return [];
  return (lang === 'en' ? item.ingredientsEn : item.ingredientsKo) || [];
}

function itemCautions(item, lang) {
  if (!item) return [];
  return (lang === 'en' ? item.cautionsEn : item.cautionsKo) || [];
}

function itemTips(item, lang) {
  if (!item) return [];
  return (lang === 'en' ? item.tipsEn : item.tipsKo) || [];
}

function searchItems(db, query, lang, limit) {
  if (!db || !Array.isArray(db.items)) return [];
  limit = Math.max(1, Math.min(20, Number(limit) || 8));
  var q = normText(query);
  if (!q) {
    var pop = Array.isArray(db.popular) ? db.popular : [];
    var out = [];
    for (var p = 0; p < pop.length && out.length < limit; p++) {
      var it = getItem(db, pop[p]);
      if (it) out.push(it);
    }
    return out;
  }
  var tokens = q.split(' ').filter(Boolean);
  var cq = compactText(q);
  var scored = [];
  for (var i = 0; i < db.items.length; i++) {
    var item = db.items[i];
    var primary = normText(itemName(item, lang));
    var aliasPrimary = normText((lang === 'en' ? item.aliasesEn : item.aliasesKo).join(' | '));
    var aliasesAll = normText([].concat(item.aliasesKo || [], item.aliasesEn || []).join(' | '));
    var ingsAll = normText([].concat(item.ingredientsKo || [], item.ingredientsEn || []).join(' | '));
    var namesAll = normText([item.ko, item.en].join(' | '));
    var summaryAll = normText([item.summaryKo, item.summaryEn].join(' | '));
    var fields = [namesAll, aliasesAll, ingsAll, summaryAll].join(' | ');
    var fieldCompact = compactText(fields);
    var ok = true;
    for (var t = 0; t < tokens.length; t++) {
      if (fields.indexOf(tokens[t]) === -1) { ok = false; break; }
    }
    if (!ok && cq && fieldCompact.indexOf(cq) === -1) ok = false;
    if (!ok) continue;
    var score = 0;
    if (primary === cq) score += 100;
    else if (primary.indexOf(q) === 0) score += 60;
    else if (primary.indexOf(q) !== -1) score += 40;
    if (namesAll.indexOf(q) !== -1) score += 20;
    if (aliasPrimary.indexOf(q) !== -1) score += 25;
    if (aliasesAll.indexOf(q) !== -1) score += 15;
    if (ingsAll.indexOf(q) !== -1) score += 10;
    if (summaryAll.indexOf(q) !== -1) score += 2;
    if (item.id === q) score += 50;
    for (var t2 = 0; t2 < tokens.length; t2++) {
      if (aliasPrimary.indexOf(tokens[t2]) !== -1) score += 6;
      if (ingsAll.indexOf(tokens[t2]) !== -1) score += 4;
      if (namesAll.indexOf(tokens[t2]) !== -1) score += 3;
    }
    scored.push({ item: item, score: score, idx: i });
  }
  scored.sort(function (a, b) {
    if (b.score !== a.score) return b.score - a.score;
    return a.idx - b.idx;
  });
  return scored.slice(0, limit).map(function (s) { return s.item; });
}

function pairKey(a, b) {
  return a < b ? a + '|' + b : b + '|' + a;
}

function buildPairIndex(db) {
  var map = {};
  var rules = (db && db.interactions) || [];
  for (var i = 0; i < rules.length; i++) {
    var r = rules[i];
    var k = pairKey(r.a, r.b);
    if (!map[k]) map[k] = [];
    map[k].push(r);
  }
  return map;
}

function fmtTemplate(tpl, name) {
  return String(tpl == null ? '' : tpl).replace(/\{name\}/g, name);
}

function sharedDupFlags(db, a, b) {
  var flags = (db && db.flags) || {};
  var fa = (a && a.flags) || [];
  var fb = (b && b.flags) || [];
  var out = [];
  for (var i = 0; i < fa.length; i++) {
    var f = fa[i];
    if (fb.indexOf(f) === -1) continue;
    if (flags[f] && flags[f].dup) out.push(f);
  }
  return out;
}

var SEV_RANK = { contra: 2, caution: 1, safe: 0 };

function evaluate(db, ids) {
  var clean = sanitizeIds(db, ids);
  if (clean.length < 2) {
    return {
      ids: clean,
      overall: clean.length === 1 ? 'single' : 'empty',
      findings: [],
      gaps: [],
      pairCount: 0,
      counts: { contra: 0, caution: 0, safe: 0 },
      reviewedPairs: 0
    };
  }
  var pairMap = buildPairIndex(db);
  var findings = [];
  var gapSeen = {};
  var pairCount = 0;
  var flaggedPairs = {};
  for (var i = 0; i < clean.length; i++) {
    for (var j = i + 1; j < clean.length; j++) {
      pairCount++;
      var a = getItem(db, clean[i]);
      var b = getItem(db, clean[j]);
      if (!a || !b) continue;
      var key = pairKey(a.id, b.id);
      var rules = pairMap[key];
      if (rules && rules.length) {
        for (var r = 0; r < rules.length; r++) {
          var rule = rules[r];
          findings.push({
            type: 'rule', a: a.id, b: b.id, sev: rule.sev, gap: Number(rule.gap) || 0,
            src: rule.src || 'general', ko: rule.ko, en: rule.en
          });
          if (rule.sev !== 'safe') flaggedPairs[key] = true;
          if (Number(rule.gap) > 0 && !gapSeen[key]) {
            gapSeen[key] = true;
          }
        }
        continue;
      }
      var dups = sharedDupFlags(db, a, b);
      if (dups.length) {
        for (var d = 0; d < dups.length; d++) {
          var flag = dups[d];
          var meta = db.flags[flag];
          var sev = meta.sev || 'caution';
          var tpl = (db.dupText && db.dupText[sev]) || (db.dupText && db.dupText.caution) || {};
          findings.push({
            type: 'dup', flag: flag, a: a.id, b: b.id, sev: sev, gap: 0, src: 'general',
            ko: {
              title: fmtTemplate(tpl.title && tpl.title.ko, meta.ko),
              desc: fmtTemplate(tpl.desc && tpl.desc.ko, meta.ko),
              tip: fmtTemplate(tpl.tip && tpl.tip.ko, meta.ko)
            },
            en: {
              title: fmtTemplate(tpl.title && tpl.title.en, meta.en),
              desc: fmtTemplate(tpl.desc && tpl.desc.en, meta.en),
              tip: fmtTemplate(tpl.tip && tpl.tip.en, meta.en)
            }
          });
          flaggedPairs[key] = true;
        }
      }
    }
  }
  findings.sort(function (x, y) {
    return (SEV_RANK[y.sev] || 0) - (SEV_RANK[x.sev] || 0);
  });
  var counts = { contra: 0, caution: 0, safe: 0 };
  for (var f = 0; f < findings.length; f++) {
    var s = findings[f].sev;
    if (counts[s] === undefined) counts[s] = 0;
    counts[s]++;
  }
  var overall = 'safe';
  if (counts.contra > 0) overall = 'contra';
  else if (counts.caution > 0) overall = 'caution';
  var gaps = [];
  for (var g = 0; g < findings.length; g++) {
    if (findings[g].gap > 0) {
      gaps.push({ a: findings[g].a, b: findings[g].b, gap: findings[g].gap });
    }
  }
  return {
    ids: clean,
    overall: overall,
    findings: findings,
    gaps: gaps,
    pairCount: pairCount,
    reviewedPairs: pairCount - Object.keys(flaggedPairs).length,
    counts: counts
  };
}

function dayKeyKst(ms) {
  var d = new Date((Number(ms) || 0) + 9 * 3600 * 1000);
  function p2(n) { return (n < 10 ? '0' : '') + n; }
  return d.getUTCFullYear() + '-' + p2(d.getUTCMonth() + 1) + '-' + p2(d.getUTCDate());
}

function encodeBox(ids) {
  var clean = [];
  if (Array.isArray(ids)) {
    for (var i = 0; i < ids.length; i++) {
      var s = String(ids[i] || '').trim();
      if (s && /^[a-z0-9_]+$/i.test(s) && clean.indexOf(s) === -1) clean.push(s);
      if (clean.length >= MAX_BOX) break;
    }
  }
  return clean.join(',');
}

function decodeBox(str, db) {
  if (!str) return [];
  var parts = String(str).split(',');
  return db ? sanitizeIds(db, parts) : parts.filter(Boolean);
}

function buildShareText(db, result, lang) {
  if (!result || !result.ids || result.ids.length < 2) return '';
  var en = lang === 'en';
  var names = result.ids.map(function (id) { return itemName(getItem(db, id), lang); });
  var overallLabel = {
    contra: en ? '⛔ DO NOT TAKE TOGETHER' : '⛔ 금기 — 같이 먹지 마세요',
    caution: en ? '⚠️ CAUTION — check spacing or ask a pharmacist' : '⚠️ 주의 — 간격을 두거나 상담하세요',
    safe: en ? '✅ SAFE — no major interactions found' : '✅ 안전 — 알려진 주요 상호작용 없음'
  }[result.overall] || '';
  var lines = [];
  lines.push(en ? 'Med & Supplement Interaction Check (pill.1yeol.com)' : '내 약·영양제 병용금기 체크 (pill.1yeol.com)');
  lines.push((en ? 'My pillbox: ' : '내 약통: ') + names.join(', '));
  lines.push(overallLabel);
  for (var i = 0; i < result.findings.length; i++) {
    var f = result.findings[i];
    var t = en ? f.en : f.ko;
    var an = itemName(getItem(db, f.a), lang);
    var bn = itemName(getItem(db, f.b), lang);
    var badge = f.sev === 'contra' ? (en ? '[DO NOT]' : '[금기]')
      : f.sev === 'caution' ? (en ? '[CAUTION]' : '[주의]') : (en ? '[GOOD]' : '[좋음]');
    var line = '- ' + badge + ' ' + an + ' + ' + bn + ': ' + (t && t.title || '');
    if (f.gap > 0) line += en ? ' (' + f.gap + 'h apart)' : ' (' + f.gap + '시간 간격)';
    lines.push(line);
  }
  lines.push(en ? 'Not medical advice — consult a doctor or pharmacist.' : '※ 복약 정보 참고용 · 의사·약사 상담을 대체하지 않습니다.');
  return lines.join('\n');
}

var PillCore = {
  MAX_BOX: MAX_BOX,
  normText: normText,
  compactText: compactText,
  getItem: getItem,
  sanitizeIds: sanitizeIds,
  itemName: itemName,
  itemSummary: itemSummary,
  itemCategoryLabel: itemCategoryLabel,
  itemIngredients: itemIngredients,
  itemCautions: itemCautions,
  itemTips: itemTips,
  searchItems: searchItems,
  pairKey: pairKey,
  evaluate: evaluate,
  dayKeyKst: dayKeyKst,
  encodeBox: encodeBox,
  decodeBox: decodeBox,
  buildShareText: buildShareText
};

if (typeof globalThis !== 'undefined') {
  globalThis.PillCore = PillCore;
}
if (typeof window !== 'undefined') {
  window.PillCore = PillCore;
}

export const PillCore = globalThis.PillCore;
