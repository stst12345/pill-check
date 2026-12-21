#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 (pill.1yeol.com) — 로컬 D1(SQLite) 에뮬레이션 + API 서버.

Cloudflare Pages Functions(`functions/api/[[path]].js`)와 같은 엔드포인트·응답 계약을
로컬 SQLite에서 그대로 구현한다. 실제 API 왕복·브라우저 UI 테스트에 사용한다.

실행:
    python3 local_server.py --port 8793 --fresh --api-mode mock
    python3 local_server.py --port 8793 --fresh --api-mode live   # DATA_GO_KR_API_KEY 필요
    PILL_API_MODE=off python3 local_server.py --port 8793
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import pathlib
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
DEFAULT_DB = ROOT / "local.db"
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
DB = json.loads((ROOT / "data" / "meds.json").read_text(encoding="utf-8"))

SITE_URL = SITE["site"]["url"].rstrip("/")
ADSENSE_CLIENT = SITE["adsense"]["client"]
ADSENSE_ENABLED = bool(SITE["adsense"]["enabled"])
ADSENSE_SLOTS = dict(SITE["adsense"]["slots"])
DATA_NOTICE = "공식 식약처 기준 대표 성분·병용금기 데이터베이스 + API 연동 준비"
CACHE_DAYS = 7
CACHE_TTL_MS = CACHE_DAYS * 24 * 3600 * 1000
ERROR_CACHE_TTL_MS = 3600 * 1000
TIMEOUT_CACHE_TTL_MS = 5 * 60 * 1000
RATE_LIMIT_WINDOW_SEC = 600
RATE_LIMIT_MAX = 60
MAX_BOX = 12
DUR_TIMEOUT_MS = 10000
EDRUG_TIMEOUT_MS = 15000
EDRUG_URL = "https://apis.data.go.kr/1471000/DrbEasyDrugInfoService/getDrbEasyDrugList"
DUR_URL = "https://apis.data.go.kr/1471000/DURPrdlstInfoService03/getUsjntTabooInfoList03"
KST = timezone(timedelta(hours=9))

STOP_TOKENS = {"나트륨", "염산염", "황산염", "타르타르산염", "베실산염", "수산화물", "탄산", "복합", "주사", "캡슐", "정", "겔", "mg", "ml"}
DOSE_RE = re.compile(r"^\d+(\.\d+)?(mg|g|mcg|iu|ml|%|밀리그램|그램)?$", re.I)

SEV_RANK = {"contra": 2, "caution": 1, "safe": 0}
ITEMS_BY_ID = {it["id"]: it for it in DB["items"]}


# ───────────────────────────── 공통 헬퍼 ─────────────────────────────

def now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def iso_from_ms(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


def kst_day_key(ms: int) -> str:
    d = datetime.fromtimestamp(ms / 1000, tz=KST)
    return d.strftime("%Y-%m-%d")


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def norm_text(s) -> str:
    return re.sub(r"\s+", " ", str("" if s is None else s).lower()).strip()


def compact_text(s) -> str:
    return re.sub(r"[\s()\-·・,./]", "", norm_text(s))


def get_item(item_id):
    return ITEMS_BY_ID.get(item_id)


def sanitize_ids(ids):
    out = []
    if not isinstance(ids, list):
        return out
    for raw in ids:
        sid = str("" if raw is None else raw).strip()
        if not sid or sid in out or sid not in ITEMS_BY_ID:
            continue
        out.append(sid)
        if len(out) >= MAX_BOX:
            break
    return out


def item_name(item, lang):
    return item["en"] if lang == "en" else item["ko"]


def item_ingredients(item, lang):
    return item.get("ingredientsEn" if lang == "en" else "ingredientsKo") or []


def item_cautions(item, lang):
    return item.get("cautionsEn" if lang == "en" else "cautionsKo") or []


def item_tips(item, lang):
    return item.get("tipsEn" if lang == "en" else "tipsKo") or []


def search_items(q, lang="ko", limit=8):
    limit = max(1, min(20, int(limit or 8)))
    qn = norm_text(q)
    if not qn:
        out = []
        for pid in DB.get("popular", []):
            it = get_item(pid)
            if it and len(out) < limit:
                out.append(it)
        return out
    tokens = [t for t in qn.split(" ") if t]
    cq = compact_text(qn)
    scored = []
    for idx, item in enumerate(DB["items"]):
        primary = norm_text(item_name(item, lang))
        alias_primary = norm_text(" | ".join(item.get("aliasesEn" if lang == "en" else "aliasesKo") or []))
        aliases_all = norm_text(" | ".join((item.get("aliasesKo") or []) + (item.get("aliasesEn") or [])))
        ings_all = norm_text(" | ".join((item.get("ingredientsKo") or []) + (item.get("ingredientsEn") or [])))
        names_all = norm_text(" | ".join([item.get("ko", ""), item.get("en", "")]))
        summary_all = norm_text(" | ".join([item.get("summaryKo", ""), item.get("summaryEn", "")]))
        fields = " | ".join([names_all, aliases_all, ings_all, summary_all])
        field_compact = compact_text(fields)
        ok = all(tok in fields for tok in tokens)
        if not ok and cq and cq in field_compact:
            ok = True
        if not ok:
            continue
        score = 0
        if primary == cq:
            score += 100
        elif primary.startswith(qn):
            score += 60
        elif qn in primary:
            score += 40
        if qn in names_all:
            score += 20
        if qn in alias_primary:
            score += 25
        if qn in aliases_all:
            score += 15
        if qn in ings_all:
            score += 10
        if qn in summary_all:
            score += 2
        if item["id"] == qn:
            score += 50
        for tok in tokens:
            if tok in alias_primary:
                score += 6
            if tok in ings_all:
                score += 4
            if tok in names_all:
                score += 3
        scored.append((score, -idx, item))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in scored[:limit]]


