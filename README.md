# FinYups
Private financial intelligence bot — Phase 8 setup and deployment readiness (v0.8).

**First-time users:** follow [SETUP.md](SETUP.md) for guided secret configuration, diagnostics, one-command startup, private backups and optional always-on Linux hosting. For Northflank container hosting, see [deploy/NORTHFLANK.md](deploy/NORTHFLANK.md). For card-free scheduled Telegram briefings, use [deploy/GITHUB_ACTIONS.md](deploy/GITHUB_ACTIONS.md). Interactive serverless beta: [deploy/CLOUDFLARE.md](deploy/CLOUDFLARE.md).

## What works
- Morning (08:00), evening (18:00) and Sunday weekly (19:00) briefings in Asia/Kolkata, including weekends, while the bot process runs.
- General briefings work immediately without a portfolio. Optional watch terms and market focus adjust ranking, not access to broader news.
- RSS/Atom source ingestion with published timestamps, headline deduplication, freshness filters, stable ranking, links and feed-health reporting.
- Telegram on-demand briefings, keyword news search, market preference, watchlist and pause/resume.
- SQLite persists settings, watchlists, manual/paper investment ledgers, alert rules, private notes, followed topics, scheduled delivery history and Telegram polling offset across normal restarts.
- Allowlisted private chat IDs only. No automatic trading, API keys in code, or LLM-generated prices.

## Start with the dashboard (no Telegram account or market key required)

```powershell
git clone https://github.com/jeevithrao/finyups.git
cd finyups
python dashboard.py
```

Open **http://127.0.0.1:8765** in your browser and choose **Getting started**. If you already cloned FinYups, run `git pull` instead of cloning again. The dashboard uses the same Python engines as the Telegram bot; no npm install or frontend build is needed.

- **Overview:** general news and a first-run checklist, whether or not you own investments.
- **Research:** search exact exchange listings, inspect price history, fundamentals when available, or explore the clearly labelled synthetic example.
- **Compare:** 1, 3, 6, 12, 36 or 60-month shared-date price comparisons, local currencies or INR conversion, optional explicit benchmark.
- **Forecast lab:** experimental 7/30 calendar-day price forecasts, immutable original candidate estimates, measured actual errors and opt-in recurrence.
- **Income:** explore hypothetical contributions, income targets, distribution records, broker cost estimates and a manual bond calculator.
- **Portfolio:** separate manual real and simulated paper ledgers; no orders are sent to brokers.
- **News & alerts:** general briefings, follow topics, watch terms, and daily-close price thresholds; the Telegram worker must be running to deliver scheduled messages.
- **Guide & settings:** plain-language definitions, suggested next steps, editable budget and market preferences, and contextual data limitations.

By default, dashboard profile 0 is separate from Telegram profiles. To use your existing Telegram profile, set `FINYUPS_DASHBOARD_CHAT_ID` to your own positive allowlisted chat ID, set `TELEGRAM_CHAT_IDS` to include that ID, and use the same SQLite path in both processes. The dashboard does not need the Telegram token. Keep the database private; the local dashboard is not a public multi-user web service. Do not expose its port to the internet.

For real security search, charts and price alerts, configure the optional market-data key described under Phase 2. The example chart is synthetic rather than a live quote. Reports can be downloaded as text. Daily news remains usable without a price-data key or portfolio. Scheduled delivery requires the separately running Telegram process; opening the dashboard does not start that scheduler.

