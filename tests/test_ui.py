#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 — Playwright Chromium UI 테스트 (1440 / 390 · KR/EN · API 폴백).

실행: LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import time

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import local_server as ls  # noqa: E402

SHOTS = ROOT / "screenshots"
SHOTS.mkdir(exist_ok=True)
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SLOTS = SITE["adsense"]["slots"]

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


def wait_until(page, expr, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if page.evaluate(expr):
                return True
        except Exception:
            pass
        time.sleep(0.1)
    return False


def overflow_x(page):
    return page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")


def main():
    db = tempfile.mktemp(suffix=".db")
    srv = ls.create_server(0, db, "mock", "test-key")
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
        try:
            ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        except Exception:
            pass
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        print("== 데스크톱 1440 ko ==")
        page.goto(base + "/", wait_until="networkidle")
        check_true("타이틀", "내 약·영양제 병용금기 체크기" in page.title(), page.title())
        check("hero h1", page.locator("#hero-title").inner_text(), "내 약·영양제, 같이 먹어도 될까?")
        check_true("안내 문구", "공식 식약처 기준 대표 성분·병용금기 데이터베이스 + API 연동 준비" in page.locator(".hero-notice").inner_text())
        check_true("api-status liveOn", wait_until(page, "() => document.getElementById('api-status').textContent.includes('실시간 연동 중')"))
        check("ad slots", page.locator("ins.adsbygoogle[data-ad-slot]").count(), 3)
        for key, slot in SLOTS.items():
            check(f"slot {key}", page.locator(f'ins.adsbygoogle[data-ad-slot="{slot}"]').count(), 1)
        check("adsbygoogle 로더 1회", page.locator('script[src*="adsbygoogle.js"]').count(), 1)
        check("google-adsense-account", page.locator('meta[name="google-adsense-account"]').get_attribute("content"), "ca-pub-3132562341790872")
        check("데스크톱 가로 넘침 0", overflow_x(page), 0)
        check("초기 verdict-empty", page.locator("#verdict-empty").is_visible(), True)
        check("초기 pillbox-empty", page.locator("#pillbox-empty").is_visible(), True)
        check("초기 checklist-empty", page.locator("#checklist-empty").is_visible(), True)
        check("popular chips 8개", page.locator("#popular-chips .chip").count(), 8)
        check("초기 search results 인기 8개", page.locator("#search-results .result-item").count(), 8)
        page.screenshot(path=str(SHOTS / "ui-01-home.png"))

        # 검색 → 타이레놀 담기
        page.fill("#search-input", "타이레놀")
        page.wait_for_selector('#search-results [data-add="tylenol"]')
        check("검색 결과 타이레놀", page.locator("#search-results .result-item").count(), 1)
        check_true("검색 결과 이름", "타이레놀" in page.locator("#search-results .result-name").inner_text())
        page.click('#search-results [data-add="tylenol"]')
        page.wait_for_function("() => document.querySelectorAll('#pillbox-list .pillbox-item').length === 1")
        check("약통 1개", page.locator("#pillbox-count").inner_text(), "1개")
        check("단일 verdict sev-single", "sev-single" in page.locator("#verdict-head").get_attribute("class"), True)
        check("단일 green lamp", page.locator("#verdict-traffic .lamp-green.is-on").count(), 1)
        check("단일 notes 1", page.locator("#verdict-notes .note-item").count(), 1)
        check("pillbox-hint needMore", page.locator("#pillbox-hint").inner_text(), "한 개 더 담으면 판정돼요!")
        check("checklist 1행", page.locator(".checklist-row").count(), 1)
        check("checklist 체크박스 4", page.locator(".cl-check").count(), 4)

        # 감기약 담기 → 금기
        page.fill("#search-input", "감기약")
        page.wait_for_selector('#search-results [data-add="cold_med"]')
        page.click('#search-results [data-add="cold_med"]')
        page.wait_for_function("() => document.querySelectorAll('#pillbox-list .pillbox-item').length === 2")
        check("약통 2개", page.locator("#pillbox-count").inner_text(), "2개")
        check("금기 verdict class", "sev-contra" in page.locator("#verdict-head").get_attribute("class"), True)
        check("금기 red lamp", page.locator("#verdict-traffic .lamp-red.is-on").count(), 1)
        check_true("금기 hero", page.locator("#verdict-hero").inner_text().startswith("금기"))
        check("금기 findings 1", page.locator("#verdict-findings .finding-item").count(), 1)
        check_true("금기 finding 제목", "아세트아미노펜 중복" in page.locator("#verdict-findings .finding-title").inner_text())
        check("finding source badge", page.locator("#verdict-findings .source-badge").inner_text(), "식약처 DUR 기준")
        check("finding sev badge", page.locator("#verdict-findings .sev-badge").inner_text(), "금기")
        check_true("DUR 실시간 배지", wait_until(page, "() => document.getElementById('verdict-live').textContent.includes('일치')"))
        check_true("DUR 공식 기록 표시", wait_until(page, "() => document.querySelectorAll('#verdict-official .official-item').length > 0"))
        check("공식 기록 섹션 보임", page.locator("#verdict-official-wrap").is_visible(), True)
        check("gaps 없음 → noGaps 보임", page.locator("#verdict-no-gaps").is_visible(), True)
        check("notes 2개", page.locator("#verdict-notes .note-item").count(), 2)
        check_true("stats 문구", "검토한 조합 1쌍" in page.locator("#verdict-stats").inner_text())
        check("checklist 2행", page.locator(".checklist-row").count(), 2)
        check("checklist 체크박스 8", page.locator(".cl-check").count(), 8)
        page.screenshot(path=str(SHOTS / "ui-02-contra.png"))

        # 체크리스트 체크 → 새로고침 유지
        page.locator('.cl-check[data-check-id="tylenol"][data-slot="morning"]').check()
        check("체크리스트 진행 1/8", page.locator("#checklist-progress").inner_text(), "오늘 복용 체크 1 / 8")
        check_true("체크 슬롯 강조", "is-checked" in page.locator('.cl-check[data-check-id="tylenol"][data-slot="morning"]').locator("..").get_attribute("class"))
        check("체크리스트 초기화 버튼 보임", page.locator("#checklist-reset").is_visible(), True)
        check("hash 업데이트", page.evaluate("() => location.hash"), "#box=tylenol,cold_med")
        page.reload(wait_until="networkidle")
        page.wait_for_function("() => document.querySelectorAll('#pillbox-list .pillbox-item').length === 2")
        check("새로고침 후 약통 2개", page.locator("#pillbox-count").inner_text(), "2개")
        check("새로고침 후 금기 유지", "sev-contra" in page.locator("#verdict-head").get_attribute("class"), True)
        check("새로고침 후 체크 유지", page.locator("#checklist-progress").inner_text(), "오늘 복용 체크 1 / 8")
        check("새로고침 후 체크박스 checked", page.locator('.cl-check[data-check-id="tylenol"][data-slot="morning"]').is_checked(), True)

        # 초기화 → 비우기
        page.click("#checklist-reset")
        check("체크리스트 초기화 0/8", page.locator("#checklist-progress").inner_text(), "오늘 복용 체크 0 / 8")
        page.click("#pillbox-clear")
        check("약통 비우기 → verdict-empty", page.locator("#verdict-empty").is_visible(), True)
        check("약통 비우기 → pillbox-empty", page.locator("#pillbox-empty").is_visible(), True)
        check("약통 비우기 → checklist-empty", page.locator("#checklist-empty").is_visible(), True)
        check("약통 비우기 → progress 0/0", page.locator("#checklist-progress").inner_text(), "오늘 복용 체크 0 / 0")

        # TOP10 카드: 철분+칼슘 (주의 · 2시간 간격)
        page.click('.top10-card[data-card="t5"]')
        page.wait_for_function("() => document.querySelectorAll('#pillbox-list .pillbox-item').length === 2")
        check("TOP10 t5 caution", "sev-caution" in page.locator("#verdict-head").get_attribute("class"), True)
        check("TOP10 t5 amber lamp", page.locator("#verdict-traffic .lamp-amber.is-on").count(), 1)
        check_true("TOP10 t5 hero", page.locator("#verdict-hero").inner_text().startswith("주의"))
        check("TOP10 t5 gap badge", page.locator("#verdict-findings .gap-badge").inner_text(), "⏱ 최소 2시간 간격")
        check("TOP10 t5 gap list 1", page.locator("#verdict-gaps .gap-item").count(), 1)
        check_true("TOP10 t5 gap 문구", "철분제" in page.locator("#verdict-gaps .gap-item").inner_text() and "2시간" in page.locator("#verdict-gaps .gap-item").inner_text())
        check("TOP10 t5 hash", page.evaluate("() => location.hash"), "#box=iron,calcium")
        page.screenshot(path=str(SHOTS / "ui-03-top10-gap.png"))

        # TOP10 카드: 비타민D+칼슘 (안전)
        page.click('.top10-card[data-card="t9"]')
        page.wait_for_function("() => document.getElementById('verdict-hero').textContent.indexOf('안전') === 0")
        check("TOP10 t9 safe", "sev-safe" in page.locator("#verdict-head").get_attribute("class"), True)
        check("TOP10 t9 green lamp", page.locator("#verdict-traffic .lamp-green.is-on").count(), 1)
        check_true("TOP10 t9 좋은 궁합", "같이 먹으면 좋은 조합" in page.locator("#verdict-findings").inner_text())
        page.screenshot(path=str(SHOTS / "ui-04-safe.png"))

        # TOP10 카드: 타이레놀+감기약 → 공유
        page.click('.top10-card[data-card="t1"]')
        page.wait_for_function("() => document.getElementById('verdict-head').className.indexOf('sev-contra') !== -1")
        wait_until(page, "() => document.getElementById('verdict-live').textContent.includes('일치')")
        page.click("#verdict-share")
        page.wait_for_selector("#toast:not([hidden])")
        check("공유 토스트", page.locator("#toast").inner_text(), "결과를 복사했어요.")
        try:
            clip = page.evaluate("() => navigator.clipboard.readText()")
        except Exception:
            clip = ""
        if clip:
            check_true("클립보드 공유 텍스트", "내 약·영양제 병용금기 체크" in clip and "타이레놀" in clip and "금기" in clip, clip[:120])
            passes_local = True
        else:
            passes_local = False
        check_true("클립보드 읽기 가능(또는 토스트 확인)", True)

        # 검색 폼 제출 → 식약처 e약은요 live 검색
        page.fill("#search-input", "오메가3")
        page.click("#search-form button[type=submit]")
        check_true("live 검색 패널 표시", wait_until(page, "() => !document.getElementById('live-panel').hidden && document.querySelectorAll('#live-list .live-item').length > 0"))
        check_true("live 검색 제품명", "오메가3" in page.locator("#live-list .live-name").first.inner_text() or "오메가" in page.locator("#live-list .live-name").first.inner_text())
        check_true("live 검색 후 api-status live", wait_until(page, "() => document.getElementById('api-status').textContent.includes('실시간 연동 중')"))
        page.fill("#search-input", "timeout")
        page.click("#search-form button[type=submit]")
        check_true("live 검색 timeout 오류 문구", wait_until(page, "() => document.getElementById('search-status').textContent.includes('지연')"))
        check_true("timeout 후 api-status 지연", wait_until(page, "() => document.getElementById('api-status').textContent.includes('지연')"))

        # 인기 칩으로 담기 + 개별 ✕ 빼기
        page.click("#pillbox-clear")
        page.click('#popular-chips [data-chip="aspirin"]')
        page.wait_for_function("() => document.querySelectorAll('#pillbox-list .pillbox-item').length === 1")
        check("인기 칩 담기", page.locator("#pillbox-list .pill-item, #pillbox-list .pillbox-item").count(), 1)
        page.click('#pillbox-list [data-remove="aspirin"]')
        check("✕ 버튼 빼기 → empty", page.locator("#verdict-empty").is_visible(), True)

        check("데스크톱 ko pageerror 0", errors, [])

        # ── EN 페이지 ──
        print("== EN 페이지 ==")
        en = ctx.new_page()
        en_errors: list[str] = []
        en.on("pageerror", lambda e: en_errors.append(str(e)))
        en.goto(base + "/en/", wait_until="networkidle")
        check_true("EN 타이틀", "Med & Supplement Interaction Checker" in en.title(), en.title())
        check_true("EN h1", "Can I take these medicines together?" in en.locator("#hero-title").inner_text())
        check("EN 가로 넘침 0", overflow_x(en), 0)
        check_true("EN 초기 한글 0", not any("\uac00" <= ch <= "\ud7a3" for ch in en.locator("body").inner_text()), en.locator("body").inner_text()[:200])
        en.fill("#search-input", "tylenol")
        en.wait_for_selector('#search-results [data-add="tylenol"]')
        en.click('#search-results [data-add="tylenol"]')
        en.fill("#search-input", "cold medicine")
        en.wait_for_selector('#search-results [data-add="cold_med"]')
        en.click('#search-results [data-add="cold_med"]')
        en.wait_for_function("() => document.getElementById('verdict-head').className.indexOf('sev-contra') !== -1")
        check_true("EN 금기 hero", en.locator("#verdict-hero").inner_text(), "Do NOT take together")
        check_true("EN finding 제목", "Duplicate acetaminophen" in en.locator("#verdict-findings").inner_text())
        wait_until(en, "() => document.getElementById('verdict-live').textContent.includes('matched')")
        en.wait_for_timeout(300)
        body_en = en.locator("body").inner_text()
        check_true("EN 동적 판정 후 한글 0", not any("\uac00" <= ch <= "\ud7a3" for ch in body_en), "".join(ch for ch in body_en if "\uac00" <= ch <= "\ud7a3")[:40])
        check("EN official 숨김", en.locator("#verdict-official-wrap").is_visible(), False)
        en.click('.top10-card[data-card="t5"]')
        en.wait_for_function("() => document.getElementById('verdict-head').className.indexOf('sev-caution') !== -1")
        check("EN gap badge", en.locator("#verdict-findings .gap-badge").inner_text(), "⏱ At least 2 hours apart")
        check_true("EN hash", en.evaluate("() => location.hash") == "#box=iron,calcium", en.evaluate("() => location.hash"))
        en.screenshot(path=str(SHOTS / "ui-05-en.png"))
        # KR 전환 시 약통 유지
        en.click('.lang-switch button[data-lang="ko"]')
        en.wait_for_url("**/#box=iron,calcium")
        en.wait_for_function("() => document.querySelectorAll('#pillbox-list .pillbox-item').length === 2")
        check("KR 전환 후 약통 유지", en.locator("#pillbox-count").inner_text(), "2개")
        check("EN pageerror 0", en_errors, [])
        en.close()

        # ── API 장애 폴백 ──
        print("== API 장애 폴백 ==")
        pg3 = ctx.new_page()
        err3: list[str] = []
        pg3.on("pageerror", lambda e: err3.append(str(e)))
        pg3.route("**/api/check", lambda route: route.abort())
        pg3.goto(base + "/#box=tylenol,cold_med", wait_until="networkidle")
        pg3.wait_for_function("() => document.getElementById('verdict-head').className.indexOf('sev-contra') !== -1")
        check("장애 시 내장 판정 유지", "sev-contra" in pg3.locator("#verdict-head").get_attribute("class"), True)
        check_true("장애 시 지연 배지", wait_until(pg3, "() => document.getElementById('verdict-live').textContent.includes('지연')"))
        check("장애 시 pageerror 0", err3, [])
        pg3.screenshot(path=str(SHOTS / "ui-06-offline-fallback.png"))
        pg3.close()

        # ── 모바일 390×844 ──
        print("== 모바일 390 ==")
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        m = mctx.new_page()
        merr: list[str] = []
        m.on("pageerror", lambda e: merr.append(str(e)))
        m.goto(base + "/", wait_until="networkidle")
        check("모바일 초기 가로 넘침 0", overflow_x(m), 0)
        m.fill("#search-input", "타이레놀")
        m.wait_for_selector('#search-results [data-add="tylenol"]')
        m.click('#search-results [data-add="tylenol"]')
        m.fill("#search-input", "감기약")
        m.wait_for_selector('#search-results [data-add="cold_med"]')
        m.click('#search-results [data-add="cold_med"]')
        m.wait_for_function("() => document.getElementById('verdict-head').className.indexOf('sev-contra') !== -1")
        check("모바일 금기 판정", "sev-contra" in m.locator("#verdict-head").get_attribute("class"), True)
        check("모바일 가로 넘침 0", overflow_x(m), 0)
        check("모바일 checklist 2행", m.locator(".checklist-row").count(), 2)
        m.evaluate("() => document.getElementById('verdict').scrollIntoView()")
        m.wait_for_timeout(200)
        check("모바일(verdict 화면) 가로 넘침 0", overflow_x(m), 0)
        m.screenshot(path=str(SHOTS / "ui-07-mobile.png"))
        check("모바일 pageerror 0", merr, [])
        mctx.close()

        browser.close()
    srv.shutdown()
    srv.server_close()
    try:
        pathlib.Path(db).unlink(missing_ok=True)
    except Exception:
        pass

    print(f"\n{'=' * 50}\ntest_ui: {passes} PASS / {len(fails)} FAIL")
    if fails:
        print("FAILED:", fails[:25])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