def _pair_key(a, b):
    return a + "|" + b if a < b else b + "|" + a


def _fmt_tpl(tpl, name):
    return str("" if tpl is None else tpl).replace("{name}", name)


def evaluate(ids):
    clean = sanitize_ids(ids)
    if len(clean) < 2:
        return {
            "ids": clean, "overall": "single" if len(clean) == 1 else "empty",
            "findings": [], "gaps": [], "pairCount": 0,
            "counts": {"contra": 0, "caution": 0, "safe": 0}, "reviewedPairs": 0,
        }
    pair_map = {}
    for rule in DB["interactions"]:
        pair_map.setdefault(_pair_key(rule["a"], rule["b"]), []).append(rule)
    findings = []
    pair_count = 0
    flagged = set()
    for i in range(len(clean)):
        for j in range(i + 1, len(clean)):
            pair_count += 1
            a, b = get_item(clean[i]), get_item(clean[j])
            if not a or not b:
                continue
            key = _pair_key(a["id"], b["id"])
            rules = pair_map.get(key)
            if rules:
                for rule in rules:
                    findings.append({
                        "type": "rule", "a": a["id"], "b": b["id"], "sev": rule["sev"],
                        "gap": int(rule.get("gap") or 0), "src": rule.get("src", "general"),
                        "ko": rule["ko"], "en": rule["en"],
                    })
                    if rule["sev"] != "safe":
                        flagged.add(key)
                continue
            shared = [f for f in a.get("flags", []) if f in b.get("flags", []) and DB["flags"].get(f, {}).get("dup")]
            for flag in shared:
                meta = DB["flags"][flag]
                sev = meta.get("sev", "caution")
                tpl = DB["dupText"].get(sev) or DB["dupText"]["caution"]
                findings.append({
                    "type": "dup", "flag": flag, "a": a["id"], "b": b["id"], "sev": sev, "gap": 0, "src": "general",
                    "ko": {
                        "title": _fmt_tpl(tpl["title"]["ko"], meta["ko"]),
                        "desc": _fmt_tpl(tpl["desc"]["ko"], meta["ko"]),
                        "tip": _fmt_tpl(tpl["tip"]["ko"], meta["ko"]),
                    },
                    "en": {
                        "title": _fmt_tpl(tpl["title"]["en"], meta["en"]),
                        "desc": _fmt_tpl(tpl["desc"]["en"], meta["en"]),
                        "tip": _fmt_tpl(tpl["tip"]["en"], meta["en"]),
                    },
                })
                flagged.add(key)
    findings.sort(key=lambda f: -SEV_RANK.get(f["sev"], 0))
    counts = {"contra": 0, "caution": 0, "safe": 0}
    for f in findings:
        counts[f["sev"]] = counts.get(f["sev"], 0) + 1
    overall = "safe"
    if counts["contra"] > 0:
        overall = "contra"
    elif counts["caution"] > 0:
        overall = "caution"
    gaps = [{"a": f["a"], "b": f["b"], "gap": f["gap"]} for f in findings if f["gap"] > 0]
    return {
        "ids": clean, "overall": overall, "findings": findings, "gaps": gaps,
        "pairCount": pair_count, "reviewedPairs": pair_count - len(flagged), "counts": counts,
    }


