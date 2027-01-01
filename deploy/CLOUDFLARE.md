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
