# FinYups
Private financial intelligence bot — Phase 1 foundation (v0.1).

## What works
- Morning (08:00), evening (18:00) and Sunday weekly (19:00) briefings in Asia/Kolkata, including weekends, while the bot process runs.
- General briefings work immediately without a portfolio. Optional watch terms and market focus adjust ranking, not access to broader news.
- RSS/Atom source ingestion with published timestamps, headline deduplication, freshness filters, stable ranking, links and feed-health reporting.
- Telegram on-demand briefings, keyword news search, market preference, watchlist and pause/resume.
- SQLite persists settings, watchlists, scheduled delivery history and Telegram polling offset across normal restarts.
- Allowlisted private chat IDs only. No automatic trading, API keys in code, or LLM-generated prices.

## Getting started (Windows PowerShell)
Install Python 3.12 (3.11+ supported). No third-party packages required; Windows may need timezone data: `python -m pip install tzdata`.

```powershell
git clone https://github.com/jeevithrao/finyups.git
cd finyups
python -m unittest discover -s tests -v
python finyups.py preview
```

The preview fetches the configured source feeds and prints a briefing without Telegram credentials.

1. Create a separate Telegram bot using BotFather and save its token privately.
2. Open your bot in Telegram and send `/start`. Obtain your own numeric private chat ID through the Telegram Bot API or your existing trusted setup.
3. Set credentials in your local terminal (placeholders, not real secrets):

```powershell
$env:TELEGRAM_BOT_TOKEN = "YOUR_NEW_BOT_TOKEN"
$env:TELEGRAM_CHAT_IDS = "YOUR_PRIVATE_CHAT_ID"
python finyups.py run
```

For Linux/macOS:
```sh
export TELEGRAM_BOT_TOKEN='YOUR_NEW_BOT_TOKEN'
export TELEGRAM_CHAT_IDS='YOUR_PRIVATE_CHAT_ID'
python3 finyups.py run
```

Keep the process running to receive scheduled updates. This phase does not deploy a server or create a GitHub Actions scheduler. GitHub Actions is only used for CI. Avoid multiple simultaneous bot processes using the same Telegram token/database.

Optional environment variables:
- `FINYUPS_DATABASE`: SQLite path (default finyups.sqlite3)
- `FINYUPS_TIMEZONE`: IANA zone (default Asia/Kolkata)
- `FINYUPS_MARKET`: initial market focus (default global)
- `FINYUPS_SOURCES`: path to a trusted local source JSON file
- `TELEGRAM_CHAT_IDS`: comma-separated positive private chat IDs

`.env.example` is a reference; the program reads process environment variables, not .env files.

## Commands
/start, /help, /brief, /market [global|india|us|uk|europe|japan|hongkong|singapore|canada], /watch TERM, /unwatch TERM, /watchlist, /news TERM, /settings, /pause, /resume.

## Data and reliability
Initial sources are configured in sources.json. Source catalog references:
- https://bfsi.economictimes.indiatimes.com/rss/
- https://www.federalreserve.gov/feeds/feeds.htm
- https://support.bbc.co.uk/platform/feeds/UkNews.htm
- https://www.sec.gov/about/rss-feeds

Feeds are best-effort; a failed or empty source is reported. The bot uses supplied headlines and links, not full article scraping. Review each provider's applicable feed/use restrictions before public or commercial redistribution. Current coverage is concentrated in India, US and global business; market preferences for other regions are available but not comprehensive regional data coverage. No live quotes or full asset reports yet.

A five-minute process-local cache avoids repeating feed requests. General briefings use at most 48-hour-old headlines; weekly review uses up to seven days. Already sent headlines are suppressed in daily scheduled messages for seven days. Daily briefings are attempted within a 90-minute grace window. Delivery is saved after Telegram acknowledges the message; a crash in that interval may cause duplicate delivery. If a process is offline past the grace window, the missed slot is not replayed. Timezone is configurable deployment-wide.

## Security
Repository is public. Never commit tokens, chat IDs, portfolio files or database contents. If exposed, rotate the Telegram token immediately. Only configure trusted HTTPS source feeds. SQLite contains user preferences and should be backed up privately. This is a research tool, not investment execution software.

## Next phases
See ROADMAP.md. Actual investment report generation, price/return series, bonds, comparisons, portfolio import, automated event alerts, cross-source story clustering, broker fees, and hosted deployment are not implemented in v0.1.