Optional browser smoke test (uses synthetic fixtures, no credentials):
```sh
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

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

Keep the process running to receive scheduled updates and opt-in monitoring. This phase does not deploy a server or create a GitHub Actions scheduler. GitHub Actions is only used for CI. Avoid multiple simultaneous bot processes using the same Telegram token/database.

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
- https://www.ecb.europa.eu/home/html/rss.en.html
- https://www.boj.or.jp/en/tips.htm
- https://www.bankofcanada.ca/rss-feeds/

Feeds are best-effort; a failed or empty source is reported. The bot uses supplied headlines and links, not full article scraping. Review each provider's applicable feed/use restrictions before public or commercial redistribution. Current coverage includes India, US, global business and official central-bank RSS feeds for Europe, Japan and Canada. Other regions remain limited; a market preference does not imply comprehensive coverage. No live quotes; research uses an optional separately configured provider.

A five-minute process-local cache avoids repeating feed requests. General briefings use at most 48-hour-old headlines; weekly review uses up to seven days. Already sent headlines are suppressed in daily scheduled messages for seven days. Daily briefings are attempted within a 90-minute grace window. Delivery is saved after Telegram acknowledges the message; a crash in that interval may cause duplicate delivery. If a process is offline past the grace window, the missed slot is not replayed. Timezone is configurable deployment-wide.

## Security
Repository is public. Never commit tokens, chat IDs, portfolio files or database contents. If exposed, rotate the Telegram token immediately. Only configure trusted HTTPS source feeds. SQLite contains user preferences and should be backed up privately. This is a research tool, not investment execution software.

## Phase 2: security research
Obtain a personal API key from Twelve Data (check plan and exchange coverage); the free Basic plan is limited. For SEC US annual facts, set a real name and contact email user agent in line with SEC fair-access policy. Neither is required for daily briefings or the bond calculator.

```powershell
$env:TWELVEDATA_API_KEY = "YOUR_PERSONAL_KEY"
$env:SEC_USER_AGENT = "YOUR_NAME YOUR_CONTACT_EMAIL"
python finyups.py search Apple
python finyups.py research AAPL@XNGS
python finyups.py compare "AAPL@XNGS, MSFT@XNGS"
python finyups.py compareinr "AAPL@XNGS, MSFT@XNGS"
python finyups.py filings AAPL
python finyups.py bond 950 1000 6 5 2
```

Telegram equivalents: /search, /research, /compare, /compareinr, /filings, /bond.
Compare an asset against an accessible ETF or index listing to create a benchmark comparison. Search returns provider-listed symbols and exchanges; select the exact reference. The bot does not auto-pick among duplicate tickers.

**Methodology:** price returns use provider daily split-adjusted closes, not total returns. Dates are exchange-local; the requested end date conservatively excludes potentially incomplete sessions. Returns use the latest available daily close and a prior close within seven calendar days of the period start. Comparisons use shared daily endpoint dates, not different IPO start dates; cross-currency comparisons are labelled local unless INR conversion is selected. INR conversion uses the latest same-day or preceding daily FX close (maximum four calendar days gap; 95% coverage required), with no synchronized intraday pricing. Volatility is sample standard deviation of daily simple returns × sqrt(252), using at least 20 returns; maximum drawdown is peak-to-trough. SEC annual facts are USD US-GAAP 10-K/10-K/A facts for a shared fiscal year end; tags, filing dates and currency may limit coverage. The bond calculator assumes a non-callable fixed-rate bond, full coupon periods, no accrued interest/tax/default/fees and user-entered terms; it is not an individual bond data feed.

References:
- https://twelvedata.com/docs
- https://support.twelvedata.com/en/articles/5179064-are-the-prices-adjusted
- https://twelvedata.com/pricing
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data

**Coverage limits:** Global catalog access does not guarantee historical price, ETF, fund or exchange entitlement. Price metrics exclude dividends, fees, taxes and inflation. No universal bond lookup, bond price feed, audited valuation, individual company fundamentals outside available SEC USD US-GAAP facts, or full total-return series. Manual real/paper portfolios are implemented in Phase 4. No paid subscription is purchased or required to use news or the manual bond calculator.

## Phase 3: income intelligence and affordability
Telegram stores a monthly scenario budget per user; default INR 900 is an illustrative assumption, not a known user contribution. Change it with `/budget 750`. CLI uses FINYUPS_MONTHLY_BUDGET (default 900).

```powershell
$env:FINYUPS_MONTHLY_BUDGET = "900"
python finyups.py incomeplan 6 5 reinvest
python finyups.py target 1000 6
python finyups.py dividends AAPL@XNGS
python finyups.py screen "AAPL@XNGS, MSFT@XNGS"
python finyups.py discover
# Principal in INR; user-assumed FX INR/USD, FX markup %, fixed funding cost INR
python finyups.py fees compare_us 500 90 1.5 50
# Illustrative budget fit: exact listing, broker ID, FX assumptions
python finyups.py afford AAPL@XNGS groww_us 90 1.5 50
python finyups.py afford INFY@XNSE groww_in_nse 1 0 0
```

Telegram has the same commands with a slash, plus /budget. /discover uses a **small configurable sample universe** (universe.json, or FINYUPS_UNIVERSE); it is not a whole-market screener or recommendation list. /screen analyzes up to four user-specified candidates; unavailable candidates remain visible, sorted by reported trailing yield only, not safety or overall suitability. API rate limits and regional support can constrain results.

**Income methodology**
- Ex-date distribution amounts, not payment dates or received income. Trailing gross yield is the sum of reported distributions divided by the latest eligible daily close. No claim of full event coverage; if empty, no zero yield is assumed.
- Dividend response must match exchange, currency and symbol. Split endpoint must verify listing; if split history is unavailable or any split is observed during the lookback, aggregate per-share yields and pattern scores are withheld rather than guessing adjustment.
- Pattern score only where three previous 12-month windows have positive observed events and sufficient price history. 60 points for all three observed windows; each of two transitions earns 20 for non-declining distribution, 10 for decline of at most 20%, otherwise 0. This is an arbitrary **historical pattern indicator**, not dividend sustainability or a buy rating. SEC annual cash payout, operating cash flow and simple FCF coverage are displayed separately when issuer and period can be verified. Distributions and price risk are not combined into an unsupported safety score.
- Scenario projections use user-selected yield and fixed monthly contributions; optional reinvestment, constant assumed value and monthly payouts; taxes, losses, fees and inflation excluded. They do not predict investment returns.

**Broker cost methodology**
- Fee snapshots checked January 1, 2027: Groww India NSE/BSE equity delivery, Groww US standard stocks, Vested Basic standard US-listed securities. Sources: https://groww.in/pricing, https://groww.in/help/stocks/sx-demat-account/how-much-does-groww-charge-for-stocks-1, https://groww.in/pricing/us-stocks, https://groww.in/help/us-stocks/us-stocks-investing/who-owns-the-shares--47, https://support.vestedfinance.com/portal/en/kb/articles/is-there-any-commission-on-trading-us-securities-on-vested.
- Buy-side modeled costs only, not a total-cost or broker ranking: India schedule includes published brokerage cap and listed buy charges, with rounding omitted; US schedule includes published brokerage, Groww GST, and user-entered FX markup/funding fee. US regulatory/tax details for Vested, bank fees not entered, withdrawals and all sell fees are excluded. Re-check official pricing and actual contract note before relying on estimates.
- /afford uses observed daily close, whole-share INR delivery scenario (one-share lot assumed), or Groww US fractional scenario ($1 minimum assumption). Broker-specific eligibility, precise share increments, actual price, remittance minimum, fees and account availability **not verified**. Vested minimum order unverified; only modeled fee comparison supported. No executable order.
- The model supports new broker profiles through code/config changes; no broker account connection or order automation.

## Phase 4: private portfolios, paper simulation, and monitoring
Real = manual record of your own investments. Paper = simulated cash and manually entered simulated fills. Neither connects to a broker, places orders, or imports transactions automatically. Both work for recording entries without a market data key, using exact listing references from /search or user-verified ticker/MIC references consistently.

Telegram examples (illustrative inputs, not trade instructions):
```text
/fund paper 1000
/buy paper BBB@XNSE 2 100 INR 1 5
/sell paper BBB@XNSE 1 110 INR 1 5
/received paper BBB@XNSE 10
/portfolio paper
/transactions paper
/undo paper 4
/buy real AAPL@XNGS 0.01 200 USD 90 10 2026-12-01
/portfolio real
/journal paper BBB@XNSE Hypothetical thesis and evidence to revisit.
/journals paper
/alert AAPL@XNGS USD above 350
/alerts
/unalert 1
/follow central bank
/followups
/unfollow central bank
/follows
```

BBB is a hypothetical listing for the manual paper example. AAPL example is a hypothetical record using user-entered price/FX, not a current quote. /buy and /sell accept book, exact listing, quantity, price in local currency, currency, INR per currency unit, fees in INR, optional trade date. /received records user-entered net cash income in INR (use the actual payout date), not calculated dividends. /fund and /withdraw apply only to paper cash. Dates default to today's configured timezone; new records must be chronological in each book. /undo requires the exact latest entry ID in the same book. Rejects overselling, insufficient paper cash, inconsistent listing currency and malformed quantities. One real and one paper ledger per allowlisted chat. Records and notes are private SQLite data; protect and back up the database.

**Accounting and marks**
- FIFO cost basis in INR uses entered execution price, FX and fees. Sale realized P/L = INR gross proceeds − fees − disposed lot basis. Dividends are recorded separately. Unrealized P/L uses latest eligible completed daily price and same-day or preceding FX (maximum four calendar days), with timestamps and currency labels.
- No price API key required for recording entries. /portfolio attempts to mark up to eight open positions; daily summaries try at most two real holdings. On missing data, it reports partial marked value and withholds overall NAV/P&L. Paper cash and ledger are separate from actual holdings. Ratios are simple cost-basis ratios, not total-return/TWR or XIRR. No automatic split, spin-off, rights issue, tax lot adjustment, or entitlement calendar; do not rely on the ledger for tax reporting.
- /journal stores private notes, /journals shows latest five. /transactions shows latest 15 entries; database retains up to 2,000 ledger entries per book.
- Incoming Telegram updates use at-most-once processing (offset saved before a command). A failed Telegram reply will not automatically duplicate a recorded trade; a crash before execution can lose the command. Inspect /transactions before manually retrying an uncertain buy/sell. Only run one bot writer.

**Monitoring**
- General digest remains enabled without portfolio or watchlist. Real holding tickers and followed topics boost ranking, never fully replace general news where another headline is available. Paper holdings do not alter the real-portfolio daily summary.
- /follow creates an opt-in whole-keyword/phrase filter. Headline checks roughly every 15 minutes while running, at most three follow-up notifications (headlines) daily per chat; stories already delivered are suppressed. /followups [topic] displays recent matching collected headlines. Delivered headline metadata is archived for up to 30 days. Potential earlier related stories are suggested by title-token overlap; this is not a verified event, entity or causal link.
- /alert creates one-shot threshold conditions (above/below inclusively) on eligible daily closes dated on or after alert creation. Price checks roughly hourly, limited to eight active rules per chat; dependent on provider credentials, quotas and latest completed daily data. No intraday stream or guaranteed time of delivery. /pause stops scheduled briefings and alerts; /resume re-enables them. Price notifications are marked fired after successful send; crash between sending and persistence can still duplicate outgoing notifications.
- Sequential polling, data delays and source failures can delay updates. Do not depend on this system for time-critical market orders or price protection.

## Phase 6: Forecast lab (experimental)

Use the dashboard's Forecast lab, or in Telegram:

```
/search Apple
/forecast AAPL@XNGS 7
/forecasts
/forecasttrack 1
/evaluate
/forecaststop 1
```

Replace the listing and forecast ID with your own result. Forecasts are not recommendations or a profit strategy. No model uses your brokerage credentials, sends trades, or assumes that forecast accuracy means profitability. The optional Twelve Data key and adequate daily history are required. Stocks and supported exchange-listed instrument types only; no individual bond, dividend, earnings, news or macroeconomic forecasting yet.

- Choose 7 or 30 **calendar days** from the latest eligible completed close. Store the origin, issuance UTC timestamp, target, currency, model version, candidate predictions and diagnostics before the target. Close may be earlier than the issuance date because of conservative market-session handling. This is an anchor-to-target return, not a tradable return from the issuance moment.
- On evaluation, use the first available provider close at or after the target date (maximum 7 calendar days later). Compute realized return from the origin and outcome closes in the same later split-adjusted snapshot to avoid treating a split as a loss. Historical prices may be revised by the provider. If missing, remain pending until later valid history confirms the window is missing; then mark unavailable, not zero. Original predictions are never overwritten by the application. Outcomes are recorded once; subsequent provider corrections are not retroactively rescored.
- Models: no-change (0%), trailing 20/60 completed-observation log drift scaled by calendar duration, capped at ±0.5 log return. Price-only, local currency, excluding dividends, FX, taxes and fees. Minimum 120 valid closes, last 60 intervals within 120 days, and recent origin (within 5 days of conservative cutoff).
- Historical evaluation uses disjoint chronological windows (shared boundary close allowed) with no future observations as model inputs. First 70% of windows are selection; remaining 30% validation. Require at least 20 selection and 8 validation windows, and at least 5% lower MAE than no-change on each. If neither candidate qualifies, use no-change. With at least 5 matching, disjoint prospective outcomes, use their candidate shadow errors for ranking and require the same 5% improvement prospectively. Up to 30 most recent disjoint prospective outcomes are considered. This is adaptive **model selection**, not neural-network retraining. Historical validation is not independent of evolving price snapshots or repeated model selection; prospective performance is reported separately and cannot prove future predictive accuracy.
- Display historical validation absolute-error 80th percentile (at least eight windows) as an illustrative residual scale, not a calibrated prediction interval or loss bound. Aggregate journal MAE and exact-sign direction accuracy are descriptive; may pool horizons and overlapping observations. No attribution of errors to news or causal events.
- The opt-in Auto-renew control or /forecasttrack enables up to five per profile, waiting until matching pending forecasts settle/unavailable; /forecaststop stops renewal but keeps existing records. The Telegram worker checks due profiles roughly hourly (three due predictions and two renewals per scan, no automatic trading); paused profiles are skipped. On the standalone dashboard, use Check outcomes to advance manually in batches of five due predictions and two renewals. Keep the worker running for automatic evaluation/renewal; this release has no external hosted scheduler. Source and API outages may delay outcomes, and a stop may not interrupt a request already in progress.
- Phase 6 expands the dashboard comparison window and permits a selected benchmark with return differences in percentage points; comparisons of different currencies with no INR conversion suppress excess return.
- ECB, Bank of Japan and Bank of Canada feed URLs are linked from their official RSS directories; live availability is best-effort. No broader exchange data entitlements are implied.
- Evaluation methodology reference: https://otexts.com/fpp3/tscv.html

## Phase 7: Research and interface
- The dashboard now uses a custom procedural WebGL domain-warped liquid field that reacts to pointer position/velocity and touch-free pointer impulses. A Canvas 2D gradient fallback and static CSS background cover unsupported graphics; it is a visual flow effect, not a physics-accurate fluid solver. Render is capped near 30 FPS at reduced internal resolution and stops when the tab is hidden or ambient motion is off.
- Midnight (default) and Daylight themes, a visible motion toggle, and persistent browser-only appearance preferences. System reduced-motion overrides the animation switch. Masked heading reveals, staggered sections, cursor-local highlights, glass surfaces, optical alignment, tabular figures, responsive bento layout, and interruptible tactile press states. Bundled Space Grotesk regular/bold fonts are static OFL-licensed faces; no remote fonts or analytics. See web/fonts/OFL.txt.
- Up to five SEC annual fiscal periods (US GAAP USD, 10-K/10-K/A), sourced and period matched. Adjacent fiscal-year revenue growth and average-equity return only if matching financial tags, positive denominators, 330–400 day spacing. Also net/operating cash-flow margins, liabilities/assets, CFO minus reported capex proxy and cash dividend coverage. Reported cash dividends need positive denominator; missing inputs remain unavailable. Historic facts may be restated; these later snapshots are **not** point-in-time ML training data.
- Request filings independently in Research or via /filings. SEC User-Agent requires real contact information; API access and issuer matching still vary. No universal non-US financial statements, TTM or live valuation.
- Illustrative equity DCF: /value FCFE_per_share growth% discount% terminal_growth% years (or Research form). Inputs must be normalized free cash flow to equity per share in one currency, not the CFO-minus-capex proxy. Constant annual initial growth, annual end-period discounting, perpetuity terminal value; reject terminal growth >= discount, show 3x3 sensitivity to discount ±1 percentage point and terminal growth ±0.5 percentage point, and terminal value share. Not an inferred security price or recommendation. Method reference: https://pages.stern.nyu.edu/~adamodar/pdfiles/eqnotes/dcfall.pdf.
- Headline topics and relevance explanations use deterministic, whole-phrase keyword matching and selected market/watch terms, not sentiment or price causation. Related headline search uses the selected listing name and can miss aliases or return unrelated matches. News is not incorporated into the forecast model.
- Browser smoke suite on GitHub Actions checks motion preferences, theme, pointer tracking, responsive layout and existing user flows with synthetic fixtures; screenshots are available as a short-lived workflow artifact.

## Next phases
See ROADMAP.md. Persistent hosted deployment, comprehensive market data, complete global income screening, total-return series, individual bond lookup, full broker/tax cost coverage, portfolio import, full cashflow analytics and verified event clustering are still planned.
