// 💊 내 약·영양제 병용금기 체크기 (pill.1yeol.com) — Cloudflare Pages Functions API (D1)
// 라우트: /api/*  (functions/api/[[path]].js)
// - GET  /api/health  : D1 연결 상태 · API 설정 여부
// - GET  /api/config  : 사이트·애드센스 슬롯·API 모드
// - GET  /api/search?q=...&lang=ko : 내장 DB 검색 + 식약처 e약은요 실시간 검색(D1 7일 캐시)
// - POST /api/check   : { ids: [...] } → 병용금기 판정(내장 DB) + 식약처 DUR 병용금기 실시간 일치(D1 7일 캐시)
// - GET  /api/stats   : 오늘/전체 익명 조합 조회 수
// 무료 한도 방어: 식약처 API 결과 D1 7일 캐시 + IP 해시당 10분 60회 요청 제한

import { PillCore } from '../_lib/core.js';
import { PILL_DB } from '../_lib/db-data.js';

export const SITE_URL = 'https://pill.1yeol.com';
export const ADSENSE_CLIENT = 'ca-pub-3132562341790872';
export const ADSENSE_ENABLED = true;
export const ADSENSE_SLOTS = { top: '8039389961', mid: '9877893278', bottom: '6303636461' };
export const DATA_NOTICE = '공식 식약처 기준 대표 성분·병용금기 데이터베이스 + API 연동 준비';
export const CACHE_DAYS = 7;

export const RATE_LIMIT_WINDOW_SEC = 600;
export const RATE_LIMIT_MAX = 60;
export const CACHE_TTL_MS = CACHE_DAYS * 24 * 3600 * 1000;
export const ERROR_CACHE_TTL_MS = 3600 * 1000;
export const TIMEOUT_CACHE_TTL_MS = 5 * 60 * 1000;
export const DUR_TIMEOUT_MS = 10000;
export const EDRUG_TIMEOUT_MS = 15000;

export const EDRUG_URL = 'https://apis.data.go.kr/1471000/DrbEasyDrugInfoService/getDrbEasyDrugList';
export const DUR_URL = 'https://apis.data.go.kr/1471000/DURPrdlstInfoService03/getUsjntTabooInfoList03';

const JSON_HEADERS = {
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
};

const STOP_TOKENS = new Set(['나트륨', '염산염', '황산염', '타르타르산염', '베실산염', '수산화물', '탄산', '복합', '주사', '캡슐', '정', '겔', 'mg', 'ml']);
const DOSE_RE = /^\d+(\.\d+)?(mg|g|mcg|iu|ml|%|밀리그램|그램)?$/i;

export function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });
}

export function kstDayKey(ms) {
  return new Date(ms + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

export async function sha256Hex(text) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, '0')).join('');
}

/* ── D1 캐시 ── */
async function cacheGet(env, key, nowMs) {
  try {
    const row = await env.DB.prepare(
      'SELECT payload, fetched_at, expires_at, source FROM api_cache WHERE cache_key = ?'
    ).bind(key).first();
    if (!row) return null;
    if (Date.parse(row.expires_at) <= nowMs) return null;
    return { payload: JSON.parse(row.payload), fetchedAt: row.fetched_at, source: row.source };
  } catch (e) {
    return null;
  }
}

async function cachePut(env, key, payloadObj, ttlMs, source, nowMs) {
  const fetchedAt = new Date(nowMs).toISOString();
  const expiresAt = new Date(nowMs + ttlMs).toISOString();
  try {
    await env.DB.prepare(
      'INSERT OR REPLACE INTO api_cache (cache_key, payload, fetched_at, expires_at, source) VALUES (?, ?, ?, ?, ?)'
    ).bind(key, JSON.stringify(payloadObj), fetchedAt, expiresAt, source).run();
  } catch (e) { /* 캐시 실패는 응답에 영향 없음 */ }
}

