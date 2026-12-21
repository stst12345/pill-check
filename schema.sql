-- 💊 내 약·영양제 병용금기 체크기 (pill.1yeol.com) — Cloudflare D1 schema (pill-check-db)
-- api_cache: 식약처 e약은요·DUR 응답과 조합 판정 결과를 7일 캐싱 (개인정보 없음)
CREATE TABLE IF NOT EXISTS api_cache (
  cache_key TEXT PRIMARY KEY,
  payload TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_cache_expires ON api_cache(expires_at);

-- rate_events: IP 원문 대신 'pill-check:' + SHA-256 16자 해시만 단기 보관 (24시간 뒤 정리)
CREATE TABLE IF NOT EXISTS rate_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_key TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rate_events_key ON rate_events(client_key, created_at);

-- pill_checks: 개인을 식별하지 않는 조합 조회 수 (금기/주의/안전 결과만)
CREATE TABLE IF NOT EXISTS pill_checks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  combo_key TEXT NOT NULL,
  item_count INTEGER NOT NULL,
  overall TEXT NOT NULL,
  day TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pill_checks_day ON pill_checks(day);
