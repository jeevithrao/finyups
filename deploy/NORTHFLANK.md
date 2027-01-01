# Northflank deployment — private Telegram worker

Northflank's [Sandbox pricing](https://northflank.com/pricing) advertises always-on small services, a database and an included resource allowance. The account requires a valid payment method. **Before deploying, verify that the selected service, persistent disk, and networking are all included at zero recurring charge on your actual Sandbox account.** Do not upgrade or create billable resources. If volumes are not available for free, stop; the worker refuses to start on ephemeral storage.

## 1. Prepare

- Update the local repository with `git pull --ff-only`.
- Stop the local Telegram worker (Ctrl+C); never run two long-polling workers with the same token. You may continue to use the local dashboard separately, but it will have its own local database.
- Open your ignored `.env` file privately in your editor. Reuse the configured secrets rather than generating another bot. Do not upload the file or paste secrets into chat, GitHub, build arguments or Dockerfiles.
- If you already entered portfolio, watchlist, or forecast data, make a private backup before the move. The cloud database starts empty; do not assume local and cloud state is synced. For migrating old data, use a verified SQLite backup and secure file transfer before starting the worker; pause and ask for help if needed.

## 2. Create the service

1. In [Northflank](https://app.northflank.com/), select the **Sandbox** plan.
2. Create a project called `finyups`. Select an available free region.
3. Link GitHub with access only to the FinYups repository.
4. Create a **Combined service** named `finyups-worker` from `jeevithrao/finyups`, branch `main`.
5. Build type: **Dockerfile**; file `/Dockerfile`, build context `/`. Use the default Docker command (no custom override).
6. Keep **one instance** on the smallest free compute plan. No public or private ports are needed. This image only runs the Telegram worker, not the dashboard.
7. In runtime environment variables, enter the following privately (use the actual values from your own file):

| Key | Value |
|---|---|
| TELEGRAM_BOT_TOKEN | configured token |
| TELEGRAM_CHAT_IDS | configured private numeric chat IDs |
| TWELVEDATA_API_KEY | configured key |
| FINYUPS_DATABASE | /data/finyups.sqlite3 |
| FINYUPS_TIMEZONE | Asia/Kolkata |
| FINYUPS_MARKET | global |
| FINYUPS_MONTHLY_BUDGET | 900 (or your preferred illustrative budget) |
| SEC_USER_AGENT | optional; leave unset if currently failing |

8. Under **Advanced > Persistent volume** (or the service's **Volumes** page), create a volume named `finyups-data` using **Single Read/Write** and the smallest eligible free storage size. Mount the root of the volume at **/data**. If no free persistent volume is available or the price estimate is nonzero, do not create it.
9. Confirm the total price and free allowance before creating the service. Do not override the entrypoint to bypass the persistent-mount check.
10. Create the service. If a volume can only be added after the service is created, the image will fail closed until the volume is mounted. It will not silently create a temporary database.

See Northflank's [combined service instructions](https://northflank.com/docs/v1/application/getting-started/build-and-deploy-your-code) and [persistent volume instructions](https://northflank.com/docs/v1/application/databases-and-persistence/add-a-volume).

## 3. Verify and operate

- Open service logs and wait for `FinYups worker starting with persistent SQLite storage. Dashboard disabled.`. If the image reports a missing mount or permission error, stop and inspect the volume settings, rather than disabling the guard.
- Send `/start`, `/brief`, and `/search AAPL` to the Telegram bot. Market coverage depends on your provider key and plan.
- Restart the service once after a test watch term or setting. Check that the value survives. Check logs and the usage page; free allowances and service availability may change.
- Daily schedules and forecast evaluation run automatically while the worker is healthy. This is not a guarantee of continuous uptime or forecast accuracy.
- Use only one replica. The persistent volume and a local process lock prevent same-volume duplicates. Stop the local worker and any older deployment using the same token.
- The local dashboard remains loopback-only and does not display synced cloud state; a future authenticated cloud dashboard or secure database snapshot workflow is a separate task. Do not publish port 8765.
- To make an online database snapshot in Northflank's private service shell, run `python setup_finyups.py backup --destination /data/finyups-backup.sqlite3` (choose a new filename every time). A copy on the same volume is not an off-site backup; securely export it elsewhere before deleting or replacing the volume. No secrets should be added to Git.

If the Sandbox plan cannot provide a persistent volume at zero cost, report that limitation before proceeding. We can consider a different durable database design or a free schedule-only fallback rather than losing financial history during restarts.