/* ── IP 해시 rate limit ── */
async function checkRateLimit(env, request, nowMs) {
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const clientKey = (await sha256Hex('pill-check:' + ip)).slice(0, 16);
  const cutoff = new Date(nowMs - RATE_LIMIT_WINDOW_SEC * 1000).toISOString();
  const purgeBefore = new Date(nowMs - 24 * 3600 * 1000).toISOString();
  try {
    const row = await env.DB.prepare(
      'SELECT COUNT(*) AS n FROM rate_events WHERE client_key = ? AND created_at >= ?'
    ).bind(clientKey, cutoff).first();
    if (row && Number(row.n) >= RATE_LIMIT_MAX) return { allowed: false, clientKey };
    await env.DB.batch([
      env.DB.prepare('INSERT INTO rate_events (client_key, created_at) VALUES (?, ?)').bind(clientKey, new Date(nowMs).toISOString()),
      env.DB.prepare('DELETE FROM rate_events WHERE created_at < ?').bind(purgeBefore),
    ]);
    return { allowed: true, clientKey };
  } catch (e) {
    return { allowed: true, clientKey, dbError: true };
  }
}

/* ── 식약처 공공데이터 호출 ── */
export async function fetchPublicDataJson(url, params, timeoutMs, fetchImpl = fetch) {
  const qs = new URLSearchParams(params);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetchImpl(url + '?' + qs.toString(), {
      method: 'GET',
      headers: { 'User-Agent': 'pill-check/1.0', Accept: 'application/json' },
      signal: ctrl.signal,
    });
    const text = await res.text();
    let data = null;
    try { data = JSON.parse(text); } catch (e) { data = null; }
    return { httpStatus: res.status, data, text };
  } catch (e) {
    const aborted = e && (e.name === 'AbortError' || String(e).indexOf('abort') !== -1);
    return { httpStatus: 0, data: null, error: aborted ? 'timeout' : 'network' };
  } finally {
    clearTimeout(timer);
  }
}

export function classifyPublicDataResponse(res) {
  if (!res) return 'error';
  if (res.error === 'timeout') return 'timeout';
  if (res.error) return 'error';
  const data = res.data;
  if (data && data.OpenAPI_ServiceResponse) {
    const h = data.OpenAPI_ServiceResponse.cmmMsgHeader || {};
    const code = String(h.returnReasonCode || '');
    const msg = String(h.errMsg || '');
    if (code === '30' || msg.indexOf('SERVICE_KEY_IS_NOT_REGISTERED') !== -1) return 'unregistered';
    return 'error';
  }
  if (res.httpStatus === 403) return 'unregistered';
  if (res.httpStatus !== 200 || !data) return 'error';
  const header = data.header || {};
  if (header.resultCode && header.resultCode !== '00') return 'error';
  return 'ok';
}

function parseItems(data) {
  const body = (data && data.body) || {};
  let items = body.items;
  if (!items) return { totalCount: Number(body.totalCount) || 0, items: [] };
  if (!Array.isArray(items)) items = items.item ? (Array.isArray(items.item) ? items.item : [items.item]) : [items];
  return { totalCount: Number(body.totalCount) || items.length, items };
}

function trimStr(v, max) {
  return String(v == null ? '' : v).replace(/\s+/g, ' ').trim().slice(0, max);
}

export function normalizeEdrugItem(it) {
  return {
    itemSeq: trimStr(it.itemSeq, 20),
    itemName: trimStr(it.itemName, 120),
    entpName: trimStr(it.entpName, 80),
    efcyQesitm: trimStr(it.efcyQesitm, 300),
    useMethodQesitm: trimStr(it.useMethodQesitm, 300),
  };
}

export function normalizeDurRecord(it) {
  return {
    ingr: trimStr(it.INGR_KOR_NAME, 60),
    mix: trimStr(it.MIXTURE_INGR_KOR_NAME, 60),
    content: trimStr(it.PROHBT_CONTENT, 120),
    remark: trimStr(it.REMARK, 120),
  };
}

