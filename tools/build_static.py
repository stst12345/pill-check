#!/usr/bin/env python3
"""💊 내 약·영양제 병용금기 체크기 (pill.1yeol.com) — 정적 산출물 빌더.

data/site_data.json + data/meds.json(단일 원본) + tools/*.template.html + src/core.js →
public/index.html(KR) · public/en/index.html(EN) · public/privacy.html · public/en/privacy.html ·
public/data.js · public/core.js · functions/_lib/core.js · functions/_lib/db-data.js ·
public/sitemap.xml · public/robots.txt · public/ads.txt · public/404.html · public/_headers
"""
from __future__ import annotations

import json
import pathlib
import re
import shutil

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
MEDS = json.loads((ROOT / "data" / "meds.json").read_text(encoding="utf-8"))
PUBLIC = ROOT / "public"
TOOLS = ROOT / "tools"
SRC = ROOT / "src"
FUNCS = ROOT / "functions" / "_lib"

SITE_URL = DATA["site"]["url"].rstrip("/")
ADS = DATA["adsense"]
SLOTS = ADS["slots"]
PH = re.compile(r"\[\[([A-Za-z0-9_.]+)\]\]")


def html_escape(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def build_dict(lang: str, page: str = "index") -> dict:
    i18n = DATA["i18n"][lang]
    d = {k: html_escape(v) for k, v in i18n.items()}
    d["lang"] = lang
    d["html_lang"] = i18n["html_lang"]
    d["og_locale"] = i18n["og_locale"]
    d["isKo"] = "true" if lang == "ko" else "false"
    d["isEn"] = "true" if lang == "en" else "false"
    d["ad.client"] = ADS["client"]
    d["ad.top"] = SLOTS["top"]
    d["ad.mid"] = SLOTS["mid"]
    d["ad.bottom"] = SLOTS["bottom"]
    d["homeHref"] = "/" if lang == "ko" else "/en/"
    d["privacyHref"] = "/privacy" if lang == "ko" else "/en/privacy"
    d["styleHref"] = "/style.css"
    if page == "index":
        d["canonical"] = SITE_URL + ("/" if lang == "ko" else "/en/")
    else:
        d["canonical"] = SITE_URL + ("/privacy" if lang == "ko" else "/en/privacy")
    return d


def render(template: str, mapping: dict) -> str:
    def sub(m):
        key = m.group(1)
        if key not in mapping:
            raise KeyError(f"missing placeholder: {key}")
        return mapping[key]
    return PH.sub(sub, template)


def build_top10(lang: str) -> str:
    rows = []
    for i, card in enumerate(DATA["top10"], 1):
        t = card[lang]
        items = ",".join(card["items"])
        rows.append(
            f'          <button type="button" class="top10-card" data-items="{html_escape(items)}" data-card="{card["id"]}">\n'
            f'            <span class="top10-rank" aria-hidden="true">{i:02d}</span>\n'
            f'            <span class="top10-emoji" aria-hidden="true">{card["emoji"]}</span>\n'
            f'            <span class="top10-text"><strong>{html_escape(t["title"])}</strong><small>{html_escape(t["sub"])}</small></span>\n'
            f'            <span class="top10-try" aria-hidden="true">{html_escape(DATA["i18n"][lang]["top10.try"])}</span>\n'
            f'          </button>'
        )
    return "\n".join(rows)


def build_related(lang: str) -> str:
    i18n = DATA["i18n"][lang]
    rows = []
    for card in DATA["related"]:
        k = card["key"]
        rows.append(
            f'          <a class="related-card" href="{html_escape(card["href"])}">\n'
            f'            <span class="related-icon" aria-hidden="true">{card["icon"]}</span>\n'
            f'            <span class="related-text"><strong>{html_escape(i18n[f"related.{k}.title"])}</strong>'
            f'<small>{html_escape(i18n[f"related.{k}.desc"])}</small></span>\n'
            f'          </a>'
        )
    return "\n".join(rows)


def build_jsonld(lang: str) -> str:
    t = DATA["i18n"][lang]
    canonical = SITE_URL + ("/" if lang == "ko" else "/en/")
    faq = [
        {
            "@type": "Question",
            "name": t[f"faq.q{i}"],
            "acceptedAnswer": {"@type": "Answer", "text": t[f"faq.a{i}"]},
        }
        for i in range(1, 7)
    ]
    graph = [
        {
            "@type": "WebApplication",
            "name": t["meta.ogTitle"] if False else (DATA["site"]["titleKo"] if lang == "ko" else DATA["site"]["titleEn"]),
            "url": canonical,
            "description": t["meta.description"],
            "applicationCategory": "HealthApplication",
            "operatingSystem": "Any",
            "inLanguage": lang,
            "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW" if lang == "ko" else "USD"},
        },
        {"@type": "FAQPage", "inLanguage": lang, "mainEntity": faq},
    ]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")


def build_data_js() -> str:
    config = {
        "site": DATA["site"],
        "adsense": ADS,
        "related": DATA["related"],
        "top10": DATA["top10"],
    }
    return (
        "// 💊 내 약·영양제 병용금기 체크기 — data/site_data.json·data/meds.json에서 생성 (직접 수정하지 마세요)\n"
        "window.PILL_I18N = " + json.dumps(DATA["i18n"], ensure_ascii=False) + ";\n"
        "window.PILL_CONFIG = " + json.dumps(config, ensure_ascii=False) + ";\n"
        "window.PILL_DB = " + json.dumps(MEDS, ensure_ascii=False) + ";\n"
    )


