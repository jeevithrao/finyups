CREATE TABLE IF NOT EXISTS briefing_preferences (
  chat TEXT PRIMARY KEY,
  portfolio_focus INTEGER NOT NULL DEFAULT 1 CHECK(portfolio_focus IN (0,1)),
  income_focus INTEGER NOT NULL DEFAULT 1 CHECK(income_focus IN (0,1))
);
CREATE TABLE IF NOT EXISTS received_income (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat TEXT NOT NULL,
  book TEXT NOT NULL CHECK(book IN ('real','paper')),
  listing TEXT NOT NULL,
  amount_paise INTEGER NOT NULL CHECK(amount_paise BETWEEN 1 AND 100000000000),
  received_on TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  voided INTEGER NOT NULL DEFAULT 0 CHECK(voided IN (0,1))
);
CREATE INDEX IF NOT EXISTS income_chat_book ON received_income(chat,book,id);
