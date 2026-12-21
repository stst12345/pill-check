/* 💊 내 약·영양제 병용금기 체크기 (pill.1yeol.com) — app.js
 * 약·영양제 검색 → 내 약통 담기 → 병용금기·주의 성분·복용 간격 즉시 판정(신호등)
 * TOP 10 원클릭 카드 · 오늘의 복용 체크리스트(localStorage) · 식약처 DUR/e약은요 실시간 연동(D1 7일 캐시)
 */
'use strict';

(function () {
  var CONFIG = window.PILL_CONFIG || {};
  var I18N = window.PILL_I18N || { ko: {}, en: {} };
  var DB = window.PILL_DB || { items: [], flags: {}, interactions: [], popular: [] };
  var Core = window.PillCore;
  if (!Core) return;

  var LANG = (document.documentElement.getAttribute('data-lang') === 'en') ? 'en' : 'ko';
  var KEY_BOX = 'pill_box_v1';
  var KEY_CHECKLIST = 'pill_checklist_v1';
  var SLOTS = ['morning', 'lunch', 'evening', 'bedtime'];

  var state = {
    box: [],
    query: '',
    apiConfigured: false,
    apiKnown: false,
    liveSearchSeq: 0,
    checkSeq: 0,
    dur: null,
    toastTimer: null
  };

  function t(key, vars) {
    var dict = I18N[LANG] || {};
    var s = dict[key];
    if (s === undefined) s = (I18N.ko || {})[key];
    if (s === undefined) s = key;
    if (vars) {
      s = String(s).replace(/\{(\w+)\}/g, function (m, k) {
        return vars[k] === undefined ? m : String(vars[k]);
      });
    }
    return s;
  }

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function itemName(id) { return Core.itemName(Core.getItem(DB, id), LANG); }
  function catMeta(item) {
    var c = (DB.categories || {})[item.category] || { emoji: '💊', ko: '', en: '' };
    return { emoji: c.emoji || '💊', label: LANG === 'en' ? c.en : c.ko };
  }

  /* ───────── 저장 ───────── */
  function loadStoredBox() {
    try {
      var raw = localStorage.getItem(KEY_BOX);
      if (!raw) return [];
      return Core.sanitizeIds(DB, JSON.parse(raw));
    } catch (e) { return []; }
  }
  function saveBox() {
    try { localStorage.setItem(KEY_BOX, JSON.stringify(state.box)); } catch (e) {}
  }
  function todayKey() { return Core.dayKeyKst(Date.now()); }
  function loadChecklist() {
    var today = todayKey();
    try {
      var raw = localStorage.getItem(KEY_CHECKLIST);
      if (raw) {
        var obj = JSON.parse(raw);
        if (obj && obj.day === today && obj.taken && typeof obj.taken === 'object') {
          return { day: today, taken: obj.taken };
        }
      }
    } catch (e) {}
    return { day: today, taken: {} };
  }
  function saveChecklist() {
    try { localStorage.setItem(KEY_CHECKLIST, JSON.stringify(state.checklist)); } catch (e) {}
  }

  /* ───────── 박스 조작 ───────── */
  function updateHash() {
    try {
      var base = location.pathname + location.search;
      var hash = state.box.length ? '#box=' + Core.encodeBox(state.box) : '';
      history.replaceState(null, '', base + hash);
    } catch (e) {}
  }

  function addToBox(id) {
    var item = Core.getItem(DB, id);
    if (!item) return;
    var idx = state.box.indexOf(id);
    if (idx !== -1) {
      state.box.splice(idx, 1);
      toast(t('toast.removed', { name: Core.itemName(item, LANG) }));
    } else {
      if (state.box.length >= Core.MAX_BOX) { toast(t('toast.boxFull')); return; }
      state.box.push(id);
      toast(t('toast.added', { name: Core.itemName(item, LANG) }));
    }
    afterBoxChange();
  }

  function setBox(ids) {
    state.box = Core.sanitizeIds(DB, ids);
    afterBoxChange();
  }

  function clearBox() {
    state.box = [];
    toast(t('toast.cleared'));
    afterBoxChange();
  }

  function afterBoxChange() {
    saveBox();
    updateHash();
    renderPillbox();
    renderVerdict();
    renderChecklist();
    renderSearchResults();
    requestCheck();
  }

  function toast(msg) {
    var el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () { el.hidden = true; }, 2200);
  }

  /* ───────── 검색 ───────── */
  function renderPopularChips() {
    var wrap = $('popular-chips');
    if (!wrap) return;
    var ids = (DB.popular || []).slice(0, 8);
    wrap.innerHTML = ids.map(function (id) {
      var it = Core.getItem(DB, id);
      if (!it) return '';
      return '<button type="button" class="chip" data-chip="' + esc(id) + '">' + esc(Core.itemName(it, LANG)) + '</button>';
    }).join('');
  }

  function resultItemHTML(item) {
    var cat = catMeta(item);
    var inBox = state.box.indexOf(item.id) !== -1;
    var ingr = Core.itemIngredients(item, LANG);
    return '<li class="result-item" data-item="' + esc(item.id) + '">' +
      '<span class="result-emoji" aria-hidden="true">' + esc(cat.emoji) + '</span>' +
      '<div class="result-body">' +
        '<p class="result-name">' + esc(Core.itemName(item, LANG)) + '</p>' +
        '<p class="result-meta">' + esc(cat.label) + (ingr.length ? ' · ' + esc(ingr.join(', ')) : '') + '</p>' +
        '<p class="result-summary">' + esc(Core.itemSummary(item, LANG)) + '</p>' +
      '</div>' +
      '<button type="button" class="btn btn-small result-add' + (inBox ? ' is-added' : '') + '" data-add="' + esc(item.id) + '" aria-pressed="' + (inBox ? 'true' : 'false') + '">' +
        (inBox ? t('search.added') : t('search.add')) +
      '</button>' +
    '</li>';
  }

  function renderSearchResults() {
    var list = $('search-results');
    if (!list) return;
    var q = (state.query || '').trim();
    var items = Core.searchItems(DB, q, LANG, 8);
    if (!items.length) {
      list.innerHTML = '<li class="result-empty">' + esc(t('search.noResult')) + '</li>';
      return;
    }
    list.innerHTML = items.map(resultItemHTML).join('');
  }

  function setSearchQuery(q, echo) {
    state.query = q;
    var a = $('search-input');
    var b = $('hero-search-input');
    if (a && a.value !== q) a.value = q;
    if (b && b.value !== q) b.value = q;
    var clr = $('search-clear');
    if (clr) clr.hidden = !q;
    renderSearchResults();
    if (!echo) {
      var live = $('live-panel');
      if (live) live.hidden = true;
      var st = $('search-status');
      if (st) { st.hidden = true; st.textContent = ''; }
    }
  }

  function setApiStatus(mode) {
    var el = $('api-status');
    if (!el) return;
    if (mode === 'live') {
      el.textContent = t('notice.liveOn');
      el.className = 'notice-status is-live';
    } else if (mode === 'timeout') {
      el.textContent = t('notice.liveTimeout');
      el.className = 'notice-status is-off';
    } else {
      el.textContent = t('notice.liveOff');
      el.className = 'notice-status is-off';
    }
  }

  function fetchJSON(url, opts, timeoutMs) {
    var ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, timeoutMs || 20000) : null;
    var options = Object.assign({ headers: { 'Accept': 'application/json' } }, opts || {});
    if (ctrl) options.signal = ctrl.signal;
    return fetch(url, options).then(function (res) {
      if (timer) clearTimeout(timer);
      return res.json().then(function (json) { return { status: res.status, json: json }; });
    }).catch(function (err) {
      if (timer) clearTimeout(timer);
      throw err;
    });
  }

  function runServerSearch(q) {
    q = (q || '').trim();
    if (!q) return;
    if (LANG === 'en') {
      // 공식 e약은요 제품명은 한국어만 제공 → 영문 페이지에서는 내장 영문 DB 결과만 표시
      return;
    }
    var seq = ++state.liveSearchSeq;
    var st = $('search-status');
    var panel = $('live-panel');
    var list = $('live-list');
    if (st) { st.hidden = false; st.className = 'live-status'; st.textContent = t('search.liveLoading'); }
    if (panel) panel.hidden = true;
    fetchJSON('/api/search?q=' + encodeURIComponent(q) + '&lang=' + LANG, { method: 'GET' }, 18000)
      .then(function (r) {
        if (seq !== state.liveSearchSeq) return;
        var data = r.json || {};
        var live = data.live || { status: 'disabled', items: [] };
        if (!data.ok) {
          if (st) { st.className = 'live-status is-error'; st.textContent = t('search.liveError'); }
          return;
        }
        if (live.status === 'ok') {
          state.apiConfigured = true; state.apiKnown = true;
          setApiStatus('live');
          var items = Array.isArray(live.items) ? live.items : [];
          if (items.length) {
            if (st) { st.hidden = true; st.textContent = ''; }
            if (list) {
              list.innerHTML = items.map(function (p) {
                var desc = [p.efcyQesitm, p.useMethodQesitm].filter(Boolean).join(' ').slice(0, 150);
                return '<li class="live-item">' +
                  '<p class="live-name">' + esc(p.itemName || '') + '</p>' +
                  '<p class="live-entp">' + esc(p.entpName || '') + (p.itemSeq ? ' · ' + esc(p.itemSeq) : '') + '</p>' +
                  (desc ? '<p class="live-desc">' + esc(desc) + (desc.length >= 150 ? '…' : '') + '</p>' : '') +
                '</li>';
              }).join('');
            }
            if (panel) panel.hidden = false;
          } else {
            if (st) { st.className = 'live-status'; st.textContent = t('search.liveEmpty'); }
          }
        } else if (live.status === 'disabled' || live.status === 'unregistered') {
          state.apiConfigured = false; state.apiKnown = true;
          setApiStatus('off');
          if (st) { st.className = 'live-status'; st.textContent = t('search.livePending'); }
        } else {
          setApiStatus('timeout');
          if (st) { st.className = 'live-status is-error'; st.textContent = t('search.liveError'); }
        }
      })
      .catch(function () {
        if (seq !== state.liveSearchSeq) return;
        setApiStatus('timeout');
        if (st) { st.className = 'live-status is-error'; st.textContent = t('search.liveError'); }
      });
  }

  /* ───────── 약통 ───────── */
  function renderPillbox() {
    var list = $('pillbox-list');
    var empty = $('pillbox-empty');
    var hint = $('pillbox-hint');
    var count = $('pillbox-count');
    var clearBtn = $('pillbox-clear');
    if (!list) return;
    if (!state.box.length) {
      list.innerHTML = '';
      if (empty) empty.hidden = false;
      if (hint) hint.hidden = true;
      if (count) count.hidden = true;
      if (clearBtn) clearBtn.hidden = true;
      return;
    }
    if (empty) empty.hidden = true;
    if (count) { count.hidden = false; count.textContent = t('pillbox.count', { n: state.box.length }); }
    if (clearBtn) clearBtn.hidden = false;
    list.innerHTML = state.box.map(function (id) {
      var it = Core.getItem(DB, id);
      if (!it) return '';
      var cat = catMeta(it);
      return '<li class="pillbox-item" data-id="' + esc(id) + '">' +
        '<span class="pill-emoji" aria-hidden="true">' + esc(cat.emoji) + '</span>' +
        '<span class="pill-name">' + esc(Core.itemName(it, LANG)) + '<span class="pill-cat">' + esc(cat.label) + '</span></span>' +
        '<button type="button" class="pill-remove" data-remove="' + esc(id) + '" aria-label="' + esc(t('pillbox.remove', { name: Core.itemName(it, LANG) })) + '">✕</button>' +
      '</li>';
    }).join('');
    if (hint) {
      hint.hidden = state.box.length >= 2;
      hint.textContent = state.box.length === 1 ? t('pillbox.needMore') : t('pillbox.needTwo');
    }
  }

  /* ───────── 판정 ───────── */
  function trafficHTML(sev) {
    return '<div class="traffic" id="verdict-traffic" aria-hidden="true">' +
      '<span class="lamp lamp-red' + (sev === 'contra' ? ' is-on' : '') + '"></span>' +
      '<span class="lamp lamp-amber' + (sev === 'caution' ? ' is-on' : '') + '"></span>' +
      '<span class="lamp lamp-green' + ((sev === 'safe' || sev === 'single' || sev === 'empty') ? ' is-on' : '') + '"></span>' +
    '</div>';
  }

  function findingHTML(f) {
    var tx = (LANG === 'en' ? f.en : f.ko) || {};
    var an = itemName(f.a);
    var bn = itemName(f.b);
    var meta = [];
    if (f.gap > 0) meta.push('<span class="gap-badge">⏱ ' + esc(t('verdict.gapChip', { h: f.gap })) + '</span>');
    meta.push('<span class="source-badge">' + esc(t(f.src === 'dur' ? 'src.dur' : 'src.general')) + '</span>');
    return '<li class="finding-item sev-' + esc(f.sev) + '">' +
      '<div class="finding-top">' +
        '<span class="sev-badge sev-' + esc(f.sev) + '">' + esc(t('sev.' + f.sev)) + '</span>' +
        '<span class="finding-pair">' + esc(an + ' + ' + bn) + '</span>' +
      '</div>' +
      '<p class="finding-title">' + esc(tx.title || '') + '</p>' +
      '<p class="finding-desc">' + esc(tx.desc || '') + '</p>' +
      (tx.tip ? '<p class="finding-tip">💡 ' + esc(tx.tip) + '</p>' : '') +
      '<div class="finding-meta">' + meta.join('') + '</div>' +
    '</li>';
  }

  function renderOfficial() {
    var wrap = $('verdict-official-wrap');
    var list = $('verdict-official');
    if (!wrap || !list) return;
    // 식약처 DUR 레코드는 한국어 원문만 제공 → 영문 페이지에서는 개수 배지만 보여 주고 원문 목록은 숨긴다
    if (LANG === 'en') {
      wrap.hidden = true;
      list.innerHTML = '';
      return;
    }
    var matched = state.dur && Array.isArray(state.dur.matched) ? state.dur.matched : [];
    if (!matched.length) {
      wrap.hidden = true;
      list.innerHTML = '';
      return;
    }
    wrap.hidden = false;
    list.innerHTML = matched.slice(0, 12).map(function (m) {
      var pairLabel = itemName(m.pair[0]) + ' + ' + itemName(m.pair[1]);
      var ingrPair = [m.ingr, m.mix].filter(Boolean).join(' ↔ ');
      return '<li class="official-item">' +
        '<p class="official-pair">' + esc(pairLabel) + (ingrPair ? ' <span class="official-ingr">(' + esc(ingrPair) + ')</span>' : '') + '</p>' +
        (m.content ? '<p class="official-content">' + esc(m.content) + '</p>' : '') +
        (m.remark ? '<p class="official-remark">' + esc(m.remark) + '</p>' : '') +
      '</li>';
    }).join('');
  }

  function renderLiveBadge() {
    var el = $('verdict-live');
    if (!el) return;
    if (state.box.length < 2) { el.hidden = true; el.textContent = ''; return; }
    el.hidden = false;
    if (!state.dur) {
      el.className = 'verdict-live';
      el.textContent = t('live.checking');
      return;
    }
    var d = state.dur;
    if (d.status === 'ok') {
      var n = Array.isArray(d.matched) ? d.matched.length : 0;
      el.className = 'verdict-live is-live';
      el.textContent = n > 0 ? t('live.matched', { n: n }) : t('live.noMatch');
    } else if (d.status === 'disabled') {
      el.className = 'verdict-live';
      el.textContent = t('live.badgeEmbedded');
    } else {
      el.className = 'verdict-live is-warn';
      el.textContent = t('live.timeout');
    }
  }

  function renderVerdict() {
    var emptyBox = $('verdict-empty');
    var body = $('verdict-body');
    if (!emptyBox || !body) return;
    var res = Core.evaluate(DB, state.box);
    renderLiveBadge();

    if (res.overall === 'empty') {
      emptyBox.hidden = false;
      body.hidden = true;
      var he = $('verdict-headline');
      var su = $('verdict-sub');
      if (he) he.textContent = t('verdict.empty');
      if (su) su.textContent = t('verdict.emptyDesc');
      return;
    }
    emptyBox.hidden = true;
    body.hidden = false;

    var head = $('verdict-head');
    var sev = res.overall;
    head.className = 'verdict-head sev-' + sev;
    var oldTraffic = $('verdict-traffic');
    if (oldTraffic) {
      var tmp = document.createElement('div');
      tmp.innerHTML = trafficHTML(sev);
      oldTraffic.replaceWith(tmp.firstChild);
    }
    var hero = $('verdict-hero');
    var msg = $('verdict-message');
    var stats = $('verdict-stats');
    if (sev === 'single') {
      if (hero) hero.textContent = t('verdict.single');
      if (msg) msg.textContent = t('verdict.singleDesc');
      if (stats) { stats.hidden = true; stats.textContent = ''; }
    } else {
      if (hero) hero.textContent = t('verdict.' + sev);
      if (msg) msg.textContent = t('verdict.' + sev + 'Desc');
      if (stats) {
        stats.hidden = false;
        stats.textContent = t('verdict.pairStats', {
          pairs: res.pairCount, contra: res.counts.contra, caution: res.counts.caution, safe: res.reviewedPairs
        });
      }
    }

    // 조합 목록
    var fWrap = $('verdict-findings-wrap');
    var fList = $('verdict-findings');
    var reviewed = $('verdict-reviewed');
    if (sev === 'single') {
      if (fWrap) fWrap.hidden = true;
    } else {
      if (fWrap) fWrap.hidden = false;
      fList.innerHTML = res.findings.map(findingHTML).join('');
      var rest = res.reviewedPairs;
      if (reviewed) {
        reviewed.hidden = !(rest > 0);
        reviewed.textContent = rest > 0 ? t('verdict.reviewed', { n: rest }) : '';
      }
    }

    // 복용 간격
    var gWrap = $('verdict-gaps-wrap');
    var gList = $('verdict-gaps');
    var noGaps = $('verdict-no-gaps');
    if (gWrap) {
      if (sev === 'single') {
        gWrap.hidden = true;
      } else {
        gWrap.hidden = false;
        gList.innerHTML = res.gaps.map(function (g) {
          return '<li class="gap-item">' + esc(itemName(g.a) + ' ↔ ' + itemName(g.b) + ' · ' + t('verdict.gapChip', { h: g.gap })) + '</li>';
        }).join('');
        if (noGaps) noGaps.hidden = res.gaps.length > 0;
      }
    }

    // 약별 주의 성분·팁
    var nWrap = $('verdict-notes-wrap');
    var nList = $('verdict-notes');
    if (nWrap && nList) {
      nWrap.hidden = false;
      nList.innerHTML = state.box.map(function (id) {
        var it = Core.getItem(DB, id);
        if (!it) return '';
        var cautions = Core.itemCautions(it, LANG);
        var tips = Core.itemTips(it, LANG);
        var ingr = Core.itemIngredients(it, LANG);
        var html = '<li class="note-item"><p class="note-name">' + esc(Core.itemName(it, LANG)) + '</p>';
        if (ingr.length) html += '<p class="note-section">' + esc(t('item.ingredients')) + '</p><ul class="note-list"><li>' + esc(ingr.join(', ')) + '</li></ul>';
        if (cautions.length) {
          html += '<p class="note-section">' + esc(t('item.cautions')) + '</p><ul class="note-list">' +
            cautions.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>';
        }
        if (tips.length) {
          html += '<p class="note-section">' + esc(t('item.tips')) + '</p><ul class="note-list">' +
            tips.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>';
        }
        return html + '</li>';
      }).join('');
    }
    renderOfficial();
  }

  /* ───────── 서버 판정 + DUR 실시간 확인 ───────── */
  function requestCheck() {
    var seq = ++state.checkSeq;
    if (state.box.length < 2) {
      state.dur = null;
      renderLiveBadge();
      renderOfficial();
      return;
    }
    state.dur = null;
    renderLiveBadge();
    fetchJSON('/api/check', {
      method: 'POST',
      headers: { 'Accept': 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids: state.box })
    }, 22000).then(function (r) {
      if (seq !== state.checkSeq) return;
      var data = r.json || {};
      if (!r.status || r.status >= 400 || !data.ok) {
        state.dur = { status: 'error', matched: [] };
        setApiStatus('timeout');
        renderLiveBadge();
        renderOfficial();
        return;
      }
      state.dur = data.dur || { status: 'ok', matched: [] };
      if (state.dur.status === 'ok') {
        state.apiConfigured = true; state.apiKnown = true;
        setApiStatus('live');
      } else if (state.dur.status === 'disabled') {
        state.apiConfigured = false; state.apiKnown = true;
        setApiStatus('off');
      } else {
        setApiStatus('timeout');
      }
      renderLiveBadge();
      renderOfficial();
    }).catch(function () {
      if (seq !== state.checkSeq) return;
      state.dur = { status: 'error', matched: [] };
      setApiStatus('timeout');
      renderLiveBadge();
      renderOfficial();
    });
  }

  /* ───────── 복용 체크리스트 ───────── */
  function checklistKey(id, slot) { return id + '|' + slot; }

  function checklistCounts() {
    var done = 0, total = state.box.length * SLOTS.length;
    for (var i = 0; i < state.box.length; i++) {
      for (var s = 0; s < SLOTS.length; s++) {
        if (state.checklist.taken[checklistKey(state.box[i], SLOTS[s])]) done++;
      }
    }
    return { done: done, total: total };
  }

  function updateChecklistProgress() {
    var c = checklistCounts();
    var el = $('checklist-progress');
    if (el) el.textContent = t('checklist.progress', { done: c.done, total: c.total });
    var reset = $('checklist-reset');
    if (reset) reset.hidden = c.done === 0;
  }

  function renderChecklist() {
    var grid = $('checklist-grid');
    var empty = $('checklist-empty');
    if (!grid) return;
    if (state.checklist.day !== todayKey()) {
      state.checklist = { day: todayKey(), taken: {} };
      saveChecklist();
    }
    if (!state.box.length) {
      grid.innerHTML = '';
      if (empty) empty.hidden = false;
      updateChecklistProgress();
      if ($('checklist-progress')) $('checklist-progress').textContent = t('checklist.progress', { done: 0, total: 0 });
      return;
    }
    if (empty) empty.hidden = true;
    grid.innerHTML = state.box.map(function (id) {
      var it = Core.getItem(DB, id);
      if (!it) return '';
      var cat = catMeta(it);
      var name = Core.itemName(it, LANG);
      var slotsHtml = SLOTS.map(function (slot) {
        var key = checklistKey(id, slot);
        var checked = !!state.checklist.taken[key];
        var slotLabel = t('slots.' + slot);
        return '<label class="cl-slot' + (checked ? ' is-checked' : '') + '">' +
          '<input type="checkbox" class="cl-check" data-check-id="' + esc(id) + '" data-slot="' + esc(slot) + '"' +
          (checked ? ' checked' : '') + ' aria-label="' + esc(t('checklist.slotAria', { name: name, slot: slotLabel })) + '">' +
          '<span>' + esc(slotLabel) + '</span></label>';
      }).join('');
      return '<div class="checklist-row" data-cl="' + esc(id) + '">' +
        '<div class="cl-head"><span aria-hidden="true">' + esc(cat.emoji) + '</span><span>' + esc(name) + '</span></div>' +
        '<div class="cl-slots">' + slotsHtml + '</div>' +
      '</div>';
    }).join('');
    updateChecklistProgress();
  }

  function resetChecklist() {
    state.checklist = { day: todayKey(), taken: {} };
    saveChecklist();
    renderChecklist();
    toast(t('toast.cleared'));
  }

  /* ───────── 공유 ───────── */
  function copyShare() {
    var res = Core.evaluate(DB, state.box);
    var text = Core.buildShareText(DB, res, LANG);
    if (!text) return;
    function fallback() {
      try {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        var ok = document.execCommand('copy');
        document.body.removeChild(ta);
        toast(ok ? t('toast.copied') : t('toast.copyFailed'));
      } catch (e) { toast(t('toast.copyFailed')); }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { toast(t('toast.copied')); }, fallback);
    } else {
      fallback();
    }
  }

  /* ───────── 이벤트 연결 ───────── */
  function bindEvents() {
    var form1 = $('hero-search-form');
    var form2 = $('search-form');
    function submitSearch(e) {
      e.preventDefault();
      var inp = (e.currentTarget && e.currentTarget.querySelector('input')) || $('search-input');
      var q = inp ? inp.value.trim() : '';
      setSearchQuery(q, true);
      var sec = $('search');
      if (sec && sec.scrollIntoView) sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
      if (q) runServerSearch(q);
      var si = $('search-input');
      if (si && window.innerWidth > 860) si.focus();
    }
    if (form1) form1.addEventListener('submit', submitSearch);
    if (form2) form2.addEventListener('submit', submitSearch);

    var si = $('search-input');
    var hi = $('hero-search-input');
    function onInput(e) {
      var q = e.target.value;
      if (e.target === si && hi && hi.value !== q) hi.value = q;
      if (e.target === hi && si && si.value !== q) si.value = q;
      setSearchQuery(q, false);
    }
    if (si) si.addEventListener('input', onInput);
    if (hi) hi.addEventListener('input', onInput);

    var clr = $('search-clear');
    if (clr) clr.addEventListener('click', function () { setSearchQuery('', false); if (si) si.focus(); });

    var pop = $('popular-chips');
    if (pop) pop.addEventListener('click', function (e) {
      var b = e.target.closest('[data-chip]');
      if (!b) return;
      var id = b.getAttribute('data-chip');
      var it = Core.getItem(DB, id);
      if (it) addToBox(id);
    });

    var resList = $('search-results');
    if (resList) resList.addEventListener('click', function (e) {
      var b = e.target.closest('[data-add]');
      if (!b) return;
      addToBox(b.getAttribute('data-add'));
    });

    var pList = $('pillbox-list');
    if (pList) pList.addEventListener('click', function (e) {
      var b = e.target.closest('[data-remove]');
      if (!b) return;
      addToBox(b.getAttribute('data-remove'));
    });

    var pbClear = $('pillbox-clear');
    if (pbClear) pbClear.addEventListener('click', clearBox);

    var top10 = $('top10');
    if (top10) top10.addEventListener('click', function (e) {
      var card = e.target.closest('.top10-card');
      if (!card) return;
      var ids = (card.getAttribute('data-items') || '').split(',').filter(Boolean);
      if (!ids.length) return;
      setBox(ids);
      var v = $('verdict');
      if (v && v.scrollIntoView) v.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });

    var cGrid = $('checklist-grid');
    if (cGrid) cGrid.addEventListener('change', function (e) {
      var cb = e.target.closest('.cl-check');
      if (!cb) return;
      var id = cb.getAttribute('data-check-id');
      var slot = cb.getAttribute('data-slot');
      var key = checklistKey(id, slot);
      if (cb.checked) state.checklist.taken[key] = true;
      else delete state.checklist.taken[key];
      saveChecklist();
      var label = cb.closest('.cl-slot');
      if (label) label.classList.toggle('is-checked', cb.checked);
      updateChecklistProgress();
    });

    var cReset = $('checklist-reset');
    if (cReset) cReset.addEventListener('click', resetChecklist);

    var share = $('verdict-share');
    if (share) share.addEventListener('click', copyShare);

    var langBtns = document.querySelectorAll('.lang-switch button');
    for (var i = 0; i < langBtns.length; i++) {
      langBtns[i].addEventListener('click', function (e) {
        var target = e.currentTarget.getAttribute('data-lang');
        if (!target || target === LANG) return;
        var base = target === 'en' ? '/en/' : '/';
        var hash = state.box.length ? '#box=' + Core.encodeBox(state.box) : '';
        location.href = base + hash;
      });
    }
  }

  /* ───────── 초기화 ───────── */
  function loadConfig() {
    fetchJSON('/api/config', { method: 'GET' }, 8000).then(function (r) {
      var data = r.json || {};
      if (!data.ok) return;
      state.apiConfigured = !!data.apiConfigured;
      state.apiKnown = true;
      setApiStatus(state.apiConfigured ? 'live' : 'off');
    }).catch(function () { setApiStatus('off'); });
  }

  function init() {
    state.checklist = loadChecklist();
    var hashMatch = (location.hash || '').match(/^#box=(.+)$/);
    if (hashMatch) {
      state.box = Core.decodeBox(decodeURIComponent(hashMatch[1]), DB);
    } else {
      state.box = loadStoredBox();
    }
    renderPopularChips();
    renderPillbox();
    renderVerdict();
    renderChecklist();
    setSearchQuery('', false);
    bindEvents();
    loadConfig();
    if (state.box.length >= 2) requestCheck();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
