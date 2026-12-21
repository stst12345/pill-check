#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 — 데이터 무결성 · JS↔Python 패리티 · 정적 산출물 검사."""
from __future__ import annotations

import json
import pathlib
import re
import sys

import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import local_server as ls  # noqa: E402

SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
MEDS = json.loads((ROOT / "data" / "meds.json").read_text(encoding="utf-8"))
ITEMS = MEDS["items"]
RULES = MEDS["interactions"]
BY_ID = {it["id"]: it for it in ITEMS}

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
    print("== 데이터 무결성 ==")
    check("itemCount", MEDS["meta"]["itemCount"], len(ITEMS))
    check("interactionCount", MEDS["meta"]["interactionCount"], len(RULES))
    check_true("약·영양제 50종 이상", len(ITEMS) >= 50, str(len(ITEMS)))
    check_true("상호작용 규칙 30종 이상", len(RULES) >= 30, str(len(RULES)))
    check("id 유일", len(BY_ID), len(ITEMS))
    sev_count = {"contra": 0, "caution": 0, "safe": 0}
    pairs = set()
    covered = set()
    for r in RULES:
        sev_count[r["sev"]] = sev_count.get(r["sev"], 0) + 1
        a, b = r["a"], r["b"]
        check_true(f"rule pair exists {a}-{b}", a in BY_ID and b in BY_ID)
        check_true(f"rule a!=b {a}-{b}", a != b)
        k = tuple(sorted((a, b)))
        check_true(f"rule pair unique {k}", k not in pairs)
        pairs.add(k)
        covered.update([a, b])
        check_true(f"rule sev {k}", r["sev"] in ("contra", "caution", "safe"))
        check_true(f"rule gap int {k}", isinstance(r["gap"], int) and 0 <= r["gap"] <= 12)
        check_true(f"rule src {k}", r["src"] in ("dur", "general"))
        for lang in ("ko", "en"):
            for field in ("title", "desc", "tip"):
                check_true(f"rule {lang}.{field} {k}", bool(str(r[lang].get(field, "")).strip()))
    check_true("금기 규칙 10종 이상", sev_count["contra"] >= 10, str(sev_count))
    check_true("주의 규칙 30종 이상", sev_count["caution"] >= 30, str(sev_count))
    check_true("좋은 궁합 5종 이상", sev_count["safe"] >= 5, str(sev_count))
    check_true("규칙에 등장하는 약 45종 이상", len(covered) >= 45, str(len(covered)))

    cats = set(MEDS["categories"])
    flags = MEDS["flags"]
    for it in ITEMS:
        iid = it["id"]
        check_true(f"item ko/en {iid}", bool(it["ko"].strip()) and bool(it["en"].strip()))
        check_true(f"item category {iid}", it["category"] in cats)
        check_true(f"item flags valid {iid}", all(f in flags for f in it["flags"]))
        check_true(f"item aliases {iid}", len(it["aliasesKo"]) >= 1 and len(it["aliasesEn"]) >= 1)
        check_true(f"item ingredients {iid}", len(it["ingredientsKo"]) >= 1 and len(it["ingredientsEn"]) >= 1)
        check_true(f"item cautions {iid}", len(it["cautionsKo"]) >= 1 and len(it["cautionsEn"]) >= 1)
        check_true(f"item tips {iid}", len(it["tipsKo"]) >= 1 and len(it["tipsEn"]) >= 1)
        check_true(f"item summary {iid}", bool(it["summaryKo"].strip()) and bool(it["summaryEn"].strip()))
        check_true(f"item durQuery {iid}", bool(str(MEDS["durQueries"].get(iid, "")).strip()))
        check_true(f"item slot {iid}", it["slot"] in ("morning", "lunch", "evening", "bedtime", "any"))
    check_true("인기 목록 valid", all(p in BY_ID for p in MEDS["popular"]) and len(MEDS["popular"]) >= 8)

    print("== i18n · 템플릿 ==")
    ko, en = SITE["i18n"]["ko"], SITE["i18n"]["en"]
    check("i18n ko/en 키 동일", set(ko), set(en))
    check_true("i18n 빈 값 없음", all(str(v).strip() for v in list(ko.values()) + list(en.values())))
    check_true("EN i18n 한글 0", not any(re.search(r"[가-힣]", v) for v in en.values()))
    tpl = (ROOT / "tools" / "index.template.html").read_text(encoding="utf-8")
    ptpl = (ROOT / "tools" / "privacy.template.html").read_text(encoding="utf-8")
    phs = set(re.findall(r"\[\[([A-Za-z0-9_.]+)\]\]", tpl))
    pphs = set(re.findall(r"\[\[([A-Za-z0-9_.]+)\]\]", ptpl))
    build_keys = {"ad.top", "ad.mid", "ad.bottom", "homeHref", "isEn", "isKo", "styleHref", "privacyHref", "canonical"}
    for p in phs | pphs:
        if p in build_keys:
            continue
        check_true(f"placeholder exists {p}", p in ko and p in en)
    check_true("index 템플릿 광고 슬롯 3개", all(f"[[ad.{k}]]" in tpl for k in ("top", "mid", "bottom")))
    check_true("index 템플릿 adsbygoogle 로더 1회", tpl.count("adsbygoogle.js?client=") == 1)
    check_true("index 템플릿 in-article", 'data-ad-layout="in-article"' in tpl and 'data-ad-format="fluid"' in tpl)
    check_true("index 템플릿 multiplex", 'data-ad-format="autorelaxed"' in tpl)
    check_true("privacy 템플릿 링크", "privacyHref" in tpl and "/privacy" in (ROOT / "tools" / "build_static.py").read_text(encoding="utf-8"))

    print("== TOP10 · 애드센스 ==")
    top10 = SITE["top10"]
    check("TOP10 10개", len(top10), 10)
    expect_sev = {"t1": "contra", "t2": "contra", "t3": "contra", "t4": "caution", "t5": "caution",
                  "t6": "caution", "t7": "caution", "t8": "caution", "t9": "safe", "t10": "safe"}
    for card in top10:
        check_true(f"top10 items {card['id']}", len(card["items"]) == 2 and all(i in BY_ID for i in card["items"]))
        check_true(f"top10 text {card['id']}", bool(card["ko"]["title"]) and bool(card["en"]["title"]) and bool(card["ko"]["sub"]) and bool(card["en"]["sub"]))
        res = ls.evaluate(card["items"])
        check(f"top10 sev {card['id']}", res["overall"], expect_sev[card["id"]])
    slots = SITE["adsense"]["slots"]
    check_true("애드센스 슬롯 3개 숫자 10자리", all(re.fullmatch(r"\d{10}", slots[k]) for k in ("top", "mid", "bottom")))
    check("애드센스 슬롯 서로 다름", len(set(slots.values())), 3)
    check("애드센스 client", SITE["adsense"]["client"], "ca-pub-3132562341790872")
    check("애드센스 enabled", SITE["adsense"]["enabled"], True)

    print("== 정적 산출물 ==")
    html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    en_html = (ROOT / "public" / "en" / "index.html").read_text(encoding="utf-8")
    check_true("KR 홈 placeholder 없음", not re.search(r"\[\[[^\]]+\]\]", html))
    check_true("EN 홈 placeholder 없음", not re.search(r"\[\[[^\]]+\]\]", en_html))
    check_true("KR 슬롯 3개", all(f'data-ad-slot="{v}"' in html for v in slots.values()))
    check_true("EN 슬롯 3개", all(f'data-ad-slot="{v}"' in en_html for v in slots.values()))
    check_true("KR adsbygoogle 로더 1회", html.count("adsbygoogle.js?client=ca-pub-3132562341790872") == 1)
    check_true("KR google-adsense-account", 'name="google-adsense-account" content="ca-pub-3132562341790872"' in html)
    check_true("KR JSON-LD 1개 + FAQPage + WebApplication", html.count("application/ld+json") == 1 and '"FAQPage"' in html and '"WebApplication"' in html)
    check_true("KR hreflang ko/en/x-default", all(x in html for x in ('hreflang="ko"', 'hreflang="en"', 'hreflang="x-default"')))
    check_true("KR canonical", 'href="https://pill.1yeol.com/"' in html)
    check_true("EN canonical", 'href="https://pill.1yeol.com/en/"' in en_html)
    check_true("EN 한글 0", not re.search(r"[가-힣]", en_html))
    check_true("KR TOP10 카드 10개", html.count("top10-card") == 10)
    check_true("KR 관련 도구 카드 3개", html.count("related-card") == 3)
    check_true("KR FAQ 6문항", all(f"[[faq.q{i}]]" not in html and f"<summary>" in html for i in range(1, 7)))
    check_true("KR 안내 문구", "공식 식약처 기준 대표 성분·병용금기 데이터베이스 + API 연동 준비" in html)
    check_true("EN 안내 문구", "Official MFDS-based representative ingredient &amp; interaction database + API integration" in en_html)
    check_true("KR 404/privacy 파일", (ROOT / "public" / "privacy.html").exists() and (ROOT / "public" / "en" / "privacy.html").exists() and (ROOT / "public" / "404.html").exists())
    sitemap = (ROOT / "public" / "sitemap.xml").read_text(encoding="utf-8")
    locs = re.findall(r"<loc>([^<]+)</loc>", sitemap)
    check("sitemap 4 URL", locs, ["https://pill.1yeol.com/", "https://pill.1yeol.com/en/", "https://pill.1yeol.com/privacy", "https://pill.1yeol.com/en/privacy"])
    check("robots.txt", (ROOT / "public" / "robots.txt").read_text(encoding="utf-8").strip(), "User-agent: *\nAllow: /\n\nSitemap: https://pill.1yeol.com/sitemap.xml")
    check("ads.txt", (ROOT / "public" / "ads.txt").read_text(encoding="utf-8").strip(), "google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0")
    data_js = (ROOT / "public" / "data.js").read_text(encoding="utf-8")
    check_true("data.js PILL_DB/I18N/CONFIG", "window.PILL_DB =" in data_js and "window.PILL_I18N =" in data_js and "window.PILL_CONFIG =" in data_js and "window.PILL_DB = " + json.dumps(MEDS, ensure_ascii=False) in data_js)
    check("public/core.js == src/core.js", (ROOT / "public" / "core.js").read_text(encoding="utf-8"), (ROOT / "src" / "core.js").read_text(encoding="utf-8"))
    check_true("functions/_lib/core.js export", (ROOT / "functions" / "_lib" / "core.js").read_text(encoding="utf-8").rstrip().endswith("export const PillCore = globalThis.PillCore;"))
    check_true("functions/_lib/db-data.js export", (ROOT / "functions" / "_lib" / "db-data.js").read_text(encoding="utf-8").startswith("// data/meds.json") and "export const PILL_DB = " in (ROOT / "functions" / "_lib" / "db-data.js").read_text(encoding="utf-8"))
    from PIL import Image
    check("og-image 1200×630", Image.open(ROOT / "public" / "og-image.png").size, (1200, 630))

    print("== JS ↔ Python 패리티 ==")
    ctx = quickjs.Context()
    ctx.eval("var window = globalThis;")
    ctx.eval((ROOT / "src" / "core.js").read_text(encoding="utf-8"))

    def js_eval(ids):
        return json.loads(ctx.eval(f"JSON.stringify(PillCore.evaluate({json.dumps(MEDS, ensure_ascii=False)}, {json.dumps(ids)}))"))

    def js_search(q, lang, limit):
        out = json.loads(ctx.eval(
            f"JSON.stringify(PillCore.searchItems({json.dumps(MEDS, ensure_ascii=False)}, {json.dumps(q)}, {json.dumps(lang)}, {limit}).map(function(x){{return x.id;}}))"))
        return out

    combos = [
        [], ["tylenol"], ["tylenol", "cold_med"], ["tylenol", "ibuprofen"], ["tylenol", "alcohol"],
        ["ibuprofen", "naproxen"], ["aspirin", "omega3"], ["warfarin", "vitamin_k"], ["warfarin", "aspirin"],
        ["st_johns_wort", "sertraline"], ["diazepam", "zolpidem"], ["diazepam", "alcohol"],
        ["iron", "calcium"], ["levothyroxine", "calcium"], ["ciprofloxacin", "antacid"], ["vitamin_d", "calcium"],
        ["iron", "vitamin_c"], ["atorvastatin", "grapefruit"], ["probiotics", "amoxicillin"], ["metformin", "alcohol"],
        ["cetirizine", "cold_med"], ["cold_med", "caffeine"], ["aspirin", "clopidogrel"], ["magnesium", "antacid"],
        ["omega3", "vitamin_e", "ginkgo"], ["tylenol", "cold_med", "alcohol"],
        ["tylenol", "cold_med", "ibuprofen", "alcohol", "warfarin"], ["unknown_id", "tylenol"], ["tylenol", "tylenol"],
        ["aspirin", "methotrexate"], ["potassium_supp", "lisinopril"], ["sertraline", "tramadol"],
        ["isotretinoin", "vitamin_a"], ["isotretinoin", "doxycycline"], ["methotrexate", "alcohol"],
        ["lithium", "ibuprofen"], ["ginseng", "warfarin"], ["glucosamine", "warfarin"],
        ["omega3", "aspirin"], ["ginkgo", "aspirin"],
    ]
    for ids in combos:
        check(f"parity evaluate {ids}", js_eval(ids), ls.evaluate(ids))
    for q, lang, limit in [("", "ko", 8), ("타이레놀", "ko", 8), ("감기약", "ko", 5), ("오메가3", "ko", 8),
                           ("와파린", "ko", 8), ("아세트아미노펜", "ko", 8), ("비타민", "ko", 10), ("마그네슘", "ko", 8),
                           ("tylenol", "en", 8), ("vitamin d", "en", 8), ("iron", "en", 8), ("zzzz", "ko", 8),
                           ("가나다라", "ko", 8), ("  ", "ko", 4)]:
        check(f"parity search {q!r}/{lang}", js_search(q, lang, limit), [x["id"] for x in ls.search_items(q, lang, limit)])
    for ms in [0, 1798761600000, 1798761599999, 1798761600001, 1798761600000 + 15 * 3600 * 1000, 1830297600000]:
        got = json.loads(ctx.eval(f"JSON.stringify(PillCore.dayKeyKst({ms}))"))
        check(f"parity dayKeyKst {ms}", got, ls.kst_day_key(ms))
    check("encodeBox/decodeBox", json.loads(ctx.eval("JSON.stringify(PillCore.decodeBox('tylenol,aspirin,bogus', PILL_DB_PLACEHOLDER))".replace("PILL_DB_PLACEHOLDER", json.dumps(MEDS, ensure_ascii=False)))),
          ["tylenol", "aspirin"])

    print(f"\n{'=' * 50}\ntest_core: {passes} PASS / {len(fails)} FAIL")
    if fails:
        print("FAILED:", fails[:20])
        sys.exit(1)


if __name__ == "__main__":
    main()
