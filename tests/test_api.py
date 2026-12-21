#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 — 로컬 API 서버(SQLite D1 에뮬레이션) 왕복 테스트.

실행: python3 tests/test_api.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import local_server as ls  # noqa: E402

SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SLOTS = SITE["adsense"]["slots"]
NOTICE = "공식 식약처 기준 대표 성분·병용금기 데이터베이스 + API 연동 준비"

passes = 0
fails: list[str] = []


def check(name, got, want):
    global passes
    if got == want:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}: {got!r} (기대 {want!r})")


def check_true(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http(base, path, method="GET", body=None, headers=None, raw=None):
    h = {"User-Agent": "Mozilla/5.0 pill-check-test"}
    if headers:
        h.update(headers)
    data = raw
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(base + path, data=data, method=method, headers=h)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def jbody(b):
    return json.loads(b.decode("utf-8"))


class Server:
    def __init__(self, mode="mock", api_key="test-key"):
        self.db = tempfile.mktemp(suffix=".db")
        self.srv = ls.create_server(0, self.db, mode, api_key)
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        try:
            pathlib.Path(self.db).unlink(missing_ok=True)
        except Exception:
            pass

    def sql(self, q, params=()):
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute(q, params).fetchall()]
        finally:
            con.close()


def main():
    s = Server("mock", "test-key")
    try:
        print("== health / config / stats ==")
        st, _, b = http(s.base, "/api/health")
        j = jbody(b)
        check("health 200", st, 200)
        check("health ok", j["ok"], True)
        check("health db ok", j["db"], "ok")
        check("health apiConfigured", j["apiConfigured"], True)
        check("health notice", j["notice"], NOTICE)
        check("health cacheDays", j["cacheDays"], 7)
        st, _, b = http(s.base, "/api/config")
        j = jbody(b)
        check("config 200", st, 200)
        check("config slots", j["adsense"]["slots"], SLOTS)
        check("config client", j["adsense"]["client"], "ca-pub-3132562341790872")
        check("config enabled", j["adsense"]["enabled"], True)
        check("config apiConfigured", j["apiConfigured"], True)
        check("config notice", j["notice"], NOTICE)
        check("config cacheDays", j["cacheDays"], 7)
        check("config embedded items", j["embedded"]["items"], 54)
        check("config embedded interactions", j["embedded"]["interactions"], 108)
        check("config siteUrl", j["siteUrl"], "https://pill.1yeol.com")
        st, _, b = http(s.base, "/api/stats")
        j = jbody(b)
        check("stats baseline", j["stats"]["today"]["checks"], 0)
        check("stats baseline total", j["stats"]["total"]["checks"], 0)

        print("== /api/search (mock) ==")
        st, _, b = http(s.base, "/api/search?q=" + urllib.parse.quote("타이레놀"))
        j = jbody(b)
        check("search 200", st, 200)
        check("search ok", j["ok"], True)
        check("search embedded first", j["embedded"][0]["id"], "tylenol")
        check("search live status", j["live"]["status"], "ok")
        check("search live cached false", j["live"]["cached"], False)
        check_true("search live items 있음", len(j["live"]["items"]) >= 1)
        check_true("search live itemName", "타이레놀" in j["live"]["items"][0]["itemName"])
        check("search notice", j["notice"], NOTICE)
        rows = s.sql("SELECT cache_key, source FROM api_cache WHERE cache_key LIKE 'edrug:%'")
        check("edrug cache row", len(rows), 1)
        check("edrug cache source", rows[0]["source"], "edrug")
        exp = s.sql("SELECT (julianday(expires_at) - julianday(fetched_at)) * 24 AS hours FROM api_cache WHERE cache_key LIKE 'edrug:%'")
        check("edrug cache 7일", round(exp[0]["hours"]), 168)
        st, _, b = http(s.base, "/api/search?q=" + urllib.parse.quote("타이레놀"))
        j2 = jbody(b)
        check("search 2nd cached true", j2["live"]["cached"], True)
        check("search 2nd same items", len(j2["live"]["items"]), len(j["live"]["items"]))
        st, _, b = http(s.base, "/api/search?q=timeout")
        j = jbody(b)
        check("search timeout status", j["live"]["status"], "timeout")
        check("search timeout cached false", j["live"]["cached"], False)
        st, _, b = http(s.base, "/api/search?q=timeout")
        check("search timeout 2nd cached", jbody(b)["live"]["cached"], True)
        st, _, b = http(s.base, "/api/search?q=" + urllib.parse.quote("tylenol") + "&lang=en")
        check("search lang=en", jbody(b)["embedded"][0]["id"], "tylenol")
        st, _, b = http(s.base, "/api/search")
        check("search no q → 400", (st, jbody(b)["error"]), (400, "missing_query"))
        st, _, b = http(s.base, "/api/search", method="POST", body={})
        check("search POST → 405", (st, jbody(b)["error"]), (405, "method_not_allowed"))

        print("== /api/check (mock) ==")
        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"]})
        j = jbody(b)
        check("check 200", st, 200)
        check("check ok", j["ok"], True)
        check("check cached false", j["cached"], False)
        check("check result overall", j["result"]["overall"], "contra")
        check("check result finding type", j["result"]["findings"][0]["type"], "rule")
        check_true("check result 제목", "아세트아미노펜 중복" in j["result"]["findings"][0]["ko"]["title"])
        check("check dur status", j["dur"]["status"], "ok")
        check_true("check dur matched >=1", len(j["dur"]["matched"]) >= 1, str(j["dur"]["matched"])[:200])
        check("check dur queries (중복 durQuery 합침)", j["dur"]["queries"], 1)
        check("check notice", j["notice"], NOTICE)
        rows = s.sql("SELECT source, cache_key FROM api_cache WHERE source IN ('dur','check') ORDER BY source")
        check_true("dur·check 캐시 저장", any(r["source"] == "dur" for r in rows) and any(r["source"] == "check" for r in rows), str(rows))
        check("pill_checks row 1", s.sql("SELECT COUNT(*) AS n FROM pill_checks")[0]["n"], 1)
        check("pill_checks overall", s.sql("SELECT overall, item_count FROM pill_checks")[0], {"overall": "contra", "item_count": 2})
        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"]})
        j2 = jbody(b)
        check("check 2nd cached true", j2["cached"], True)
        check("check 2nd dur cached true", j2["dur"]["cached"], True)
        check("check 2nd pill_checks 그대로", s.sql("SELECT COUNT(*) AS n FROM pill_checks")[0]["n"], 1)
        check("check 2nd same overall", j2["result"]["overall"], "contra")

        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["aspirin", "methotrexate"]})
        j = jbody(b)
        check("check aspirin+mtx caution", j["result"]["overall"], "caution")
        check("check aspirin+mtx dur ok", j["dur"]["status"], "ok")
        m = j["dur"]["matched"]
        check_true("check aspirin+mtx DUR 일치", len(m) >= 1 and any("아스피린" in (x["ingr"] + x["mix"]) and "메토트렉세이트" in (x["ingr"] + x["mix"]) for x in m), str(m)[:300])
        check("pill_checks row 2", s.sql("SELECT COUNT(*) AS n FROM pill_checks")[0]["n"], 2)

        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["tylenol"]})
        j = jbody(b)
        check("check single overall", j["result"]["overall"], "single")
        check("check single dur matched 0", j["dur"]["matched"], [])
        check("pill_checks row 3", s.sql("SELECT COUNT(*) AS n FROM pill_checks")[0]["n"], 3)

        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["tylenol", "tylenol"]})
        check("check 중복 id → single로 정리", jbody(b)["result"]["overall"], "single")

        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"], "website": "http://spam"})
        check("check honeypot → 400 spam", (st, jbody(b)["error"]), (400, "spam"))
        st, _, b = http(s.base, "/api/check", "POST", {"ids": []})
        check("check 빈 ids → 400", (st, jbody(b)["error"]), (400, "invalid_payload"))
        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["nope"]})
        check("check 모르는 id → 400", (st, jbody(b)["error"]), (400, "invalid_payload"))
        st, _, b = http(s.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med", "ibuprofen", "alcohol", "warfarin", "iron", "calcium", "omega3", "vitamin_d", "zinc", "magnesium", "aspirin", "grapefruit"]})
        check("check 13개 → 400", (st, jbody(b)["error"]), (400, "invalid_payload"))
        st, _, b = http(s.base, "/api/check", "POST", {"foo": 1})
        check("check ids 없음 → 400", (st, jbody(b)["error"]), (400, "invalid_payload"))
        st, _, b = http(s.base, "/api/check", "POST", raw=b"{not json")
        check("check invalid json → 400", (st, jbody(b)["error"]), (400, "invalid_json"))
        st, _, b = http(s.base, "/api/check")
        check("check GET → 405", (st, jbody(b)["error"]), (405, "method_not_allowed"))

        st, _, b = http(s.base, "/api/stats")
        j = jbody(b)
        check("stats today 3", j["stats"]["today"]["checks"], 3)
        check("stats total 3", j["stats"]["total"]["checks"], 3)

        print("== dur_lookup timeout 캐시 (직접) ==")
        con = ls.connect(s.db)
        try:
            now = ls.now_ms()
            r = ls.dur_lookup("타임아웃", "mock", "test-key", con, now)
            check("dur timeout status", r["status"], "timeout")
            check("dur timeout cached false", r["cached"], False)
            r2 = ls.dur_lookup("타임아웃", "mock", "test-key", con, now + 1000)
            check("dur timeout 2nd cached", r2["cached"], True)
            exp = con.execute("SELECT (julianday(expires_at) - julianday(fetched_at)) * 24 * 60 AS minutes FROM api_cache WHERE cache_key = 'dur:타임아웃'").fetchone()["minutes"]
            check("timeout 캐시 5분", round(exp), 5)
        finally:
            con.close()

        print("== 정적 파일 ==")
        st, h, b = http(s.base, "/")
        check("홈 200", st, 200)
        check_true("홈 타이틀", "내 약·영양제 병용금기 체크기" in b.decode("utf-8"))
        st, _, b = http(s.base, "/en/")
        check("EN 200", st, 200)
        check_true("EN 홈 Focus 아님", "Med &amp; Supplement Interaction Checker" in b.decode("utf-8"))
        st, _, b = http(s.base, "/privacy")
        check("privacy 200", st, 200)
        st, _, b = http(s.base, "/en/privacy")
        check("en privacy 200", st, 200)
        st, _, b = http(s.base, "/robots.txt")
        check("robots 200", st, 200)
        check_true("robots sitemap", "Sitemap: https://pill.1yeol.com/sitemap.xml" in b.decode())
        st, _, b = http(s.base, "/sitemap.xml")
        check("sitemap 4 URL", len(re.findall(r"<loc>", b.decode())), 4)
        st, _, b = http(s.base, "/ads.txt")
        check("ads.txt", b.decode().strip(), "google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0")
        st, _, b = http(s.base, "/og-image.png")
        check("og-image PNG", (st, b[:8]), (200, b"\x89PNG\r\n\x1a\n"))
        for path in ("/app.js", "/core.js", "/data.js", "/style.css", "/en/index.html"):
            st, _, _ = http(s.base, path)
            check(f"static {path}", st, 200)
        st, _, b = http(s.base, "/no-such-page")
        check("없는 경로 404", st, 404)
        st, _, _ = http(s.base, "/../data/meds.json")
        check("traversal 차단", st, 404)
        st, _, b = http(s.base, "/api/unknown")
        check("api unknown → 404", (st, jbody(b)["error"]), (404, "not_found"))

        print("== reset_baseline ==")
        counts = ls.reset_baseline(s.db)
        check("reset 기준 상태", counts, {"pill_checks": 0, "rate_events": 0, "api_cache": 0})
        st, _, b = http(s.base, "/api/stats")
        check("reset 후 stats 0", jbody(b)["stats"]["total"]["checks"], 0)
    finally:
        s.close()

    print("== /api off 모드 ==")
    off = Server("off", "")
    try:
        st, _, b = http(off.base, "/api/config")
        j = jbody(b)
        check("off apiConfigured false", j["apiConfigured"], False)
        st, _, b = http(off.base, "/api/search?q=" + urllib.parse.quote("타이레놀"))
        j = jbody(b)
        check("off search live disabled", j["live"]["status"], "disabled")
        check("off search embedded still", j["embedded"][0]["id"], "tylenol")
        st, _, b = http(off.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"]})
        j = jbody(b)
        check("off check verdict contra", j["result"]["overall"], "contra")
        check("off check dur disabled", j["dur"]["status"], "disabled")
        check("off check cached false", j["cached"], False)
        st, _, b = http(off.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"]})
        j = jbody(b)
        check("off check 2nd cached true", j["cached"], True)
        check("off check 2nd dur cached true", j["dur"]["cached"], True)
        check("off health apiConfigured false", jbody(http(off.base, "/api/health")[2])["apiConfigured"], False)
    finally:
        off.close()

    print("== rate limit (IP 해시당 10분 60회) ==")
    rl = Server("mock", "test-key")
    try:
        hdr = {"CF-Connecting-IP": "203.0.113.10"}
        ok_count = 0
        for i in range(60):
            st, _, _ = http(rl.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"]}, headers=hdr)
            if st == 200:
                ok_count += 1
        check("60회 모두 200", ok_count, 60)
        st, _, b = http(rl.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"]}, headers=hdr)
        check("61회째 429", (st, jbody(b)["error"]), (429, "rate_limited"))
        st, _, b = http(rl.base, "/api/search?q=tylenol", headers=hdr)
        check("다른 엔드포인트도 429", (st, jbody(b)["error"]), (429, "rate_limited"))
        st, _, b = http(rl.base, "/api/check", "POST", {"ids": ["tylenol", "cold_med"]}, headers={"CF-Connecting-IP": "203.0.113.11"})
        check("다른 IP는 200", st, 200)
        keys = rl.sql("SELECT client_key, COUNT(*) AS n FROM rate_events GROUP BY client_key")
        check("rate_events 해시 16자", all(len(k["client_key"]) == 16 for k in keys), True)
        check_true("IP 원문 저장 안 함", all("203.0.113" not in k["client_key"] for k in keys))
    finally:
        rl.close()

    print("== 동시성 (8개 동시 check) ==")
    cs = Server("mock", "test-key")
    try:
        combos = [["tylenol", "cold_med"], ["tylenol", "alcohol"], ["warfarin", "vitamin_k"], ["iron", "calcium"],
                  ["vitamin_d", "calcium"], ["aspirin", "omega3"], ["atorvastatin", "grapefruit"], ["probiotics", "amoxicillin"]]
        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(lambda c: http(cs.base, "/api/check", "POST", {"ids": c})[0], combos))
        check("동시 8개 모두 200", results, [200] * 8)
        check("pill_checks 8행", cs.sql("SELECT COUNT(*) AS n FROM pill_checks")[0]["n"], 8)
    finally:
        cs.close()

    print(f"\n{'=' * 50}\ntest_api: {passes} PASS / {len(fails)} FAIL")
    if fails:
        print("FAILED:", fails[:20])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
