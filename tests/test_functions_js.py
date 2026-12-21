#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 — 코어 JS(검색·판정·공유) · data.js 검사 (Node 없이 QuickJS).

실행: python3 tests/test_functions_js.py
"""
from __future__ import annotations

import json
import pathlib
import re

import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
MEDS = json.loads((ROOT / "data" / "meds.json").read_text(encoding="utf-8"))
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))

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


def main():
    ctx = quickjs.Context()
    ctx.eval("var window = globalThis;")
    ctx.eval((PUBLIC / "data.js").read_text(encoding="utf-8"))
    ctx.eval((PUBLIC / "core.js").read_text(encoding="utf-8"))

    def js(expr):
        return json.loads(ctx.eval(f"JSON.stringify({expr})"))

    DB = "window.PILL_DB"

    # ── data.js ──
    check("data.js PILL_DB items", js(f"{DB}.items.length"), 54)
    check("data.js interactions", js(f"{DB}.interactions.length"), 108)
    check("data.js PILL_CONFIG slots", js("Object.keys(window.PILL_CONFIG.adsense.slots).sort()"), ["bottom", "mid", "top"])
    check("data.js slots values", js("window.PILL_CONFIG.adsense.slots"), SITE["adsense"]["slots"])
    check("data.js i18n 접근", js("window.PILL_I18N.ko['hero.title']"), SITE["i18n"]["ko"]["hero.title"])
    check("data.js meta notice", js(f"{DB}.meta.noticeKo"), "공식 식약처 기준 대표 성분·병용금기 데이터베이스 + API 연동 준비")

    # ── searchItems ──
    ids = lambda q, lang="ko", limit=8: js(f"PillCore.searchItems({DB}, {json.dumps(q)}, {json.dumps(lang)}, {limit}).map(function(x){{return x.id;}})")
    check("search 타이레놀 first", ids("타이레놀")[0], "tylenol")
    check_true("search 아세트아미노펜에는 타이레놀·감기약", "tylenol" in ids("아세트아미노펜") and "cold_med" in ids("아세트아미노펜"), str(ids("아세트아미노펜")))
    check("search 오메가3 first", ids("오메가3")[0], "omega3")
    check("search 오메가 부분", ids("오메가")[0], "omega3")
    check("search 와파린 first", ids("와파린")[0], "warfarin")
    check("search 쿠마딘 alias", ids("쿠마딘")[0], "warfarin")
    check("search 철분 first", ids("철분")[0], "iron")
    check("search 감기약 first", ids("감기약")[0], "cold_med")
    check("search 자몽 first", ids("자몽")[0], "grapefruit")
    check("search en tylenol", ids("tylenol", "en")[0], "tylenol")
    check("search en TYLENOL 대소문자", ids("TYLENOL", "en")[0], "tylenol")
    check("search en vitamin d", ids("vitamin d", "en")[0], "vitamin_d")
    check("search en iron", ids("iron", "en")[0], "iron")
    check("search en warfarin", ids("warfarin", "en")[0], "warfarin")
    check_true("search 비타민 여러 개", len(ids("비타민")) >= 5, str(ids("비타민")))
    check("search 없음", ids("가나다라마바사"), [])
    check("search 빈 문자열 → 인기 8개", ids("", "ko", 8), MEDS["popular"][:8])
    check("search limit 3", len(ids("비타민", "ko", 3)), 3)
    check("search 공백만 → 인기", ids("   ", "ko", 4), MEDS["popular"][:4])
    check_true("search 중복 없음", len(ids("비타민")) == len(set(ids("비타민"))))
    check("search id 직접", ids("aspirin", "en")[0], "aspirin")
    check("getItem 있음", js(f"PillCore.getItem({DB}, 'tylenol').ko"), "타이레놀 (아세트아미노펜)")
    check("getItem 없음", js(f"PillCore.getItem({DB}, 'nope')"), None)
    check("itemName en", js(f"PillCore.itemName(PillCore.getItem({DB}, 'tylenol'), 'en')"), "Tylenol (Acetaminophen)")
    check("sanitizeIds", js(f"PillCore.sanitizeIds({DB}, ['tylenol','bogus','tylenol','aspirin'])" ), ["tylenol", "aspirin"])
    check("sanitizeIds 최대 12", len(js(f"PillCore.sanitizeIds({DB}, {json.dumps([it['id'] for it in MEDS['items']])})")), 12)
    check("sanitizeIds 빈 입력", js(f"PillCore.sanitizeIds({DB}, null)"), [])

    # ── evaluate ──
    ev = lambda arr: js(f"PillCore.evaluate({DB}, {json.dumps(arr)})")
    r = ev([])
    check("empty overall", r["overall"], "empty")
    check("empty findings", r["findings"], [])
    r = ev(["tylenol"])
    check("single overall", r["overall"], "single")
    check("single pairCount", r["pairCount"], 0)
    r = ev(["tylenol", "tylenol", "bogus"])
    check("중복·미존재 id 정리", r["ids"], ["tylenol"])
    check("중복만 있으면 single", r["overall"], "single")

    r = ev(["tylenol", "cold_med"])
    check("타이레놀+감기약 overall", r["overall"], "contra")
    check("타이레놀+감기약 finding type", r["findings"][0]["type"], "rule")
    check("타이레놀+감기약 sev", r["findings"][0]["sev"], "contra")
    check_true("타이레놀+감기약 제목", "아세트아미노펜 중복" in r["findings"][0]["ko"]["title"])
    check_true("타이레놀+감기약 en 제목", "acetaminophen" in r["findings"][0]["en"]["title"].lower())
    check("타이레놀+감기약 counts", r["counts"], {"contra": 1, "caution": 0, "safe": 0})
    check("타이레놀+감기약 reviewedPairs", r["reviewedPairs"], 0)
    check("타이레놀+감기약 gaps", r["gaps"], [])

    check("타이레놀+술 contra", ev(["tylenol", "alcohol"])["overall"], "contra")
    check("이부프로펜+나프록센 contra", ev(["ibuprofen", "naproxen"])["overall"], "contra")
    check("이부프로펜+디클로페낙 contra", ev(["ibuprofen", "diclofenac"])["overall"], "contra")
    check("아스피린+와파린 contra", ev(["warfarin", "aspirin"])["overall"], "contra")
    check("와파린+비타민K contra", ev(["warfarin", "vitamin_k"])["overall"], "contra")
    check("와파린+비타민K src", ev(["warfarin", "vitamin_k"])["findings"][0]["src"], "dur")
    check("세인트존스워트+세르트랄린 contra", ev(["st_johns_wort", "sertraline"])["overall"], "contra")
    check("세인트존스워트+피임약 contra", ev(["st_johns_wort", "oral_contraceptive"])["overall"], "contra")
    check("디아제팜+졸피뎀 contra", ev(["diazepam", "zolpidem"])["overall"], "contra")
    check("디아제팜+술 contra", ev(["diazepam", "alcohol"])["overall"], "contra")
    check("졸피뎀+술 contra", ev(["zolpidem", "alcohol"])["overall"], "contra")
    check("이소트레티노인+비타민A contra", ev(["isotretinoin", "vitamin_a"])["overall"], "contra")
    check("이소트레티노인+독시사이클린 contra", ev(["isotretinoin", "doxycycline"])["overall"], "contra")
    check("메토트렉세이트+술 contra", ev(["methotrexate", "alcohol"])["overall"], "contra")

    r = ev(["tylenol", "ibuprofen"])
    check("타이레놀+이부프로펜 safe", r["overall"], "safe")
    check("타이레놀+이부프로펜 safe finding", r["findings"][0]["sev"], "safe")
    r = ev(["vitamin_d", "calcium"])
    check("비타민D+칼슘 safe", r["overall"], "safe")
    check("비타민D+칼슘 finding", r["findings"][0]["sev"], "safe")
    r = ev(["iron", "vitamin_c"])
    check("철분+비타민C safe", r["overall"], "safe")
    r = ev(["lutein", "creatine"])
    check("규칙 없는 조합 safe", r["overall"], "safe")
    check("규칙 없는 조합 findings 0", r["findings"], [])
    check("규칙 없는 조합 reviewedPairs", r["reviewedPairs"], 1)

    r = ev(["iron", "calcium"])
    check("철분+칼슘 caution", r["overall"], "caution")
    check("철분+칼슘 gap", r["findings"][0]["gap"], 2)
    check("철분+칼슘 gaps", r["gaps"], [{"a": "iron", "b": "calcium", "gap": 2}])
    check("레보티록신+칼슘 gap 4", ev(["levothyroxine", "calcium"])["findings"][0]["gap"], 4)
    check("레보티록신+철분 gap 4", ev(["levothyroxine", "iron"])["findings"][0]["gap"], 4)
    check("레보티록신+제산제 gap 4", ev(["levothyroxine", "antacid"])["findings"][0]["gap"], 4)
    check("시프로플록사신+칼슘 gap 2", ev(["ciprofloxacin", "calcium"])["findings"][0]["gap"], 2)
    check("시프로플록사신+제산제 gap 2", ev(["ciprofloxacin", "antacid"])["findings"][0]["gap"], 2)
    check("유산균+아목시실린 gap 2", ev(["probiotics", "amoxicillin"])["findings"][0]["gap"], 2)
    check("유산균+아목시실린 caution", ev(["probiotics", "amoxicillin"])["overall"], "caution")
    check("아스피린+오메가3 caution", ev(["aspirin", "omega3"])["overall"], "caution")
    check("아토르바스타틴+자몽 caution", ev(["atorvastatin", "grapefruit"])["overall"], "caution")
    check("암로디핀+자몽 caution", ev(["amlodipine", "grapefruit"])["overall"], "caution")
    check("칼륨+리시노프릴 caution", ev(["potassium_supp", "lisinopril"])["overall"], "caution")
    check("메트포르민+술 caution", ev(["metformin", "alcohol"])["overall"], "caution")

    # dup fallback (명시 규칙이 없는 같은 플래그 조합)
    r = ev(["cetirizine", "cold_med"])
    check("지르텍+감기약 dup caution", r["overall"], "caution")
    check("지르텍+감기약 dup flag", r["findings"][0]["flag"], "antihistamine")
    check("지르텍+감기약 dup type", r["findings"][0]["type"], "dup")
    check_true("지르텍+감기약 dup 제목", "항히스타민제" in r["findings"][0]["ko"]["title"])
    r = ev(["cold_med", "caffeine"])
    check("감기약+카페인 dup", r["findings"][0]["flag"], "caffeine")
    check("감기약+카페인 caution", r["overall"], "caution")
    r = ev(["aspirin", "clopidogrel"])
    check("아스피린+클로피도그렐 dup", r["findings"][0]["flag"], "antiplatelet")
    r = ev(["magnesium", "antacid"])
    check("마그네슘+제산제 dup", r["findings"][0]["flag"], "magnesium")
    r = ev(["omega3", "vitamin_e"])
    check("오메가3+비타민E dup", r["findings"][0]["flag"], "bleeding_supp")
    check("오메가3+은행잎 dup", ev(["omega3", "ginkgo"])["findings"][0]["flag"], "bleeding_supp")
    check("비타민E+은행잎 dup", ev(["vitamin_e", "ginkgo"])["findings"][0]["flag"], "bleeding_supp")

    # 3개 이상 · 정렬 · 카운트
    r = ev(["tylenol", "cold_med", "ibuprofen"])
    check("3개 overall contra", r["overall"], "contra")
    check("3개 pairCount", r["pairCount"], 3)
    sevs = [f["sev"] for f in r["findings"]]
    check_true("정렬 contra→caution→safe", sevs == sorted(sevs, key=lambda s: {"contra": 0, "caution": 1, "safe": 2}[s]))
    check("3개 counts", r["counts"], {"contra": 1, "caution": 0, "safe": 1})
    check("3개 reviewedPairs", r["reviewedPairs"], 2)
    r = ev(["tylenol", "cold_med", "alcohol"])
    check("3개 contra 우선", r["overall"], "contra")
    check_true("3개 findings 2개 이상", len(r["findings"]) >= 2)
    r = ev(["tylenol", "cold_med", "ibuprofen", "alcohol", "warfarin"])
    check("5개 overall contra", r["overall"], "contra")
    check("5개 pairCount 10", r["pairCount"], 10)
    r = ev(["vitamin_d", "calcium", "omega3"])
    check("safe 3개 overall", r["overall"], "safe")
    check_true("safe findings 2개(VD+Ca, omega3+VD)", len(r["findings"]) == 3 or len(r["findings"]) >= 2, str(len(r["findings"])))
    # EN 텍스트 존재
    f0 = ev(["warfarin", "vitamin_k"])["findings"][0]
    check_true("rule en title/desc/tip", all(bool(f0["en"][k]) for k in ("title", "desc", "tip")))
    f1 = ev(["cetirizine", "cold_med"])["findings"][0]
    check_true("dup en title/desc/tip", all(bool(f1["en"][k]) for k in ("title", "desc", "tip")))

    # ── buildShareText · box ──
    res = js(f"PillCore.evaluate({DB}, ['tylenol','cold_med'])")
    txt = json.loads(ctx.eval(f"JSON.stringify(PillCore.buildShareText({DB}, {json.dumps(res)}, 'ko'))"))
    check_true("share ko 헤더", "내 약·영양제 병용금기 체크" in txt)
    check_true("share ko 약 이름", "타이레놀" in txt and "종합감기약" in txt)
    check_true("share ko 금기", "금기" in txt and "아세트아미노펜 중복" in txt)
    check_true("share ko 면책", "의사·약사" in txt)
    txt_en = json.loads(ctx.eval(f"JSON.stringify(PillCore.buildShareText({DB}, {json.dumps(res)}, 'en'))"))
    check_true("share en 영어", "Med & Supplement Interaction Check" in txt_en and "Tylenol" in txt_en and "Acetaminophen" in txt_en)
    check_true("share en 한글 0", not re.search(r"[가-힣]", txt_en), txt_en[:120])
    check("share 빈 결과", json.loads(ctx.eval(f"JSON.stringify(PillCore.buildShareText({DB}, PillCore.evaluate({DB}, ['tylenol']), 'ko'))")), "")
    check("encodeBox", js("PillCore.encodeBox(['tylenol','cold_med','tylenol','bad id'])"), "tylenol,cold_med")
    check("decodeBox", js(f"PillCore.decodeBox('tylenol,aspirin,unknown', {DB})"), ["tylenol", "aspirin"])
    check("decodeBox 빈", js(f"PillCore.decodeBox('', {DB})"), [])
    for ms, want in [(Date := 1798761600000, "2026-12-21")]:
        pass

    print(f"\n{'=' * 50}\ntest_functions_js: {passes} PASS / {len(fails)} FAIL")
    if fails:
        print("FAILED:", fails[:20])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
