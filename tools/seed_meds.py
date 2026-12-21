#!/usr/bin/env python3
"""내 약·영양제 병용금기 체크기 — data/meds.json(단일 DB 원본) 생성.

items.json + interactions.json + 플래그·카테고리 메타를 합쳐 meds.json을 만든다.
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

CATEGORIES = {
    "otc": {"ko": "일반의약품", "en": "OTC Medicine", "emoji": "💊"},
    "rx": {"ko": "처방의약품", "en": "Prescription", "emoji": "🩺"},
    "supp": {"ko": "영양제·건강기능식품", "en": "Supplement", "emoji": "🌿"},
    "food": {"ko": "음식·음료", "en": "Food & Drink", "emoji": "🥤"},
}

FLAGS = {
    "acetaminophen": {"ko": "아세트아미노펜", "en": "Acetaminophen", "dup": True, "sev": "contra"},
    "nsaid": {"ko": "소염진통제(NSAID)", "en": "NSAIDs", "dup": True, "sev": "contra"},
    "sedative": {"ko": "진정·수면제", "en": "Sedatives", "dup": True, "sev": "contra"},
    "ssri": {"ko": "SSRI 항우울제", "en": "SSRI antidepressants", "dup": True, "sev": "caution"},
    "vitamin_a": {"ko": "비타민A", "en": "Vitamin A", "dup": True, "sev": "contra"},
    "antihistamine": {"ko": "항히스타민제", "en": "Antihistamines", "dup": True, "sev": "caution"},
    "iron": {"ko": "철분", "en": "Iron", "dup": True, "sev": "caution"},
    "calcium": {"ko": "칼슘", "en": "Calcium", "dup": True, "sev": "caution"},
    "magnesium": {"ko": "마그네슘", "en": "Magnesium", "dup": True, "sev": "caution"},
    "zinc": {"ko": "아연", "en": "Zinc", "dup": True, "sev": "caution"},
    "potassium": {"ko": "칼륨", "en": "Potassium", "dup": True, "sev": "caution"},
    "antiplatelet": {"ko": "항혈소판제", "en": "Antiplatelets", "dup": True, "sev": "caution"},
    "bleeding_supp": {"ko": "출혈 주의 영양제(오메가3·비타민E·은행잎)", "en": "Bleeding-risk supplements", "dup": True, "sev": "caution"},
    "caffeine": {"ko": "카페인", "en": "Caffeine", "dup": True, "sev": "caution"},
    "anticoagulant": {"ko": "항응고제", "en": "Anticoagulants", "dup": False},
    "vitamin_k": {"ko": "비타민K", "en": "Vitamin K", "dup": False},
    "vitamin_d": {"ko": "비타민D", "en": "Vitamin D", "dup": False},
    "vitamin_c": {"ko": "비타민C", "en": "Vitamin C", "dup": False},
    "vit_b": {"ko": "비타민B군", "en": "B vitamins", "dup": False},
    "multivitamin": {"ko": "종합비타민", "en": "Multivitamin", "dup": False},
    "folate": {"ko": "엽산", "en": "Folate", "dup": False},
    "probiotics": {"ko": "유산균", "en": "Probiotics", "dup": False},
    "lutein": {"ko": "루테인", "en": "Lutein", "dup": False},
    "coq10": {"ko": "코엔자임Q10", "en": "Coenzyme Q10", "dup": False},
    "ginseng": {"ko": "홍삼·인삼", "en": "Ginseng", "dup": False},
    "sjw": {"ko": "세인트존스워트", "en": "St. John's wort", "dup": False},
    "glucosamine": {"ko": "글루코사민", "en": "Glucosamine", "dup": False},
    "creatine": {"ko": "크레아틴", "en": "Creatine", "dup": False},
    "melatonin": {"ko": "멜라토닌", "en": "Melatonin", "dup": False},
    "alcohol": {"ko": "알코올", "en": "Alcohol", "dup": False},
    "grapefruit": {"ko": "자몽", "en": "Grapefruit", "dup": False},
    "ppi": {"ko": "위산분비억제제(PPI)", "en": "Proton pump inhibitors", "dup": False},
    "antacid": {"ko": "제산제", "en": "Antacids", "dup": False},
    "aluminum": {"ko": "알루미늄", "en": "Aluminum", "dup": False},
    "metformin": {"ko": "메트포르민", "en": "Metformin", "dup": False},
    "ccb": {"ko": "칼슘채널차단제", "en": "Calcium-channel blockers", "dup": False},
    "acei": {"ko": "ACE 억제제", "en": "ACE inhibitors", "dup": False},
    "arb": {"ko": "ARB", "en": "ARBs", "dup": False},
    "statin": {"ko": "스타틴", "en": "Statins", "dup": False},
    "levothyroxine": {"ko": "레보티록신", "en": "Levothyroxine", "dup": False},
    "antibiotic": {"ko": "항생제", "en": "Antibiotics", "dup": False},
    "penicillin": {"ko": "페니실린계", "en": "Penicillins", "dup": False},
    "fluoroquinolone": {"ko": "플루오로퀴놀론계", "en": "Fluoroquinolones", "dup": False},
    "tetracycline": {"ko": "테트라사이클린계", "en": "Tetracyclines", "dup": False},
    "opioid": {"ko": "마약성 진통제", "en": "Opioids", "dup": False},
    "serotonergic": {"ko": "세로토닌 작용", "en": "Serotonergic", "dup": False},
    "retinoid": {"ko": "레티노이드", "en": "Retinoids", "dup": False},
    "methotrexate": {"ko": "메토트렉세이트", "en": "Methotrexate", "dup": False},
    "lithium": {"ko": "리튬", "en": "Lithium", "dup": False},
    "estrogen": {"ko": "에스트로겐", "en": "Estrogen", "dup": False},
    "dextromethorphan": {"ko": "덱스트로메토르판", "en": "Dextromethorphan", "dup": False},
}

DUR_QUERIES = {
    "tylenol": "아세트아미노펜", "cold_med": "아세트아미노펜", "ibuprofen": "이부프로펜",
    "naproxen": "나프록센", "diclofenac": "디클로페낙", "aspirin": "아스피린",
    "cetirizine": "세티리진", "omeprazole": "오메프라졸", "antacid": "수산화마그네슘",
    "warfarin": "와파린", "clopidogrel": "클로피도그렐", "metformin": "메트포르민",
    "amlodipine": "암로디핀", "lisinopril": "리시노프릴", "losartan": "로사르탄",
    "atorvastatin": "아토르바스타틴", "levothyroxine": "레보티록신", "amoxicillin": "아목시실린",
    "ciprofloxacin": "시프로플록사신", "doxycycline": "독시사이클린", "sertraline": "세르트랄린",
    "tramadol": "트라마돌", "diazepam": "디아제팜", "zolpidem": "졸피드",
    "isotretinoin": "이소트레티노인", "methotrexate": "메토트렉세이트", "lithium": "리튬",
    "oral_contraceptive": "에스트로겐", "omega3": "오메가3", "vitamin_e": "비타민E",
    "vitamin_d": "비타민D", "vitamin_k": "비타민K", "vitamin_c": "비타민C",
    "vitamin_b_complex": "비타민B", "multivitamin": "종합비타민", "vitamin_a": "비타민A",
    "iron": "철분", "calcium": "칼슘", "magnesium": "마그네슘", "zinc": "아연",
    "folic_acid": "엽산", "probiotics": "유산균", "lutein": "루테인", "coq10": "코엔자임",
    "ginkgo": "은행잎", "ginseng": "홍삼", "st_johns_wort": "세인트존스워트",
    "glucosamine": "글루코사민", "creatine": "크레아틴", "melatonin": "멜라토닌",
    "caffeine": "카페인", "potassium_supp": "칼륨", "alcohol": "알코올", "grapefruit": "자몽",
}
DUR_QUERIES["zolpidem"] = "졸피뎀"

POPULAR = ["tylenol", "cold_med", "ibuprofen", "warfarin", "aspirin", "omeprazole",
           "levothyroxine", "iron", "calcium", "omega3", "vitamin_d", "magnesium"]

DUP_TEXT = {
    "contra": {
        "title": {"ko": "{name} 성분 중복 — 같이 먹지 마세요", "en": "Duplicate {name} — do not take together"},
        "desc": {"ko": "두 제품에 같은 {name} 성분이 들어 있어 함께 복용하면 과량이 될 수 있어요.",
                 "en": "Both products contain {name}. Taking them together can lead to an overdose."},
        "tip": {"ko": "제품 성분표를 확인하고 한쪽만 복용하거나 약사와 상의하세요.",
                "en": "Check both labels and use only one, or ask a pharmacist."},
    },
    "caution": {
        "title": {"ko": "{name} 중복 주의", "en": "Watch for duplicate {name}"},
        "desc": {"ko": "두 제품의 {name} 성분이 겹쳐 과량·부작용 위험이 커질 수 있어요.",
                 "en": "The {name} in both products overlaps and may raise the risk of excess or side effects."},
        "tip": {"ko": "함께 복용하기 전에 두 제품의 총 함량을 확인하세요.",
                "en": "Check the combined amount before taking both."},
    },
}


def main():
    items = json.loads((DATA / "items.json").read_text(encoding="utf-8"))
    interactions = json.loads((DATA / "interactions.json").read_text(encoding="utf-8"))
    ids = {it["id"] for it in items}
    for r in interactions:
        assert r["a"] in ids and r["b"] in ids, r
    for it in items:
        assert it["id"] in DUR_QUERIES, it["id"]
        for f in it["flags"]:
            assert f in FLAGS, (it["id"], f)
    db = {
        "meta": {
            "version": "2026-12-21",
            "nameKo": "내 약·영양제 병용금기 체크기",
            "nameEn": "Med & Supplement Interaction Checker",
            "sourceKo": "식약처 DUR 병용금기·e약은요 기준 대표 성분 데이터 + 내장 대표 DB",
            "sourceEn": "Representative ingredient data based on MFDS DUR & e-drug info + built-in database",
            "noticeKo": "공식 식약처 기준 대표 성분·병용금기 데이터베이스 + API 연동 준비",
            "noticeEn": "Official MFDS-based representative ingredient & interaction database + API integration",
            "disclaimerKo": "이 도구는 복약 정보 제공용이며 의사·약사의 진단·처방을 대신하지 않습니다. 복용 중인 약이 있으면 반드시 전문가와 상담하세요.",
            "disclaimerEn": "This tool is for medication information only and does not replace advice from a doctor or pharmacist. Always consult a professional about your medicines.",
            "itemCount": len(items),
            "interactionCount": len(interactions),
            "updated": "2026-12-21",
        },
        "categories": CATEGORIES,
        "flags": FLAGS,
        "dupText": DUP_TEXT,
        "popular": POPULAR,
        "durQueries": DUR_QUERIES,
        "items": items,
        "interactions": interactions,
    }
    out = DATA / "meds.json"
    out.write_text(json.dumps(db, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for f in ("items.json", "interactions.json"):
        p = DATA / f
        if p.exists():
            p.unlink()
    print("wrote", out, "items", len(items), "interactions", len(interactions))


if __name__ == "__main__":
    main()