export async function edrugSearch(q, env, nowMs, fetchImpl = fetch) {
  const key = String(env.DATA_GO_KR_API_KEY || '');
  if (!key) return { status: 'disabled', items: [], totalCount: 0, cached: false };
  const cacheKey = 'edrug:' + PillCore.normText(q).slice(0, 40);
  const hit = await cacheGet(env, cacheKey, nowMs);
  if (hit) return Object.assign({}, hit.payload, { cached: true, fetchedAt: hit.fetchedAt });
  const res = await fetchPublicDataJson(EDRUG_URL, {
    serviceKey: key, pageNo: '1', numOfRows: '5', type: 'json', itemName: q,
  }, EDRUG_TIMEOUT_MS, fetchImpl);
  const status = classifyPublicDataResponse(res);
  let payload;
  let ttl = CACHE_TTL_MS;
  if (status === 'ok') {
    const parsed = parseItems(res.data);
    payload = { status: 'ok', totalCount: parsed.totalCount, items: parsed.items.slice(0, 5).map(normalizeEdrugItem) };
  } else if (status === 'unregistered') {
    payload = { status: 'unregistered', items: [], totalCount: 0 };
  } else if (status === 'timeout') {
    payload = { status: 'timeout', items: [], totalCount: 0 };
    ttl = TIMEOUT_CACHE_TTL_MS;
  } else {
    payload = { status: 'error', items: [], totalCount: 0 };
    ttl = ERROR_CACHE_TTL_MS;
  }
  await cachePut(env, cacheKey, payload, ttl, 'edrug', nowMs);
  return Object.assign({}, payload, { cached: false });
}

export async function durLookup(term, env, nowMs, fetchImpl = fetch) {
  const key = String(env.DATA_GO_KR_API_KEY || '');
  if (!key) return { status: 'disabled', records: [], totalCount: 0, cached: false };
  const norm = PillCore.normText(term).slice(0, 30);
  const cacheKey = 'dur:' + norm;
  const hit = await cacheGet(env, cacheKey, nowMs);
  if (hit) return Object.assign({}, hit.payload, { cached: true, fetchedAt: hit.fetchedAt });
  const res = await fetchPublicDataJson(DUR_URL, {
    serviceKey: key, pageNo: '1', numOfRows: '100', type: 'json', itemName: norm,
  }, DUR_TIMEOUT_MS, fetchImpl);
  const status = classifyPublicDataResponse(res);
  let payload;
  let ttl = CACHE_TTL_MS;
  if (status === 'ok') {
    const parsed = parseItems(res.data);
    const seen = new Set();
    const records = [];
    for (const raw of parsed.items) {
      const r = normalizeDurRecord(raw);
      const k = r.ingr + '|' + r.mix + '|' + r.content;
      if (seen.has(k)) continue;
      seen.add(k);
      records.push(r);
      if (records.length >= 60) break;
    }
    payload = { status: 'ok', totalCount: parsed.totalCount, records };
  } else if (status === 'unregistered') {
    payload = { status: 'unregistered', records: [], totalCount: 0 };
  } else if (status === 'timeout') {
    payload = { status: 'timeout', records: [], totalCount: 0 };
    ttl = TIMEOUT_CACHE_TTL_MS;
  } else {
    payload = { status: 'error', records: [], totalCount: 0 };
    ttl = ERROR_CACHE_TTL_MS;
  }
  await cachePut(env, cacheKey, payload, ttl, 'dur', nowMs);
  return Object.assign({}, payload, { cached: false });
}

/* ── DUR 레코드 ↔ 내장 약품 매칭 ── */
export function itemMatchKeywords(item) {
  if (!item) return [];
  const out = [];
  const add = (s) => {
    const v = PillCore.normText(s);
    if (v.length < 2 || STOP_TOKENS.has(v) || DOSE_RE.test(v)) return;
    if (out.indexOf(v) === -1) out.push(v);
  };
  const dq = (PILL_DB.durQueries || {})[item.id];
  if (dq) add(dq);
  const baseKo = String(item.ko || '').split('(')[0].trim();
  add(baseKo);
  for (const ing of (item.ingredientsKo || [])) {
    const cleaned = String(ing).replace(/\([^)]*\)/g, ' ');
    for (const tok of cleaned.split(/[·,/+()\s]+/)) add(tok);
  }
  return out;
}

