# Card-free scheduled FinYups general briefings

This is the first stage of the serverless migration. It runs short, scheduled Python tasks on standard GitHub-hosted runners, rather than a 24/7 polling process. GitHub Actions usage is free for standard hosted runners on public repositories; private repositories have included quotas on GitHub Free. Do not choose a paid runner. Check [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

## One-time setup

1. Stop any locally running **Telegram worker** with Ctrl+C, or pause its scheduled briefings. Otherwise cloud and local scheduling can send duplicate general briefings. The local dashboard in dashboard-only mode may stay open.
2. Open the repository's [Actions secrets and variables](https://github.com/jeevithrao/finyups/settings/secrets/actions). Under **Secrets**, use **New repository secret** to add:
   - `TELEGRAM_BOT_TOKEN`: existing token in your ignored local `.env`.
   - `TELEGRAM_CHAT_IDS`: existing positive private chat IDs in your ignored local `.env`.
   Read those values locally in your editor and enter them directly into GitHub. Never paste them in chat, commits, repository variables or screenshots. No Twelve Data key is needed by this news-only workflow.
3. Go to [Actions → FinYups daily briefings](https://github.com/jeevithrao/finyups/actions/workflows/briefings.yml), select **Run workflow** and branch **main**, then click **Run workflow**. The manual test sends a real general briefing to the configured private recipient(s), even when scheduling is disabled. A green run and received Telegram message confirm delivery.
4. Return to the settings page, under **Variables**, choose **New repository variable** and set `FINYUPS_SCHEDULE_ENABLED` to `true`. Optional non-secret variable `FINYUPS_MARKET` can be set to `global` (default), `india`, `us`, `uk`, `europe`, `japan`, `hongkong`, `singapore`, or `canada`.

## Schedule (India time)

| Briefing | IST | UTC |
|---|---|---|
| Morning | Daily 08:00 | 02:30 |
| Evening | Daily 18:00 | 12:30 |
| Weekly | Sunday 19:00 | 13:30 |

GitHub schedules are best effort, can be delayed or dropped, and inactive public repositories can have scheduled runs disabled after 60 days without repository activity. See [schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). Keep an eye on the Actions status. No activity spoofing or continuous polling is used. To turn off automatic delivery, set `FINYUPS_SCHEDULE_ENABLED` to `false` or disable the workflow. A deliberate manual dispatch remains possible when the variable is false. Scheduled reruns are blocked to reduce duplicates. Separate manual dispatches can resend a briefing.

## What this stage does and does not do

- Sends source-linked general headlines for the chosen market (global news still included), even when no portfolio exists.
- Reports actual feed failures and recent headline availability; never invents prices. The weekly review uses a longer freshness window.
- Does not read, upload, commit, cache or synchronize SQLite, holdings, watchlists, forecasts or personal notes. Logs include only feed and delivery counts or sanitized errors.
- Cannot accept Telegram commands, personalize by portfolio, perform recurring forecast scoring or remember previous headlines between runs. Those belong to a later cloud stage with durable private state. Two runs may select the same headline. The local application retains all existing functionality when it runs.
- Setting `FINYUPS_SCHEDULE_ENABLED` to false is how you stop this cloud schedule; local Telegram `/pause` is not connected to it.
- If a send fails, don't blindly retry the scheduled workflow: some recipients may already have received it. Check Telegram and run a manual dispatch only if needed.
- A preview without Telegram credentials can be run locally with `py -3.12 scheduled_brief.py --preview` (or `python3 scheduled_brief.py --preview`).
