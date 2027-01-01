CREATE TABLE IF NOT EXISTS cloud_alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat TEXT NOT NULL, listing TEXT NOT NULL,
  currency TEXT NOT NULL, direction TEXT NOT NULL CHECK(direction IN ('above','below')),
  threshold REAL NOT NULL CHECK(threshold>0), created_day TEXT NOT NULL,
  last_attempt TEXT, observed_day TEXT, observed_close REAL,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','matched','sent','cancelled'))
);
CREATE INDEX IF NOT EXISTS alert_chat_status ON cloud_alerts(chat,status,last_attempt);
CREATE TABLE IF NOT EXISTS forecast_tracks (
  chat TEXT NOT NULL, listing TEXT NOT NULL, currency TEXT NOT NULL,
  horizon INTEGER NOT NULL CHECK(horizon IN (7,30)),
  active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), last_attempt TEXT,
  PRIMARY KEY(chat,listing,horizon)
);
CREATE TABLE IF NOT EXISTS news_follows (chat TEXT NOT NULL, term TEXT NOT NULL, last_title TEXT, last_seen TEXT, PRIMARY KEY(chat,term));
CREATE TABLE IF NOT EXISTS news_seen (chat TEXT NOT NULL, article TEXT NOT NULL, seen_at TEXT NOT NULL, PRIMARY KEY(chat,article));
CREATE INDEX IF NOT EXISTS news_seen_time ON news_seen(chat,seen_at);
CREATE TABLE IF NOT EXISTS cloud_brokers (chat TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS filings_requests (
  chat TEXT NOT NULL, listing TEXT NOT NULL, ticker TEXT NOT NULL, venue TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('queued','claimed','ready','unavailable')),
  requested_at TEXT NOT NULL, claimed_at TEXT, result TEXT, updated_at TEXT,
  PRIMARY KEY(chat,listing)
);
CREATE TABLE IF NOT EXISTS dashboard_codes (
  hash TEXT PRIMARY KEY, chat TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL, consumed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS dashboard_codes_chat ON dashboard_codes(chat,expires);
CREATE TABLE IF NOT EXISTS dashboard_sessions (
  hash TEXT PRIMARY KEY, chat TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS dashboard_sessions_chat ON dashboard_sessions(chat,expires);
CREATE TABLE IF NOT EXISTS dashboard_mutations (
  session_hash TEXT NOT NULL, request_id TEXT NOT NULL, created INTEGER NOT NULL,
  PRIMARY KEY(session_hash,request_id)
);
CREATE TABLE IF NOT EXISTS position_marks (
  chat TEXT NOT NULL, book TEXT NOT NULL CHECK(book IN ('real','paper')),
  listing TEXT NOT NULL, qty_units INTEGER NOT NULL, basis_paise INTEGER NOT NULL,
  close_day TEXT NOT NULL, fx_day TEXT NOT NULL, value_paise INTEGER NOT NULL CHECK(value_paise>=0),
  updated_at TEXT NOT NULL, PRIMARY KEY(chat,book,listing)
);
CREATE TABLE IF NOT EXISTS mark_attempts (
  chat TEXT NOT NULL, listing TEXT NOT NULL, last_attempt TEXT NOT NULL, PRIMARY KEY(chat,listing)
);
