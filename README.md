# 💊 내 약·영양제 병용금기 체크기 (`pill.1yeol.com`)

약·영양제를 검색해 **내 약통**에 담으면 병용금기·중복 성분·복용 시간 간격을 신호등(안전/주의/금기)으로 바로 판정하는 무료 웹 도구.

- **라이브**: https://pill.1yeol.com (KR) · https://pill.1yeol.com/en/ (EN)
- **스택**: 정적 사이트 + Cloudflare Pages Functions + D1 (`pill-check-db`) · GitHub `stst12345/pill-check`
- **데이터**: 내장 대표 성분 DB 54종 · 상호작용 규칙 108종(금기 16 / 주의 83 / 좋은 궁합 9) + 식약처 공공데이터 실시간 API
  - e약은요 `DrbEasyDrugInfoService/getDrbEasyDrugList` (제품 검색)
  - DUR 품목정보 `DURPrdlstInfoService03/getUsjntTabooInfoList03` (병용금기)
  - 두 API 모두 **D1에 7일 캐싱**하고, 응답 지연·실패 시 내장 DB로 폴백한다.

## 주요 기능

1. **검색 → 약통 담기 → 즉시 판정**: 이름 일부/성분명으로 검색(한·영), 2개 이상 담으면 바로 신호등 판정.
2. **판정 내용**: 명시 병용금기·주의 규칙 + 같은 성분 플래그 중복(예: 아세트아미노펜·항히스타민·출혈 주의 영양제) 자동 감지, 복용 간격 칩(2시간/4시간), 약별 주의 성분·복용 팁, 식약처 DUR 공식 기록 일치 표시.
3. **자주 묻는 영양제·감기약 궁합 TOP 10**: 원클릭 카드로 두 제품을 약통에 담고 바로 판정.
4. **오늘의 복용 체크리스트**: 아침·점심·저녁·취침 체크, 진행률, 날짜가 바뀌면 자동 초기화 (localStorage).
5. **결과 공유**: 클립보드로 텍스트 복사 + `#box=id,id` 주소로 같은 약통 다시 열기.
6. **KR/EN**: `/`·`/en/`, `hreflang`, 언어 전환 시 약통 유지, EN 페이지 한글 0.
7. **수익화**: 애드센스 전용 3슬롯 (상단 디스플레이 `8039389961` · 중간 인아티클 `9877893278` · 하단 멀티플렉스 `6303636461`), `ads.txt`·`privacy`·`robots.txt`·`sitemap.xml`·`og-image.png`·404.

## API (`functions/api/[[path]].js`)

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/health` | D1 연결 상태 · `apiConfigured` · 안내 문구 |
| GET | `/api/config` | 사이트·애드센스 슬롯·캐시 일수·내장 DB 규모 |
| GET | `/api/search?q=&lang=` | 내장 DB 검색 + 식약처 e약은요 실시간 검색(D1 7일 캐시) |
| POST | `/api/check` `{ids:[...]}` | 병용금기 판정 + 식약처 DUR 실시간 일치(D1 7일 캐시), 익명 조회 수 기록 |
| GET | `/api/stats` | 오늘(KST)/전체 익명 조합 조회 수 |

- **무료 한도 방어**: IP는 `'pill-check:' + SHA-256 16자` 해시만 보관(24시간 뒤 정리), IP 해시당 10분 60회 제한.
- **D1 `api_cache`**: 성공 7일, 업스트림 타임아웃 5분, 오류 1시간. `pill_checks`에는 개인 식별 정보 없이 조합 수·결과만.
- **시크릿**: `DATA_GO_KR_API_KEY` (Cloudflare Pages 프로덕션 secret, 평문 저장 금지).

## 폴더 구조

```
data/site_data.json      사이트·광고 슬롯·TOP10·관련 도구·KR/EN i18n (원본)
data/meds.json           약·영양제 54종 · 상호작용 108종 · 플래그 · DUR 조회어 (원본)
src/core.js              검색·판정 순수 JS (브라우저 + Functions 공용)
tools/seed_*.py          데이터 생성 스크립트
tools/build_static.py    정적 산출물 빌더 (public/*, functions/_lib/*)
tools/make_og.py         og-image.png (1200×630)
public/                  배포 산출물 (index.html, en/, privacy, data.js, core.js, app.js, style.css ...)
functions/api/[[path]].js  Cloudflare Pages Functions API
local_server.py          로컬 SQLite D1 에뮬레이션 서버 (mock / live / off)
schema.sql               D1 스키마 (api_cache, rate_events, pill_checks)
tests/                   test_core · test_functions_js · test_i18n · test_api · test_ui
```

## 로컬 실행

```bash
python3 tools/build_static.py && python3 tools/make_og.py
python3 local_server.py --port 8793 --fresh --api-mode mock   # mock: 결정적 가짜 식약처 응답
# python3 local_server.py --port 8793 --fresh --api-mode live  # 실제 API (DATA_GO_KR_API_KEY 환경변수 필요)
```

## 테스트

```bash
python3 tests/test_core.py
python3 tests/test_functions_js.py
python3 tests/test_i18n.py
python3 tests/test_api.py
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
```

## 주의

이 도구는 복약 정보를 빠르게 확인하기 위한 **참고용** 도구이며 의사·약사의 진단·처방을 대신하지 않는다.
