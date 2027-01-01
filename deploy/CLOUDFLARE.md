# Card-free interactive cloud beta

Daily news continues through GitHub Actions. A Cloudflare Worker receives authenticated private Telegram messages, D1 stores cloud preferences, watches and latest briefings, and Twelve Data supplies recent price-only reports. No polling process or public financial dashboard is required. The full Python portfolio/income/forecast application remains local; its SQLite database is not copied or synchronized. This is an incremental migration, not feature parity.

Use the Cloudflare Workers Free plan and a D1 free database. Check [limits](https://developers.cloudflare.com/workers/platform/limits/) before upgrading; the free CPU ceiling is tight, and actual live performance is not yet verified. Do not add a card/pay for a plan if the free setup is not available.

## A. Create and deploy the Worker

Install prerequisites: Python 3.12 and Node/npm. In PowerShell, from the repository:

```powershell
git pull --ff-only
cd cloudflare
npx wrangler@4 login
npx wrangler@4 d1 create finyups
```

Complete login in your own browser. If offered automatic binding/config generation, decline (the repo includes an example). Copy the D1 **database ID** shown, not an API token. Create the local configuration:

```powershell
Copy-Item wrangler.example.toml wrangler.toml
notepad wrangler.toml
```

Replace only `REPLACE_WITH_DATABASE_ID` with the created D1 database ID. Save, then run:

```powershell
npx wrangler@4 d1 migrations apply finyups --remote
npx wrangler@4 deploy
```

Save your exact HTTPS Worker origin (e.g. `https://finyups.your-account.workers.dev`). If Cloudflare asks to enable a workers.dev subdomain, follow the free-plan prompt. Do not create a custom DNS domain or paid product. The Worker refuses requests without configured secrets; its /health route is a non-sensitive basic check only.

## B. Inject secrets

In PowerShell, run each command separately and enter its value at the Wrangler prompt, never on the command line or in Git:

```powershell
npx wrangler@4 secret put TELEGRAM_BOT_TOKEN
npx wrangler@4 secret put TELEGRAM_CHAT_IDS
npx wrangler@4 secret put TWELVEDATA_API_KEY
npx wrangler@4 secret put TELEGRAM_WEBHOOK_SECRET
npx wrangler@4 secret put BRIEFING_BRIDGE_SECRET
```

The first three use your existing local `.env` values (open it privately in your editor). Generate **two distinct** random secrets locally using the command below twice. Save each securely: webhook secret is for Telegram authentication; bridge secret is for GitHub-to-Worker communication. Do not paste secrets into chat, commits, repository variables, screenshots, or public logs.

```powershell
py -3.12 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Configure the generated values privately when prompted by Wrangler. The Worker limits recipients to 10 positive private chat IDs, matching the configured GitHub allowlist.

## C. Enable Telegram webhook

Stop the local Telegram worker, if still running. Telegram doesn't allow webhook and long polling simultaneously. Do not change the scheduled GitHub workflow; it sends outbound messages and does not poll.

```powershell
cd ..
py -3.12 telegram_webhook.py install
```

Enter the deployed origin and the **same webhook secret** as in Cloudflare. Confirm installation. Pending updates are preserved. Verify /start, /settings, /market india, /watch bonds, /watchlist and /search AAPL. Try /research AAPL@XNGS and /compare AAPL@XNGS, MSFT@XNGS only if provider access permits. Listings may be found even if your key cannot access their prices. Reports cover up to 30 earlier daily closes; they are not full fundamentals or predictions.

If Telegram refuses registration with `Failed to resolve host` while the Worker is reachable, first retry after DNS has had time to propagate. If it persists, `py -3.12 telegram_webhook.py install --pin-dns` provides a temporary fallback: it resolves the hostname locally, verifies the public IPv4 address using normal certificate verification and the expected /health response, then uses Telegram's optional fixed address. A Cloudflare address can change; reinstall without the flag once DNS works. Do not disable TLS.

If the Worker doesn't respond, check Cloudflare logs/metrics, bindings and Telegram status without sharing raw logs containing private details. Roll back rather than disabling authentication:

```powershell
py -3.12 telegram_webhook.py status
py -3.12 telegram_webhook.py remove
```

Removing the webhook allows local polling again; avoid duplicate scheduled delivery by disabling the GitHub schedule before running the original local worker. The local private dashboard can run by itself at any time.

## D. Connect existing GitHub briefing workflow to D1

Only after webhook commands work:

1. In [repository Actions settings](https://github.com/jeevithrao/finyups/settings/secrets/actions), add a new repository **secret** `FINYUPS_BRIDGE_SECRET` using the exact Cloudflare BRIEFING_BRIDGE_SECRET value.
2. Under **Variables**, add `FINYUPS_WORKER_URL` using the exact deployed HTTPS origin without a path. Keep `FINYUPS_SCHEDULE_ENABLED=true` for the prior schedule.
3. Run [FinYups daily briefings](https://github.com/jeevithrao/finyups/actions/workflows/briefings.yml) manually. It will read private D1 market/watch/pause preferences and save a current briefing per allowed chat. No personal database is moved. Send /brief to retrieve the stored snapshot. Verify /pause followed by a manual workflow (no Telegram push, but /brief cache refreshes), then /resume.

The bridge fails closed if secrets/config are partially set, the allowlists differ, or the profile endpoint is unavailable. This avoids ignoring pause settings or sending to unexpected users. Remove **both** optional GitHub settings to return to previous stateless scheduling; this bypasses cloud watch/pause settings, so disable the schedule first if you have paused delivery. If storing the cache fails after settings are read, the workflow still attempts eligible deliveries and reports failure; do not blindly rerun.

## Limitations

- Free CPU, request, D1 and market data allowances apply; do not promise uninterrupted service.
- Cloud settings and watches are independent of the local SQLite database. Cloud /brief returns the last cached snapshot, not real-time news.
- Cloud /research and /compare cover recent price-only performance, exact listing checks and shared dates, not total return, INR conversion, full fundamentals, bonds or the advanced local report.
- Full portfolio persistence, prediction journal, automated evaluation and dashboard synchronization are not migrated. No money is traded.
- Local Node tests exercise real SQLite with a D1-compatible adapter and mocked external calls; live Workers deployment, free CPU headroom and credentials must be verified on your account. The webhook uses attempt-once message claims to avoid repeating mutations; a failed response may require resending the command.


## Phase 11 upgrade (existing deployments)

From the existing checkout, keep the existing ignored `cloudflare/wrangler.toml` and all secrets.
Run:

```powershell
git pull
cd cloudflare
npx --yes wrangler@4 d1 migrations apply finyups --remote
npx --yes wrangler@4 deploy
```

Do not recreate the database or reinstall the webhook. Migration 0002 adds tables without changing existing profiles, watches or briefings. Before deployment, the scheduled evaluation route may return 404; briefing delivery remains independent. After deployment, use `/help` in the private bot.

Practice with illustrative inputs (not current quotes or recommendations):

```
/buy paper AAPL@XNGS 0.1 200 USD 85 0
/portfolio paper
/transactions paper
/sell paper AAPL@XNGS 0.05 210 USD 85 0
/portfolio paper
```

Fields: book, exact listing identifier (user-entered, not verified), quantity, unit price, currency, INR per currency unit (1 for INR), fees in INR. Record trades in chronological execution order; cloud entries use record time, do not allow backdating. Latest active entry can be voided with `/undo paper ID` using the actual ID from transaction history. No order is placed, and the practice book does not simulate cash. A book is capped at 200 entries, including voids. FIFO figures use manual FX and fees and exclude tax, dividends and live valuations. The local SQLite portfolio is separate; nothing is imported.

Use `/forecast AAPL@XNGS 7` (only if exact listing price entitlement exists) and `/forecasts`. The cloud lab records a flat price baseline and a capped trailing log trend; target is 7 or 30 calendar days from issuance UTC. It uses at least 21 recent completed daily observations, with the current UTC date excluded. Outcome is the first available completed close at/after target (up to seven days later), with matching listing/currency and a baseline revision check. Missing or changed data is never scored as zero. Absolute percentage error is relative to actual price; candidate values are frozen. The last 30 scored records are filtered to non-overlapping observations and only at least ten matching listing/horizon/currency outcomes with >10% improvement in error can switch from flat to drift. This is model selection, not a trained neural model, and is not evidence of profitability. There is no auto-renewal in cloud beta. Up to 12 pending and 500 total records per private chat; evaluations retry at most once per record per UTC day until 90 days after target, then remain visible as expired.

Existing GitHub schedule checks one due forecast per unpaused chat per run, after attempting the news delivery. If no forecast is eligible it uses no market provider requests. `/evaluate` can check manually. The provider must support the requested history length (up to 100 observations); missing coverage or revised prices may prevent scoring. /forecasts shows results. Existing local tools remain independent.

Run `node --test cloudflare/worker.test.mjs` using Node 24+ to test the D1-compatible SQLite fixture locally. This does not validate actual Cloudflare CPU quotas, market entitlements or Telegram delivery.


## Phase 12 upgrade: cloud research, income and read-only dashboard

From the repository root, keep the existing ignored configuration and all secrets:

```powershell
git pull
cd cloudflare
npx --yes wrangler@4 d1 migrations apply finyups --remote
npx --yes wrangler@4 deploy
```

Apply migration 0003 before deploying. Existing tables are unchanged; no webhook, API key or GitHub secret needs replacing. In Telegram use `/guide`, `/guide research`, `/guide income`, `/guide news`.

Example commands (all prices, yields, fees and amounts are illustrative):

```
/market us
/search AAPL
/research AAPL@XNGS 90
/compare AAPL@XNGS, MSFT@XNGS 90
/dividends AAPL@XNGS
/incomeplan 5 5 cash
/target 500 5
/bond 980 1000 6 3 2
/afford 200 1 5 0.5 whole
```

Price reports show actual common dates, sample closing range, drawdown, close-to-close variability and currency limitations. Dividend endpoint depends on provider plan; historical ex-dates are not payment dates. Raw amounts are not split-normalized, so trailing yields are withheld. Do not purchase a plan for this feature. The manual income tools and calculators do not need any provider access. Bond math is based on user-entered verified terms, not bond quotes. All models exclude applicable taxes/fees unless explicitly entered.

`/received paper AAPL@XNGS 25` records fictional net INR income after a paper buy exists; `/income paper` shows month/year/all-time totals and latest entries. Use real only for cash actually received. `/undoincome paper ID` voids the latest active income entry, separately from trades. Manual amounts are independent records, not inferred entitlements; void any related erroneous payout separately. Each income book has a 200-record cap including voids.

Briefing focus defaults on. Only up to 20 sorted, open real listing identifiers per allowlisted chat are transmitted to the authenticated GitHub runner, not quantities, amounts, trade history or paper holdings. Up to two case-sensitive ticker matches and one income-related headline are prioritized before general market/watch headlines. Short identifiers and names without ticker text may be missed; use `/watch company name`. No match means no verified headline match, not no news. Disable using `/portfoliofocus off` and/or `/incomefocus off`; changes affect new briefings only. Existing cached text is not rewritten until refreshed. With no portfolio, general news continues; scheduled checks still use best-effort GitHub scheduling.

Optional local cloud view:

```powershell
cd ..
py -3.12 dashboard.py --cloud
```

Enter your Worker HTTPS origin and the existing bridge secret when prompted (not the bot token or webhook secret). Environment variables FINYUPS_WORKER_URL and FINYUPS_BRIDGE_SECRET can also supply values; never paste secrets into chat. The local .env or environment must contain the same Telegram allowlist as the Worker. If multiple private chats are configured, add `--cloud-chat YOUR_CHAT_ID`. Open http://127.0.0.1:8765 and visit Settings → Cloud snapshots. Choose a section and Refresh. Bridge credentials stay in the local Python process, not in frontend JS or browser storage; the existing dashboard session and loopback host restrictions protect the route. This is a read-only point-in-time cloud view, not ongoing sync or remote hosting. Local portfolio edits still affect SQLite only.


## Consolidated Phases 13–20 upgrade

One deployment from the existing local repository root (do not recreate D1 or reinstall Telegram webhook):

```powershell
git pull
cd cloudflare
npx --yes wrangler@4 d1 migrations apply finyups --remote
npx --yes wrangler@4 deploy
```

Migration 0004 adds tables only, preserving prior history. Apply all pending migrations before deploying; existing ignored wrangler.toml and all five existing Worker secrets remain unchanged. The GitHub Actions workflow works with the old Worker while migration is pending: new optional maintenance endpoints returning 404 are logged without blocking news.

### Private browser workspace
1. In the private Telegram bot send `/dashboard`.
2. Open the HTTPS Worker link shown (e.g. https://finyups.jeevithrao.workers.dev/app). Enter the one-time pairing code only on that page. It expires after 10 minutes and is consumed at sign-in. Do not share it or paste it into ChatGPT.
3. Review holdings, valuation, income, forecasts, alerts, briefing and broker preference. Use a guide or run a supported command. Changes require explicit confirmation and share the same D1 cloud profile as Telegram. Sign out or use `/logoutcloud` to revoke all browser access. Session lasts up to 12 hours; a new connection replaces the previous browser session.
4. Download private JSON backup in the dashboard. This is a paginated, non-atomic owner export, not an importable or scheduled offsite backup; avoid concurrent edits while saving, store securely.

The local SQLite dashboard remains separate and unchanged. No bridge secret is needed in the hosted browser. HTTPS, same-origin requests, hashed pairing/session tokens, strict HttpOnly cookies, mutation claims, chat allowlist and plain text rendering are enforced. This is a private single-profile beta, not publicly open signup or a security certification.

### Commands
- `/mark real 1`, `/valuation real` — completed-close mark per holding and cached INR coverage. Mark assumes quantities already reflect splits; no live tick, exit charges or automatic corporate-action correction. An idle scheduled slot refreshes one real holding when forecast/alert work does not consume market requests. Incomplete or stale coverage stays explicit.
- `/alert TICKER@MIC USD above 200`, `/alerts`, `/unalert ID` — illustrative threshold; one eligible rule checked per scheduled slot, once per rule per UTC day. Only completed closes dated no earlier than rule creation can trigger; matching is one-shot, recorded before delivery, and ambiguous delivery remains visible. Not intraday or guaranteed alert timing.
- `/research REF 90`, `/compare REF, OTHER 90`, `/compareinr REF, OTHER 90` — price-only history, FX closes on/before price date within seven days.
- `/filings REF` — request US common-stock Nasdaq/NYSE annual facts through GitHub. Optional GitHub Actions secret SEC_USER_AGENT must contain your real contact identity/email as required for SEC access. If absent or provider refuses, report says unavailable. Check again after scheduled workflow. No new secret needed for other features.
- `/yield REF` — optional corporate-action endpoint; reported gross trailing yield only with verified identity, full price lookback, positive reported payments and no detected split. Do not buy a plan to make it work. `/dividends` gives raw reported ex-date events if available; no payout guarantee.
- `/discover keyword`, `/screen REF, OTHER`, `/incomecheck REF 5 0 whole` — filtered listing discovery, budget fit and explicit hypothetical yield scenario. Not ranked investments or actual payout/eligibility. `/bondlookup` links to public official sources; `/bond` calculates from user-entered terms.
- `/forecasttrack ID`, `/forecaststop ID`, `/forecasttracks`, `/accuracy`, `/backtest REF 7` — opt-in renewal after completed or expired prior record. Historical diagnostic uses non-overlapping simulated origin/target windows over up to 100 closes; no trading performance claim. A stop may not cancel already in-flight work.
- `/follow topic`, `/follows`, `/unfollow topic` — prioritize new keyword matches; earlier matched headlines are heuristic context, not confirmation of same event. Recent confirmed headline hashes suppress repeats; general coverage remains.
- `/broker groww`, `/comparefees 1000 5 0.5 0 20 0 1` — user-entered buy-cost scenarios, no broker account access. `/status` checks stored state without provider requests.

All examples are illustrative inputs. Existing briefings continue to send before optional forecast/alert/filing work. Optional maintenance has a best-effort time cap and one eligible item of each kind per scheduled run; alerts, renewal and marks may be delayed by quotas or scheduler timing. No need to keep a laptop running. Cloudflare Free Worker CPU is limited (https://developers.cloudflare.com/workers/platform/limits/); request caps are conservative but actual CPU/credits must be monitored. No paid product added.

### Recovery
D1 production databases have automatic Time Travel at no extra cost with seven-day retention on Workers Free (https://developers.cloudflare.com/d1/reference/time-travel/). Check actual database version and retention via `npx --yes wrangler@4 d1 info finyups`. Do not run a restore casually: restoring changes all database state, including dashboard sessions, and is a separate operator decision. For a longer private backup use the owner JSON export or manually export with Wrangler to your local secure location; never commit a database or export to GitHub. Independent long-term scheduled offsite backup is not configured.

### Verification
`node --test cloudflare/worker.test.mjs` and `python -m unittest discover -s tests -q` exercise the migration, private access, forecast and alert logic, data checks and security controls with fixtures. CI also runs browser smoke checks including a synthetic HTTPS hosted dashboard with a temporary test certificate. For real deployment, test /help, /status, /dashboard and a paper command, then trigger the daily GitHub workflow manually once. Confirm no duplicated primary news or private data in logs.