def build_core() -> None:
    src = (SRC / "core.js").read_text(encoding="utf-8")
    (PUBLIC / "core.js").write_text(src, encoding="utf-8")
    FUNCS.mkdir(parents=True, exist_ok=True)
    (FUNCS / "core.js").write_text(
        src.rstrip() + "\n\nexport const PillCore = globalThis.PillCore;\n", encoding="utf-8"
    )
    (FUNCS / "db-data.js").write_text(
        "// data/meds.json에서 생성 — 직접 수정하지 마세요\nexport const PILL_DB = "
        + json.dumps(MEDS, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )


SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
  <url>
    <loc>https://pill.1yeol.com/</loc>
    <lastmod>2026-12-21</lastmod>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
    <xhtml:link rel="alternate" hreflang="ko" href="https://pill.1yeol.com/"/>
    <xhtml:link rel="alternate" hreflang="en" href="https://pill.1yeol.com/en/"/>
    <xhtml:link rel="alternate" hreflang="x-default" href="https://pill.1yeol.com/"/>
  </url>
  <url>
    <loc>https://pill.1yeol.com/en/</loc>
    <lastmod>2026-12-21</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.9</priority>
    <xhtml:link rel="alternate" hreflang="ko" href="https://pill.1yeol.com/"/>
    <xhtml:link rel="alternate" hreflang="en" href="https://pill.1yeol.com/en/"/>
    <xhtml:link rel="alternate" hreflang="x-default" href="https://pill.1yeol.com/"/>
  </url>
  <url>
    <loc>https://pill.1yeol.com/privacy</loc>
    <lastmod>2026-12-21</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.4</priority>
    <xhtml:link rel="alternate" hreflang="ko" href="https://pill.1yeol.com/privacy"/>
    <xhtml:link rel="alternate" hreflang="en" href="https://pill.1yeol.com/en/privacy"/>
    <xhtml:link rel="alternate" hreflang="x-default" href="https://pill.1yeol.com/privacy"/>
  </url>
  <url>
    <loc>https://pill.1yeol.com/en/privacy</loc>
    <lastmod>2026-12-21</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.3</priority>
    <xhtml:link rel="alternate" hreflang="ko" href="https://pill.1yeol.com/privacy"/>
    <xhtml:link rel="alternate" hreflang="en" href="https://pill.1yeol.com/en/privacy"/>
    <xhtml:link rel="alternate" hreflang="x-default" href="https://pill.1yeol.com/privacy"/>
  </url>
</urlset>
"""

HEADERS = """/data.js
  Cache-Control: public, max-age=300
/core.js
  Cache-Control: public, max-age=300
/style.css
  Cache-Control: public, max-age=300
/app.js
  Cache-Control: public, max-age=300
/og-image.png
  Cache-Control: public, max-age=86400
"""

NOT_FOUND = """<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>404 — 페이지를 찾을 수 없어요 | 약궁합 체크</title>
  <meta name="robots" content="noindex">
  <link rel="stylesheet" href="/style.css">
</head>
<body class="privacy-page">
  <main class="wrap prose privacy-body">
    <h1>404 — 페이지를 찾을 수 없어요</h1>
    <p class="lead">Page not found.</p>
    <p><a class="btn btn-small" href="/">← 약궁합 체크로 돌아가기</a></p>
  </main>
</body>
</html>
"""


def main() -> None:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    (PUBLIC / "en").mkdir(parents=True, exist_ok=True)

    idx_tpl = (TOOLS / "index.template.html").read_text(encoding="utf-8")
    priv_tpl = (TOOLS / "privacy.template.html").read_text(encoding="utf-8")

    for lang in ("ko", "en"):
        d = build_dict(lang, "index")
        html = render(idx_tpl, d)
        html = html.replace("<!--JSONLD-->", build_jsonld(lang))
        html = html.replace("<!--TOP10-->", build_top10(lang))
        html = html.replace("<!--RELATED-->", build_related(lang))
        out = PUBLIC / ("index.html" if lang == "ko" else "en/index.html")
        out.write_text(html, encoding="utf-8")

        pd = build_dict(lang, "privacy")
        phtml = render(priv_tpl, pd)
        pout = PUBLIC / ("privacy.html" if lang == "ko" else "en/privacy.html")
        pout.write_text(phtml, encoding="utf-8")

    (PUBLIC / "data.js").write_text(build_data_js(), encoding="utf-8")
    build_core()
    (PUBLIC / "sitemap.xml").write_text(SITEMAP, encoding="utf-8")
    (PUBLIC / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\nSitemap: https://pill.1yeol.com/sitemap.xml\n", encoding="utf-8"
    )
    (PUBLIC / "ads.txt").write_text(
        "google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0\n", encoding="utf-8"
    )
    (PUBLIC / "_headers").write_text(HEADERS, encoding="utf-8")
    (PUBLIC / "404.html").write_text(NOT_FOUND, encoding="utf-8")
    print("built public/ (ko+en index/privacy, data.js, core.js, sitemap, robots, ads.txt, 404) + functions/_lib")


if __name__ == "__main__":
    main()