export function matchDurRecords(recordsByTerm, ids) {
  const items = ids.map((id) => PillCore.getItem(PILL_DB, id)).filter(Boolean);
  if (items.length < 2) return [];
  const records = [];
  for (const term of Object.keys(recordsByTerm)) {
    for (const r of (recordsByTerm[term] || [])) records.push(r);
  }
  const kw = {};
  for (const it of items) kw[it.id] = itemMatchKeywords(it);
  const matched = [];
  const seen = new Set();
  for (let i = 0; i < items.length; i++) {
    for (let j = i + 1; j < items.length; j++) {
      const a = items[i], b = items[j];
      const ka = kw[a.id], kb = kw[b.id];
      const pk = PillCore.pairKey(a.id, b.id);
      for (const r of records) {
        const text = PillCore.normText([r.ingr, r.mix].join(' '));
        if (!text) continue;
        const aHit = ka.some((k) => text.indexOf(k) !== -1);
        const bHit = kb.some((k) => text.indexOf(k) !== -1);
        if (!(aHit && bHit)) continue;
        const sig = pk + '|' + r.ingr + '|' + r.mix + '|' + r.content;
        if (seen.has(sig)) continue;
        seen.add(sig);
        matched.push({ pair: [a.id, b.id], ingr: r.ingr, mix: r.mix, content: r.content, remark: r.remark });
        if (matched.length >= 20) return matched;
      }
    }
  }
  return matched;
}

export async function checkDurLive(ids, env, nowMs, fetchImpl = fetch) {
  const key = String(env.DATA_GO_KR_API_KEY || '');
  if (!key) return { status: 'disabled', matched: [], queries: 0, cacheHits: 0, checkedAt: new Date(nowMs).toISOString() };
  if (ids.length < 2) return { status: 'ok', matched: [], queries: 0, cacheHits: 0, checkedAt: new Date(nowMs).toISOString() };
  const terms = [];
  for (const id of ids) {
    const q = (PILL_DB.durQueries || {})[id];
    if (q && terms.indexOf(q) === -1) terms.push(q);
  }
  if (!terms.length) return { status: 'ok', matched: [], queries: 0, cacheHits: 0, checkedAt: new Date(nowMs).toISOString() };
  const results = await Promise.all(terms.map((term) => durLookup(term, env, nowMs, fetchImpl)));
  const recordsByTerm = {};
  let okCount = 0, cacheHits = 0, timeoutCount = 0, unregCount = 0;
  terms.forEach((term, idx) => {
    const r = results[idx];
    recordsByTerm[term] = r.records || [];
    if (r.status === 'ok') okCount++;
    if (r.status === 'timeout') timeoutCount++;
    if (r.status === 'unregistered') unregCount++;
    if (r.cached) cacheHits++;
  });
  let status = 'ok';
  if (okCount === 0) {
    if (unregCount > 0 && unregCount === terms.length) status = 'unregistered';
    else if (timeoutCount > 0) status = 'timeout';
    else status = 'error';
  }
  const matched = status === 'ok' ? matchDurRecords(recordsByTerm, ids) : [];
  return { status, matched, queries: terms.length, cacheHits, checkedAt: new Date(nowMs).toISOString() };
}

/* ── 핸들러 ── */
async function handleHealth(env) {
  try {
    await env.DB.prepare('SELECT 1 AS one').first();
    return json({
      ok: true, db: 'ok', runtime: 'cloudflare-pages-functions',
      apiConfigured: Boolean(env.DATA_GO_KR_API_KEY), notice: DATA_NOTICE, cacheDays: CACHE_DAYS,
    });
  } catch (e) {
    return json({ ok: true, db: 'error', runtime: 'cloudflare-pages-functions', apiConfigured: Boolean(env.DATA_GO_KR_API_KEY) });
  }
}

function handleConfig(env) {
  return json({
    ok: true,
    siteUrl: SITE_URL,
    adsense: { enabled: ADSENSE_ENABLED, client: ADSENSE_CLIENT, slots: ADSENSE_SLOTS },
    apiConfigured: Boolean(env.DATA_GO_KR_API_KEY),
    notice: DATA_NOTICE,
    cacheDays: CACHE_DAYS,
    embedded: { items: PILL_DB.meta.itemCount, interactions: PILL_DB.meta.interactionCount },
  });
}

async function handleStats(env, nowMs) {
  try {
    const day = kstDayKey(nowMs);
    const today = await env.DB.prepare('SELECT COUNT(*) AS checks FROM pill_checks WHERE day = ?').bind(day).first();
    const total = await env.DB.prepare('SELECT COUNT(*) AS checks FROM pill_checks').first();
    return json({ ok: true, stats: { day, today: { checks: Number(today && today.checks) || 0 }, total: { checks: Number(total && total.checks) || 0 } } });
  } catch (e) {
    return json({ ok: false, error: 'stats_unavailable' }, 503);
  }
}

