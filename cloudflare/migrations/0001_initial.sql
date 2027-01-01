CREATE TABLE IF NOT EXISTS profiles (
  chat TEXT PRIMARY KEY,
  market TEXT,
  budget INTEGER NOT NULL DEFAULT 900 CHECK (budget BETWEEN 1 AND 10000000),
  paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0,1))
);
CREATE TABLE IF NOT EXISTS watches (
  chat TEXT NOT NULL,
  term TEXT NOT NULL,
  PRIMARY KEY (chat, term)
);
CREATE TABLE IF NOT EXISTS processed (
  update_id INTEGER PRIMARY KEY,
  processed_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS processed_time ON processed(processed_at);
CREATE TABLE IF NOT EXISTS briefings (
  chat TEXT PRIMARY KEY,
  body TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
