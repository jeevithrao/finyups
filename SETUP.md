# FinYups: one-time setup

## 1. Get your free credentials

- Telegram: open [BotFather](https://t.me/BotFather), send `/newbot`, name the bot and choose an available username ending in `bot`. Keep its unique token private. One token per bot; do not reuse Techyups' token.
- [Twelve Data](https://twelvedata.com/): create a free Basic account and copy its API key from your dashboard. No paid upgrade is needed to try it. Coverage, rate limits, fundamentals and exchange entitlements vary; broad global price history is **not** guaranteed for free. Global news and manual calculators do not require this key.
- Optional US SEC fundamentals: use your own name and real contact email as the SEC User-Agent.
- No Groww login, payment, or brokerage API is required. Transactions are manual/paper only.

Never paste credentials into ChatGPT, GitHub issues, terminal commands, screenshots or a committed file. The setup wizard stores them in the ignored local `.env` file, not SQLite. Keep that file private.

## 2. Test on Windows first

Open PowerShell:

```powershell
git clone https://github.com/jeevithrao/finyups.git
cd finyups
py -3.12 -m pip install tzdata
py -3.12 setup_finyups.py configure
py -3.12 setup_finyups.py doctor --live
py -3.12 setup_finyups.py test-message
py -3.12 setup_finyups.py start
```

Already cloned? Run `git pull` instead. Python 3.11+ also works; choose your installed Python. The wizard asks for the token, then gives a unique message to send to your new bot to discover your **private** chat. Stop all other workers for this token before discovery; it does not delete existing updates. If the message is not found, retry discovery using a fresh bot or manually enter the verified private chat ID. Choose shared dashboard/Telegram profile to keep settings and portfolio in one database. The wizard hides credentials. Environment variables already set in the shell override the file, so remove stale overrides if troubleshooting.

Open http://127.0.0.1:8765 in the browser. In Telegram, send `/start` and `/brief` (see `/help` for commands). General updates work without a portfolio. The worker delivers scheduled briefings at 08:00 and 18:00 IST and Sunday at 19:00 IST, and periodically evaluates tracked forecasts and alerts, subject to provider availability. Ctrl+C stops both processes.

Dashboard without credentials:

```powershell
py -3.12 setup_finyups.py start --dashboard-only
```

`doctor --dashboard-only` checks local readiness without requiring Telegram. `doctor --live` performs read-only network checks (including one US sample price request, not a guarantee for all assets). `test-message` explicitly sends one test to each allowlisted Telegram chat. For regular CLI commands, use the original documented environment-variable setup; only this launcher automatically reads the simple KEY=VALUE file.

## 3. Free cloud candidate (laptop can be off)

Oracle Cloud Infrastructure [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) offers eligible small virtual machines, but regional capacity and idle-instance reclamation mean uptime is not guaranteed. Do not upgrade the account or choose billable resources to work around capacity. Verify current free limits, eligibility, networking and storage before creating anything. If unavailable, the free fallback is a machine you own that stays on and connected. No public dashboard deployment is necessary.

Create an Ubuntu Linux Always Free eligible instance in your OCI home region, using SSH key authentication and an ingress rule for SSH only from your trusted address. Do not expose the dashboard port. The steps below assume a standard Ubuntu user with sudo, Python 3.11+, and an SSH-accessible VM. They are not a claim that a VM has been provisioned.

Via SSH:

```bash
sudo apt update
sudo apt install -y python3 git tzdata
python3 --version
git clone https://github.com/jeevithrao/finyups.git "$HOME/finyups"
cd "$HOME/finyups"
python3 setup_finyups.py configure
python3 setup_finyups.py doctor --live
python3 setup_finyups.py test-message
```

For a previously configured bot, stop the laptop worker before configuring the cloud worker. For existing portfolio/settings, first stop both local processes, make a snapshot with `python setup_finyups.py backup`, then securely transfer that snapshot over SSH to the cloud configured database path (before the cloud worker starts). Do not merge or overwrite an existing cloud database; keep a backup of each. Re-enter secrets privately on the VM, never put them in Git. Use only one polling worker per token.

Enable the user service (the unit starts both worker and private dashboard; restart on failure):

```bash
mkdir -p ~/.config/systemd/user
cp deploy/finyups.service ~/.config/systemd/user/
sudo loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now finyups.service
systemctl --user status finyups.service
journalctl --user -u finyups.service -n 50 --no-pager
```

The worker now runs after logout and restarts after reboot or failure while the instance remains available. Check Telegram delivery and do not start another worker. To update the app: `systemctl --user stop finyups.service`, `python3 setup_finyups.py backup`, `git pull --ff-only`, then `systemctl --user start finyups.service`.

Access the same live cloud dashboard using an SSH tunnel from your laptop (replace VM_IP with your instance IP):

```powershell
ssh -N -L 8765:127.0.0.1:8765 ubuntu@VM_IP
```

Keep that tunnel open and visit http://127.0.0.1:8765. Closing it does not stop the worker. The dashboard has no public authentication; never reverse-proxy it publicly or open port 8765 in cloud ingress. If the repo is private, use an authorized read-only Git deploy credential rather than embedding your personal token in clone URLs.

## 4. Data and maintenance

`python3 setup_finyups.py backup` creates a separate SQLite online backup under ignored `.backups/`. Copy snapshots to a private location outside the VM periodically (they contain your financial data). To restore, stop both processes and replace the database with a verified snapshot after preserving the existing database; remove stale WAL/SHM sidecars only after clean shutdown. Never use `git add -f` on private state.

Cloud hosting and data provider quotas are independent. A free data key might not support Indian, bond, ETF or other international instrument reports. Missing/invalid provider data must remain unavailable rather than fabricated. Forecasting is experimental and does not guarantee improved future performance or returns. No trades are executed.

If the VM is reclaimed, reconnect to a replacement machine, restore a private snapshot, run setup and re-enable the service. Free hosting cannot guarantee uninterrupted execution. The application does not make cloud purchases or provision paid resources.
