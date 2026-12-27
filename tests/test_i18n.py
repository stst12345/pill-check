#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 — KR/EN i18n 패리티 · 템플릿/앱 키 커버리지 · EN 한글 0 검사."""
from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
KO = SITE["i18n"]["ko"]
EN = SITE["i18n"]["en"]
TPL = (ROOT / "tools" / "index.template.html").read_text(encoding="utf-8")
PTPL = (ROOT / "tools" / "privacy.template.html").read_text(encoding="utf-8")
APP = (ROOT / "public" / "app.js").read_text(encoding="utf-8")
BUILD_KEYS = {"ad.top", "ad.mid", "ad.bottom", "homeHref", "isEn", "isKo", "styleHref", "privacyHref", "canonical"}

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
    check("ko/en 키 수 동일", len(KO), len(EN))
    check("ko/en 키 집합 동일", sorted(KO), sorted(EN))
    missing_en = [k for k in KO if not str(EN[k]).strip()]
    missing_ko = [k for k in EN if not str(KO[k]).strip()]
    check("빈 번역 없음 (en)", missing_en, [])
    check("빈 번역 없음 (ko)", missing_ko, [])
    hangul_en = [k for k, v in EN.items() if re.search(r"[가-힣]", str(v))]
    check("EN 번역에 한글 0", hangul_en, [])
    same_values = [k for k in KO if KO[k] == EN[k] and k not in ("brand.emoji", "lang.ko", "lang.en", "ad.label", "live.source", "nav.faq")]
    check_true("번역 누락(ko==en) 없음", len(same_values) == 0, str(same_values))

    # 템플릿 placeholder 커버리지
    phs = set(re.findall(r"\[\[([A-Za-z0-9_.]+)\]\]", TPL)) - BUILD_KEYS
    pphs = set(re.findall(r"\[\[([A-Za-z0-9_.]+)\]\]", PTPL)) - BUILD_KEYS
    check("index 템플릿 placeholder 전부 존재", sorted(k for k in phs if k not in KO), [])
    check("privacy 템플릿 placeholder 전부 존재", sorted(k for k in pphs if k not in KO), [])

    # app.js 정적 t('key') 전부 존재
    static_keys = set(re.findall(r"\bt\('([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)'", APP))
    check_true("app.js 정적 키 15개 이상", len(static_keys) >= 15, str(len(static_keys)))
    check("app.js 정적 키 전부 존재", sorted(k for k in static_keys if k not in KO), [])

    # 동적 키 패밀리
    dyn = []
    for sev in ("contra", "caution", "safe"):
        dyn += [f"sev.{sev}", f"verdict.{sev}", f"verdict.{sev}Desc"]
    dyn += ["verdict.single", "verdict.singleDesc", "verdict.empty", "verdict.emptyDesc"]
    dyn += ["src.dur", "src.general"]
    dyn += [f"slots.{s}" for s in ("morning", "lunch", "evening", "bedtime")]
    dyn += ["live.badgeLive", "live.badgeEmbedded", "live.checking", "live.matched", "live.noMatch", "live.timeout", "live.officialTitle", "live.source"]
    for card in SITE["related"]:
        dyn += [f"related.{card['key']}.title", f"related.{card['key']}.desc"]
    check("동적 키 전부 존재", sorted(k for k in dyn if k not in KO or k not in EN), [])

    # 템플릿이 실제로 쓰는 주요 문구
    for phrase in ("약궁합 체크", "내 약·영양제, 같이 먹어도 될까?", "병용금기 판정 결과", "오늘의 복용 체크리스트",
                   "자주 묻는 영양제·감기약 궁합 TOP 10", "건강·보험 정보 체크포인트", "개인정보처리방침"):
        check_true(f"KR 문구 {phrase}", phrase in json.dumps(KO, ensure_ascii=False))
    for phrase in ("Pill Check", "Drug Interaction Checker — Can I Take These Together?", "Interaction verdict",
                   "Today's dose checklist", "Top 10 supplement & cold-medicine combinations",
                   "Health & insurance checkpoints", "Privacy Policy"):
        check_true(f"EN 문구 {phrase}", phrase in json.dumps(EN, ensure_ascii=False))

    # 정적 페이지 언어 속성 · 한글 0
    ko_html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    en_html = (ROOT / "public" / "en" / "index.html").read_text(encoding="utf-8")
    check_true("KR html lang ko", '<html lang="ko" data-lang="ko">' in ko_html)
    check_true("EN html lang en", '<html lang="en" data-lang="en">' in en_html)
    check_true("EN 홈 한글 0", not re.search(r"[가-힣]", en_html))
    check_true("EN privacy 한글 0", not re.search(r"[가-힣]", (ROOT / "public" / "en" / "privacy.html").read_text(encoding="utf-8")))
    check_true("KR privacy 개인정보처리방침", "개인정보처리방침" in (ROOT / "public" / "privacy.html").read_text(encoding="utf-8"))
    check_true("EN privacy Privacy Policy", "Privacy Policy" in (ROOT / "public" / "en" / "privacy.html").read_text(encoding="utf-8"))
    check_true("언어 전환 /en/ 이동 로직", "target === 'en' ? '/en/' : '/'" in APP and "location.href = base + hash" in APP)
    check_true("hreflang ko/en/x-default EN", all(x in en_html for x in ('hreflang="ko"', 'hreflang="en"', 'hreflang="x-default"')))

    print(f"\n{'=' * 50}\ntest_i18n: {passes} PASS / {len(fails)} FAIL")
    if fails:
        print("FAILED:", fails[:20])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