def item_match_keywords(item):
    out = []

    def add(s):
        v = norm_text(s)
        if len(v) < 2 or v in STOP_TOKENS or DOSE_RE.match(v) or v in out:
            return
        out.append(v)

    dq = DB.get("durQueries", {}).get(item["id"])
    if dq:
        add(dq)
    add(str(item.get("ko", "")).split("(")[0].strip())
    for ing in item.get("ingredientsKo", []):
        cleaned = re.sub(r"\([^)]*\)", " ", ing)
        for tok in re.split(r"[·,/+()\s]+", cleaned):
            add(tok)
    return out


def match_dur_records(records_by_term, ids):
    items = [get_item(i) for i in ids if get_item(i)]
    if len(items) < 2:
        return []
    records = []
    for term, recs in records_by_term.items():
        records.extend(recs or [])
    kw = {it["id"]: item_match_keywords(it) for it in items}
    matched, seen = [], set()
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            ka, kb = kw[a["id"]], kw[b["id"]]
            pk = _pair_key(a["id"], b["id"])
            for r in records:
                text = norm_text(" ".join([r.get("ingr", ""), r.get("mix", "")]))
                if not text:
                    continue
                if not (any(k in text for k in ka) and any(k in text for k in kb)):
                    continue
                sig = pk + "|" + r.get("ingr", "") + "|" + r.get("mix", "") + "|" + r.get("content", "")
                if sig in seen:
                    continue
                seen.add(sig)
                matched.append({"pair": [a["id"], b["id"]], "ingr": r.get("ingr", ""), "mix": r.get("mix", ""),
                                "content": r.get("content", ""), "remark": r.get("remark", "")})
                if len(matched) >= 20:
                    return matched
    return matched


# ───────────────────────────── D1(SQLite) ─────────────────────────────

SCHEMA = (ROOT / "schema.sql").read_text(encoding="utf-8")


