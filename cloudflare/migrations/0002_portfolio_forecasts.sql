CREATE TABLE IF NOT EXISTS ledger_trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat TEXT NOT NULL,
  book TEXT NOT NULL CHECK(book IN ('real','paper')),
  listing TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('buy','sell')),
  qty_units INTEGER NOT NULL CHECK(qty_units BETWEEN 1 AND 1000000000000),
  price TEXT NOT NULL,
  currency TEXT NOT NULL,
  fx TEXT NOT NULL,
  gross_paise INTEGER NOT NULL CHECK(gross_paise BETWEEN 1 AND 100000000000),
  fee_paise INTEGER NOT NULL CHECK(fee_paise BETWEEN 0 AND 100000000000),
  recorded_at TEXT NOT NULL,
  voided INTEGER NOT NULL DEFAULT 0 CHECK(voided IN (0,1))
);
CREATE INDEX IF NOT EXISTS ledger_chat_book ON ledger_trades(chat,book,id);
CREATE TABLE IF NOT EXISTS cloud_forecasts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat TEXT NOT NULL,
  listing TEXT NOT NULL,
  currency TEXT NOT NULL,
  created_day TEXT NOT NULL,
  baseline_day TEXT NOT NULL,
  baseline REAL NOT NULL CHECK(baseline > 0),
  target_day TEXT NOT NULL,
  horizon INTEGER NOT NULL CHECK(horizon IN (7,30)),
  flat REAL NOT NULL CHECK(flat > 0),
  drift REAL NOT NULL CHECK(drift > 0),
  chosen TEXT NOT NULL CHECK(chosen IN ('flat','drift')),
  actual_day TEXT,
  actual REAL CHECK(actual > 0),
  last_attempt TEXT,
  note TEXT,
  UNIQUE(chat,listing,horizon,created_day)
);
CREATE INDEX IF NOT EXISTS forecast_chat_target ON cloud_forecasts(chat,target_day);
CREATE INDEX IF NOT EXISTS forecast_chat_model ON cloud_forecasts(chat,listing,horizon);