async function handleSearch(request, env, url) {
  const q = trimStr(url.searchParams.get('q'), 40);
  const lang = url.searchParams.get('lang') === 'en' ? 'en' : 'ko';
  if (!q) return json({ ok: false, error: 'missing_query' }, 400);
  const nowMs = Date.now();
  const rl = await checkRateLimit(env, request, nowMs);
  if (!rl.allowed) return json({ ok: false, error: 'rate_limited' }, 429);
  const embedded = PillCore.searchItems(PILL_DB, q, lang, 8).map((it) => ({
    id: it.id, ko: it.ko, en: it.en, category: it.category,
  }));
  const live = await edrugSearch(q, env, nowMs);
  return json({ ok: true, query: q, embedded, live, notice: DATA_NOTICE });
}

async function handleCheck(request, env) {
  let body;
  try { body = await request.json(); } catch (e) { return json({ ok: false, error: 'invalid_json' }, 400); }
  if (!body || typeof body !== 'object' || !Array.isArray(body.ids)) return json({ ok: false, error: 'invalid_payload' }, 400);
  if (typeof body.website === 'string' && body.website.trim() !== '') return json({ ok: false, error: 'spam' }, 400);
  if (body.ids.length < 1 || body.ids.length > PillCore.MAX_BOX) return json({ ok: false, error: 'invalid_payload' }, 400);
  const ids = PillCore.sanitizeIds(PILL_DB, body.ids);
  const uniqueInput = Array.from(new Set(body.ids.map((x) => String(x))));
  if (ids.length !== uniqueInput.length || ids.length < 1) return json({ ok: false, error: 'invalid_payload' }, 400);

  const nowMs = Date.now();
  const rl = await checkRateLimit(env, request, nowMs);
  if (!rl.allowed) return json({ ok: false, error: 'rate_limited' }, 429);

  const comboKey = (await sha256Hex('combo:' + ids.slice().sort().join(','))).slice(0, 32);
  const cacheKey = 'check:' + comboKey;
  const hit = await cacheGet(env, cacheKey, nowMs);
  if (hit) {
    const p = hit.payload;
    return json({ ok: true, cached: true, result: p.result, dur: Object.assign({}, p.dur, { cached: true }), notice: DATA_NOTICE });
  }

  const result = PillCore.evaluate(PILL_DB, ids);
  const dur = await checkDurLive(ids, env, nowMs);
  const cacheable = dur.status === 'ok' || dur.status === 'disabled' || dur.status === 'unregistered';
  if (cacheable) {
    await cachePut(env, cacheKey, { result, dur }, CACHE_TTL_MS, 'check', nowMs);
  }
  try {
    const nowIso = new Date(nowMs).toISOString();
    await env.DB.prepare(
      'INSERT INTO pill_checks (combo_key, item_count, overall, day, created_at) VALUES (?, ?, ?, ?, ?)'
    ).bind(comboKey, ids.length, result.overall, kstDayKey(nowMs), nowIso).run();
  } catch (e) { /* 통계 실패는 응답에 영향 없음 */ }
  return json({ ok: true, cached: false, result, dur, notice: DATA_NOTICE });
}

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const path = url.pathname.replace(/^\/api\/?/, '').replace(/\/+$/, '');
  const method = request.method.toUpperCase();
  const nowMs = Date.now();

  if (path === 'health') {
    if (method !== 'GET' && method !== 'HEAD') return json({ ok: false, error: 'method_not_allowed' }, 405);
    return handleHealth(env);
  }
  if (path === 'config') {
    if (method !== 'GET' && method !== 'HEAD') return json({ ok: false, error: 'method_not_allowed' }, 405);
    return handleConfig(env);
  }
  if (path === 'stats') {
    if (method !== 'GET' && method !== 'HEAD') return json({ ok: false, error: 'method_not_allowed' }, 405);
    return handleStats(env, nowMs);
  }
  if (path === 'search') {
    if (method !== 'GET' && method !== 'HEAD') return json({ ok: false, error: 'method_not_allowed' }, 405);
    return handleSearch(request, env, url);
  }
  if (path === 'check') {
    if (method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
    return handleCheck(request, env);
  }
  return json({ ok: false, error: 'not_found' }, 404);
}