def connect(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(db_path, timeout=15)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def reset_baseline(db_path: str) -> dict:
    con = connect(db_path)
    try:
        for tbl in ("pill_checks", "rate_events", "api_cache"):
            con.execute(f"DELETE FROM {tbl}")
        con.commit()
        return {tbl: con.execute(f"SELECT COUNT(*) AS n FROM {tbl}").fetchone()["n"]
                for tbl in ("pill_checks", "rate_events", "api_cache")}
    finally:
        con.close()


def cache_get(con, key, now, ):
    row = con.execute("SELECT payload, fetched_at, expires_at, source FROM api_cache WHERE cache_key = ?", (key,)).fetchone()
    if not row:
        return None
    exp = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")).timestamp() * 1000
    if exp <= now:
        return None
    return {"payload": json.loads(row["payload"]), "fetchedAt": row["fetched_at"], "source": row["source"]}


def cache_put(con, key, payload_obj, ttl_ms, source, now):
    fetched = iso_from_ms(now)
    expires = iso_from_ms(now + ttl_ms)
    con.execute(
        "INSERT OR REPLACE INTO api_cache (cache_key, payload, fetched_at, expires_at, source) VALUES (?, ?, ?, ?, ?)",
        (key, json.dumps(payload_obj, ensure_ascii=False), fetched, expires, source),
    )
    con.commit()


def rate_limit(con, ip, now):
    client_key = sha256_hex("pill-check:" + ip)[:16]
    cutoff = iso_from_ms(now - RATE_LIMIT_WINDOW_SEC * 1000)
    purge_before = iso_from_ms(now - 24 * 3600 * 1000)
    n = con.execute(
        "SELECT COUNT(*) AS n FROM rate_events WHERE client_key = ? AND created_at >= ?", (client_key, cutoff)
    ).fetchone()["n"]
    if n >= RATE_LIMIT_MAX:
        return False, client_key
    con.execute("INSERT INTO rate_events (client_key, created_at) VALUES (?, ?)", (client_key, iso_from_ms(now)))
    con.execute("DELETE FROM rate_events WHERE created_at < ?", (purge_before,))
    con.commit()
    return True, client_key


# ───────────────────────────── 식약처 API (mock / live / off) ─────────────────────────────

def classify_response(http_status, data, err=None):
    if err == "timeout":
        return "timeout"
    if err:
        return "error"
    if isinstance(data, dict) and "OpenAPI_ServiceResponse" in data:
        h = data["OpenAPI_ServiceResponse"].get("cmmMsgHeader", {})
        code = str(h.get("returnReasonCode", ""))
        msg = str(h.get("errMsg", ""))
        if code == "30" or "SERVICE_KEY_IS_NOT_REGISTERED" in msg:
            return "unregistered"
        return "error"
    if http_status == 403:
        return "unregistered"
    if http_status != 200 or not isinstance(data, dict):
        return "error"
    header = data.get("header") or {}
    if header.get("resultCode") and header["resultCode"] != "00":
        return "error"
    return "ok"


def parse_public_items(data):
    body = (data or {}).get("body") or {}
    items = body.get("items")
    if not items:
        return int(body.get("totalCount") or 0), []
    if isinstance(items, dict):
        items = items.get("item") or []
    if not isinstance(items, list):
        items = [items]
    return int(body.get("totalCount") or len(items)), items


def trim_str(v, mx):
    return re.sub(r"\s+", " ", str("" if v is None else v)).strip()[:mx]


def normalize_edrug_item(it):
    return {
        "itemSeq": trim_str(it.get("itemSeq"), 20),
        "itemName": trim_str(it.get("itemName"), 120),
        "entpName": trim_str(it.get("entpName"), 80),
        "efcyQesitm": trim_str(it.get("efcyQesitm"), 300),
        "useMethodQesitm": trim_str(it.get("useMethodQesitm"), 300),
    }


def normalize_dur_record(it):
    return {
        "ingr": trim_str(it.get("INGR_KOR_NAME"), 60),
        "mix": trim_str(it.get("MIXTURE_INGR_KOR_NAME"), 60),
        "content": trim_str(it.get("PROHBT_CONTENT"), 120),
        "remark": trim_str(it.get("REMARK"), 120),
    }


def fetch_json(url, params, timeout_ms):
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(url + "?" + qs, headers={"User-Agent": "pill-check/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_ms / 1000) as r:
            text = r.read().decode("utf-8", "replace")
            status = r.status
        try:
            data = json.loads(text)
        except Exception:
            data = None
        return status, data, None
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            data = json.loads(raw)
        except Exception:
            data = None
        return e.code, data, None
    except Exception as e:  # timeout/network
        msg = "timeout" if "timed out" in str(e).lower() or isinstance(e, TimeoutError) else "network"
        return 0, None, msg


def mock_edrug(q):
    qn = norm_text(q)
    if "timeout" in qn or "지연" in qn:
        return {"status": "timeout", "items": [], "totalCount": 0}
    found = search_items(q, "ko", 2)
    items = []
    for it in found:
        items.append({
            "itemSeq": "90000000" + str(len(items) + 1),
            "itemName": it["ko"].split(" (")[0] + "정 (" + (it.get("ingredientsKo") or [""])[0] + ")",
            "entpName": "대한약품(주)",
            "efcyQesitm": it.get("summaryKo", ""),
            "useMethodQesitm": (it.get("tipsKo") or [""])[0],
        })
    return {"status": "ok", "items": items, "totalCount": len(items)}


def mock_dur(term):
    tn = norm_text(term)
    if "timeout" in tn or "타임아웃" in tn:
        return {"status": "timeout", "records": [], "totalCount": 0}
    records, seen = [], set()
    for rule in DB["interactions"]:
        a, b = get_item(rule["a"]), get_item(rule["b"])
        if not a or not b:
            continue
        qa = norm_text(DB["durQueries"].get(a["id"], ""))
        qb = norm_text(DB["durQueries"].get(b["id"], ""))
        if tn != qa and tn != qb:
            continue
        ingr = (a.get("ingredientsKo") or [a["ko"]])[0]
        mix = (b.get("ingredientsKo") or [b["ko"]])[0]
        rec = {"ingr": ingr, "mix": mix, "content": rule["ko"]["title"][:120], "remark": rule["sev"]}
        sig = rec["ingr"] + "|" + rec["mix"] + "|" + rec["content"]
        if sig in seen:
            continue
        seen.add(sig)
        records.append(rec)
        if len(records) >= 60:
            break
    return {"status": "ok", "records": records, "totalCount": len(records)}


def edrug_search(q, api_mode, api_key, con, now):
    if api_mode == "off" or not api_key:
        return {"status": "disabled", "items": [], "totalCount": 0, "cached": False}
    cache_key = "edrug:" + norm_text(q)[:40]
    hit = cache_get(con, cache_key, now)
    if hit:
        return {**hit["payload"], "cached": True, "fetchedAt": hit["fetchedAt"]}
    ttl = CACHE_TTL_MS
    if api_mode == "mock":
        payload = mock_edrug(q)
        if payload["status"] == "timeout":
            ttl = TIMEOUT_CACHE_TTL_MS
    else:
        status, data, err = fetch_json(EDRUG_URL, {"serviceKey": api_key, "pageNo": "1", "numOfRows": "5",
                                                    "type": "json", "itemName": q}, EDRUG_TIMEOUT_MS)
        st = classify_response(status, data, err)
        if st == "ok":
            total, items = parse_public_items(data)
            payload = {"status": "ok", "totalCount": total, "items": [normalize_edrug_item(x) for x in items[:5]]}
        elif st == "timeout":
            payload = {"status": "timeout", "items": [], "totalCount": 0}
            ttl = TIMEOUT_CACHE_TTL_MS
        elif st == "unregistered":
            payload = {"status": "unregistered", "items": [], "totalCount": 0}
        else:
            payload = {"status": "error", "items": [], "totalCount": 0}
            ttl = ERROR_CACHE_TTL_MS
    cache_put(con, cache_key, payload, ttl, "edrug", now)
    return {**payload, "cached": False}


def dur_lookup(term, api_mode, api_key, con, now):
    if api_mode == "off" or not api_key:
        return {"status": "disabled", "records": [], "totalCount": 0, "cached": False}
    norm = norm_text(term)[:30]
    cache_key = "dur:" + norm
    hit = cache_get(con, cache_key, now)
    if hit:
        return {**hit["payload"], "cached": True, "fetchedAt": hit["fetchedAt"]}
    ttl = CACHE_TTL_MS
    if api_mode == "mock":
        payload = mock_dur(norm)
        if payload["status"] == "timeout":
            ttl = TIMEOUT_CACHE_TTL_MS
    else:
        status, data, err = fetch_json(DUR_URL, {"serviceKey": api_key, "pageNo": "1", "numOfRows": "100",
                                                  "type": "json", "itemName": norm}, DUR_TIMEOUT_MS)
        st = classify_response(status, data, err)
        if st == "ok":
            total, raw_items = parse_public_items(data)
            seen, records = set(), []
            for raw in raw_items:
                r = normalize_dur_record(raw)
                sig = r["ingr"] + "|" + r["mix"] + "|" + r["content"]
                if sig in seen:
                    continue
                seen.add(sig)
                records.append(r)
                if len(records) >= 60:
                    break
            payload = {"status": "ok", "totalCount": total, "records": records}
        elif st == "timeout":
            payload = {"status": "timeout", "records": [], "totalCount": 0}
            ttl = TIMEOUT_CACHE_TTL_MS
        elif st == "unregistered":
            payload = {"status": "unregistered", "records": [], "totalCount": 0}
        else:
            payload = {"status": "error", "records": [], "totalCount": 0}
            ttl = ERROR_CACHE_TTL_MS
    cache_put(con, cache_key, payload, ttl, "dur", now)
    return {**payload, "cached": False}


def check_dur_live(ids, api_mode, api_key, con, now):
    if api_mode == "off" or not api_key:
        return {"status": "disabled", "matched": [], "queries": 0, "cacheHits": 0, "checkedAt": iso_from_ms(now)}
    if len(ids) < 2:
        return {"status": "ok", "matched": [], "queries": 0, "cacheHits": 0, "checkedAt": iso_from_ms(now)}
    terms = []
    for iid in ids:
        q = DB.get("durQueries", {}).get(iid)
        if q and q not in terms:
            terms.append(q)
    if not terms:
        return {"status": "ok", "matched": [], "queries": 0, "cacheHits": 0, "checkedAt": iso_from_ms(now)}
    results = [dur_lookup(term, api_mode, api_key, con, now) for term in terms]
    records_by_term = {}
    ok_count = cache_hits = timeout_count = unreg_count = 0
    for term, r in zip(terms, results):
        records_by_term[term] = r.get("records", [])
        if r["status"] == "ok":
            ok_count += 1
        if r["status"] == "timeout":
            timeout_count += 1
        if r["status"] == "unregistered":
            unreg_count += 1
        if r.get("cached"):
            cache_hits += 1
    if ok_count == 0:
        if unreg_count > 0 and unreg_count == len(terms):
            status = "unregistered"
        elif timeout_count > 0:
            status = "timeout"
        else:
            status = "error"
    else:
        status = "ok"
    matched = match_dur_records(records_by_term, ids) if status == "ok" else []
    return {"status": status, "matched": matched, "queries": len(terms), "cacheHits": cache_hits,
            "checkedAt": iso_from_ms(now)}


# ───────────────────────────── HTTP 핸들러 ─────────────────────────────

class Handler(SimpleHTTPRequestHandler):
    server_version = "PillCheckLocal/1.0"

    def log_message(self, fmt, *args):  # 조용히
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_file(self, path: pathlib.Path, status=200):
        data = path.read_bytes()
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix in (".html",):
            ctype = "text/html; charset=utf-8"
        elif path.suffix in (".js",):
            ctype = "application/javascript; charset=utf-8"
        elif path.suffix in (".css",):
            ctype = "text/css; charset=utf-8"
        elif path.suffix in (".xml", ".txt"):
            ctype = "application/xml; charset=utf-8" if path.suffix == ".xml" else "text/plain; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _client_ip(self):
        return self.headers.get("CF-Connecting-IP") or self.client_address[0] or "unknown"

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            return self._handle_api("GET", path, parsed)
        return self._handle_static(path)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            return self._handle_api("POST", path, parsed)
        self._send_json({"ok": False, "error": "not_found"}, 404)

    def _handle_static(self, path):
        rel = path.lstrip("/")
        if path == "/" or path == "":
            target = PUBLIC / "index.html"
        elif path == "/en" or path == "/en/":
            target = PUBLIC / "en" / "index.html"
        elif path == "/privacy":
            target = PUBLIC / "privacy.html"
        elif path == "/en/privacy":
            target = PUBLIC / "en" / "privacy.html"
        else:
            target = (PUBLIC / rel).resolve()
            try:
                target.relative_to(PUBLIC.resolve())
            except ValueError:
                return self._send_file(PUBLIC / "404.html", 404)
        if target.is_dir():
            target = target / "index.html"
        if not target.exists():
            return self._send_file(PUBLIC / "404.html", 404)
        return self._send_file(target, 200)

    def _handle_api(self, method, path, parsed):
        route = re.sub(r"^/api/?", "", path).rstrip("/")
        now = now_ms()
        con = connect(self.server.db_path)
        try:
            api_mode = self.server.api_mode
            api_key = self.server.api_key
            if route == "health":
                if method not in ("GET", "HEAD"):
                    return self._send_json({"ok": False, "error": "method_not_allowed"}, 405)
                try:
                    con.execute("SELECT 1 AS one").fetchone()
                    db_state = "ok"
                except Exception:
                    db_state = "error"
                return self._send_json({"ok": True, "db": db_state, "runtime": "local-sqlite-emulation",
                                        "apiConfigured": bool(api_key) and api_mode != "off",
                                        "notice": DATA_NOTICE, "cacheDays": CACHE_DAYS})
            if route == "config":
                if method not in ("GET", "HEAD"):
                    return self._send_json({"ok": False, "error": "method_not_allowed"}, 405)
                return self._send_json({
                    "ok": True, "siteUrl": SITE_URL,
                    "adsense": {"enabled": ADSENSE_ENABLED, "client": ADSENSE_CLIENT, "slots": ADSENSE_SLOTS},
                    "apiConfigured": bool(api_key) and api_mode != "off",
                    "notice": DATA_NOTICE, "cacheDays": CACHE_DAYS,
                    "embedded": {"items": DB["meta"]["itemCount"], "interactions": DB["meta"]["interactionCount"]},
                })
            if route == "stats":
                if method not in ("GET", "HEAD"):
                    return self._send_json({"ok": False, "error": "method_not_allowed"}, 405)
                day = kst_day_key(now)
                today = con.execute("SELECT COUNT(*) AS checks FROM pill_checks WHERE day = ?", (day,)).fetchone()["checks"]
                total = con.execute("SELECT COUNT(*) AS checks FROM pill_checks").fetchone()["checks"]
                return self._send_json({"ok": True, "stats": {"day": day, "today": {"checks": today}, "total": {"checks": total}}})
            if route == "search":
                if method not in ("GET", "HEAD"):
                    return self._send_json({"ok": False, "error": "method_not_allowed"}, 405)
                qs = urllib.parse.parse_qs(parsed.query)
                q = trim_str((qs.get("q") or [""])[0], 40)
                lang = "en" if (qs.get("lang") or ["ko"])[0] == "en" else "ko"
                if not q:
                    return self._send_json({"ok": False, "error": "missing_query"}, 400)
                allowed, _ = rate_limit(con, self._client_ip(), now)
                if not allowed:
                    return self._send_json({"ok": False, "error": "rate_limited"}, 429)
                embedded = [{"id": it["id"], "ko": it["ko"], "en": it["en"], "category": it["category"]}
                            for it in search_items(q, lang, 8)]
                live = edrug_search(q, api_mode, api_key, con, now)
                return self._send_json({"ok": True, "query": q, "embedded": embedded, "live": live, "notice": DATA_NOTICE})
            if route == "check":
                if method != "POST":
                    return self._send_json({"ok": False, "error": "method_not_allowed"}, 405)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw.decode("utf-8"))
                except Exception:
                    return self._send_json({"ok": False, "error": "invalid_json"}, 400)
                if not isinstance(body, dict) or not isinstance(body.get("ids"), list):
                    return self._send_json({"ok": False, "error": "invalid_payload"}, 400)
                if isinstance(body.get("website"), str) and body["website"].strip():
                    return self._send_json({"ok": False, "error": "spam"}, 400)
                if len(body["ids"]) < 1 or len(body["ids"]) > MAX_BOX:
                    return self._send_json({"ok": False, "error": "invalid_payload"}, 400)
                ids = sanitize_ids(body["ids"])
                unique_input = list(dict.fromkeys(str(x) for x in body["ids"]))
                if len(ids) != len(unique_input) or len(ids) < 1:
                    return self._send_json({"ok": False, "error": "invalid_payload"}, 400)
                allowed, _ = rate_limit(con, self._client_ip(), now)
                if not allowed:
                    return self._send_json({"ok": False, "error": "rate_limited"}, 429)
                combo_key = sha256_hex("combo:" + ",".join(sorted(ids)))[:32]
                cache_key = "check:" + combo_key
                hit = cache_get(con, cache_key, now)
                if hit:
                    p = hit["payload"]
                    return self._send_json({"ok": True, "cached": True, "result": p["result"],
                                            "dur": {**p["dur"], "cached": True}, "notice": DATA_NOTICE})
                result = evaluate(ids)
                dur = check_dur_live(ids, api_mode, api_key, con, now)
                if dur["status"] in ("ok", "disabled", "unregistered"):
                    cache_put(con, cache_key, {"result": result, "dur": dur}, CACHE_TTL_MS, "check", now)
                con.execute(
                    "INSERT INTO pill_checks (combo_key, item_count, overall, day, created_at) VALUES (?, ?, ?, ?, ?)",
                    (combo_key, len(ids), result["overall"], kst_day_key(now), iso_from_ms(now)),
                )
                con.commit()
                return self._send_json({"ok": True, "cached": False, "result": result, "dur": dur, "notice": DATA_NOTICE})
            return self._send_json({"ok": False, "error": "not_found"}, 404)
        finally:
            con.close()


def create_server(port=0, db_path=None, api_mode=None, api_key=None, verbose=False):
    """테스트/CLI용 서버를 만든다. api_mode: mock|live|off (기본 off)."""
    db_path = str(db_path or DEFAULT_DB)
    connect(db_path).close()
    mode = api_mode or os.environ.get("PILL_API_MODE", "off")
    key = api_key if api_key is not None else os.environ.get("DATA_GO_KR_API_KEY", "")
    srv = ThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
    srv.db_path = db_path
    srv.api_mode = mode
    srv.api_key = key if mode != "off" else ""
    srv.verbose = verbose
    return srv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8793)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--api-mode", choices=["off", "mock", "live"], default=None)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    if args.fresh:
        reset_baseline(args.db)
    srv = create_server(args.port, args.db, args.api_mode, verbose=args.verbose)
    print(f"pill-check local server: http://127.0.0.1:{args.port} (api_mode={srv.api_mode}, db={args.db})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
