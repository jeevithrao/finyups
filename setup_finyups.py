"""Private configuration, readiness checks, launch and SQLite snapshots."""
import argparse
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
import warnings
from zoneinfo import ZoneInfo

from finyups import MARKETS, News, Telegram
from income import budget_value
from research import TwelveData, SEC

ROOT = Path(__file__).resolve().parent
DEFAULTS = {
    "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_IDS": "",
    "FINYUPS_DATABASE": "finyups.sqlite3", "FINYUPS_TIMEZONE": "Asia/Kolkata",
    "FINYUPS_MARKET": "global", "FINYUPS_SOURCES": "sources.json",
    "TWELVEDATA_API_KEY": "", "SEC_USER_AGENT": "",
    "FINYUPS_MONTHLY_BUDGET": "900", "FINYUPS_UNIVERSE": "universe.json",
    "FINYUPS_DASHBOARD_CHAT_ID": "0",
}

def read_config(path):
    values = {}
    if path.exists():
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or key not in DEFAULTS or key in values:
                raise ValueError(f"Invalid or duplicate configuration key on line {number}.")
            values[key] = value.strip()
    return values

def config(path, environ=None):
    env = os.environ if environ is None else environ
    return {**DEFAULTS, **read_config(path), **{k: env[k] for k in DEFAULTS if k in env}}

def private_write(path, values):
    for value in values.values():
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Configuration values cannot contain control characters.")
    fd, temp = tempfile.mkstemp(prefix=".finyups-config-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("# Private FinYups configuration. Never commit this file.\n")
            for key in DEFAULTS:
                f.write(f"{key}={values[key]}\n")
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def chat_ids(value):
    if not value.strip():
        return set()
    parts = value.split(",")
    if any(not re.fullmatch(r"[0-9]+", x.strip()) or not 0 < int(x) < 2**52 for x in parts):
        raise ValueError("Telegram allowlist must contain positive private numeric IDs.")
    return {int(x) for x in parts}

def resolved(value):
    return (ROOT / value).resolve()

def validate(values, worker=False):
    ZoneInfo(values["FINYUPS_TIMEZONE"])
    if values["FINYUPS_MARKET"] not in MARKETS:
        raise ValueError("Unknown market preference.")
    budget_value(values["FINYUPS_MONTHLY_BUDGET"])
    chats = chat_ids(values["TELEGRAM_CHAT_IDS"])
    dashboard = int(values["FINYUPS_DASHBOARD_CHAT_ID"])
    if dashboard < 0 or dashboard and dashboard not in chats:
        raise ValueError("Dashboard profile must be zero or an allowlisted Telegram chat.")
    token = values["TELEGRAM_BOT_TOKEN"]
    if token and not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid Telegram token format.")
    if worker and not (token and chats):
        raise ValueError("Worker needs a Telegram token and a private chat. Run configure.")
    if not values["FINYUPS_DATABASE"]:
        raise ValueError("Database path cannot be empty.")
    for field in ("FINYUPS_SOURCES", "FINYUPS_UNIVERSE"):
        data = json.loads(resolved(values[field]).read_text(encoding="utf-8"))
        if field == "FINYUPS_SOURCES":
            if not isinstance(data, list) or not data or any(
                not isinstance(row, dict) or not {"name", "market", "url", "weight"} <= row.keys()
                or row["market"] not in MARKETS or not isinstance(row["url"], str)
                or not row["url"].startswith("https://") or not isinstance(row["weight"], int)
                for row in data
            ):
                raise ValueError("Invalid HTTPS news source definitions.")
        elif not isinstance(data, dict) or any(not isinstance(items, list) or
                any(not isinstance(item, str) for item in items) for items in data.values()):
            raise ValueError("Invalid research universe.")
    return chats

def private_chat(updates, challenge):
    hits = {message["chat"]["id"] for update in updates
            if isinstance((message := update.get("message")), dict)
            and message.get("text") == challenge
            and message.get("chat", {}).get("type") == "private"
            and isinstance(message["chat"].get("id"), int) and message["chat"]["id"] > 0}
    if len(hits) != 1:
        raise ValueError("No unique matching private message found. Stop other bot workers and try again.")
    return hits.pop()

def secret_prompt(label, existing):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        value = getpass.getpass(label + (" (Enter keeps existing): " if existing else " (Enter skips): "))
    return value.strip() or existing

def configure(path, values):
    print("Configure FinYups privately. Nothing is uploaded or sent to GitHub.")
    print("Open @BotFather in Telegram, use /newbot, and copy the new token here.")
    values["TELEGRAM_BOT_TOKEN"] = secret_prompt("Telegram bot token", values["TELEGRAM_BOT_TOKEN"])
    if values["TELEGRAM_BOT_TOKEN"] and not values["TELEGRAM_CHAT_IDS"]:
        if input("Discover your private chat now? Stop any other worker first [y/N]: ").lower().strip() == "y":
            bot = Telegram(values["TELEGRAM_BOT_TOKEN"])
            identity = bot.call("getMe")
            if bot.call("getWebhookInfo").get("url"):
                raise ValueError("Bot has an active webhook; do not use chat discovery with it.")
            challenge = "/start setup_" + secrets.token_hex(6)
            print(f"Open https://t.me/{identity['username']} and send exactly: {challenge}")
            input("Press Enter after sending it.")
            chat = private_chat(bot.call("getUpdates", timeout=0, allowed_updates=["message"]), challenge)
            values["TELEGRAM_CHAT_IDS"] = str(chat)
            if input("Use the same profile in dashboard and Telegram? [Y/n]: ").lower().strip() != "n":
                values["FINYUPS_DASHBOARD_CHAT_ID"] = str(chat)
        else:
            values["TELEGRAM_CHAT_IDS"] = input("Private numeric chat IDs (Enter skips): ").strip()
    print("Free market data: https://twelvedata.com/ (optional; coverage varies).")
    values["TWELVEDATA_API_KEY"] = secret_prompt("Twelve Data key", values["TWELVEDATA_API_KEY"])
    if not values["SEC_USER_AGENT"]:
        values["SEC_USER_AGENT"] = input("Optional SEC contact (your name and real email; Enter skips): ").strip()
    validate(values)
    private_write(path, values)
    print("Saved private .env. Next: python setup_finyups.py doctor --live")

def doctor(values, live=False, dashboard_only=False):
    chats = validate(values)
    db = resolved(values["FINYUPS_DATABASE"])
    if not db.parent.is_dir():
        raise ValueError("Database parent directory does not exist.")
    if db.exists():
        with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as connection:
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Database integrity check failed.")
    with tempfile.TemporaryFile(dir=db.parent):
        pass
    print("PASS: local configuration, timezone, source files and database directory.")
    ready = bool(values["TELEGRAM_BOT_TOKEN"] and chats)
    print("PASS: Telegram configured." if ready else "NOT READY: Telegram token/chat missing (dashboard still usable).")
    print("PASS: market key configured." if values["TWELVEDATA_API_KEY"] else "OPTIONAL: market key missing; instrument reports limited.")
    errors = 0 if dashboard_only or ready else 1
    if live:
        def check(label, operation):
            nonlocal errors
            try:
                operation()
                print("PASS:", label)
            except Exception:
                errors += 1
                print("FAIL:", label, "(check network, credentials or plan access).")
        if ready and not dashboard_only:
            bot = Telegram(values["TELEGRAM_BOT_TOKEN"])
            def telegram_check():
                bot.call("getMe")
                if bot.call("getWebhookInfo").get("url"):
                    raise ValueError("Existing webhook")
                for chat in chats:
                    if bot.call("getChat", chat_id=chat).get("type") != "private":
                        raise ValueError("Not private")
            check("Telegram identity, webhook and private chat", telegram_check)
        key = values["TWELVEDATA_API_KEY"]
        if key:
            provider = TwelveData(key)
            def market_check():
                data = provider.get("time_series", symbol="AAPL", mic_code="XNGS", interval="1day", outputsize=2)
                if not data.get("values"):
                    raise ValueError("No sample history")
            check("US sample daily price history (not a global entitlement check)", market_check)
        if values["SEC_USER_AGENT"]:
            check("SEC issuer mapping", lambda: SEC(values["SEC_USER_AGENT"]).cik("AAPL"))
        sources = json.loads(resolved(values["FINYUPS_SOURCES"]).read_text(encoding="utf-8"))
        _, failed = News(sources).collect()
        print(f"News feeds responding: {len(sources)-len(failed)}/{len(sources)}.")
        if len(failed) == len(sources):
            errors += 1
        elif failed:
            print("WARNING: some public feeds unavailable.")
    return 1 if errors else 0

def backup(values, destination=None):
    source = resolved(values["FINYUPS_DATABASE"])
    if not source.is_file():
        raise ValueError("Database does not exist. Start FinYups first.")
    target = Path(destination).resolve() if destination else ROOT / ".backups" / (
        "finyups-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".sqlite3")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as src, sqlite3.connect(target) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Backup integrity check failed.")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    print(f"Private database snapshot saved: {target}")
    return target

def start(values, dashboard_only=False, worker_only=False, port=8765):
    validate(values, worker=not dashboard_only)
    if not 1024 <= port <= 65535:
        raise ValueError("Invalid dashboard port.")
    env = {**os.environ, **values}
    for key in ("FINYUPS_DATABASE", "FINYUPS_SOURCES", "FINYUPS_UNIVERSE"):
        env[key] = str(resolved(values[key]))
    commands = []
    if not dashboard_only:
        commands.append(("worker", [sys.executable, "-u", "finyups.py", "run"]))
    if not worker_only:
        commands.append(("dashboard", [sys.executable, "-u", "dashboard.py", "--port", str(port)]))
    children = []
    try:
        for name, cmd in commands:
            child_env = dict(env)
            if name == "dashboard":
                child_env.pop("TELEGRAM_BOT_TOKEN", None)
            children.append((name, subprocess.Popen(cmd, cwd=ROOT, env=child_env)))
        print("Running. Ctrl+C stops this session.", flush=True)
        while True:
            for name, child in children:
                if child.poll() is not None:
                    print(f"{name} exited (code {child.returncode}); stopping session.")
                    return child.returncode or 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0
    finally:
        for _, child in children:
            if child.poll() is None:
                child.terminate()
        for _, child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / ".env")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("configure")
    check = sub.add_parser("doctor")
    check.add_argument("--live", action="store_true")
    check.add_argument("--dashboard-only", action="store_true")
    run = sub.add_parser("start")
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--dashboard-only", action="store_true")
    mode.add_argument("--worker-only", action="store_true")
    run.add_argument("--port", type=int, default=8765)
    save = sub.add_parser("backup")
    save.add_argument("--destination")
    sub.add_parser("test-message", help="Explicitly send one setup test to each allowlisted chat.")
    args = parser.parse_args()
    try:
        values = config(args.config)
        if args.command == "configure":
            configure(args.config, values)
        elif args.command == "doctor":
            return doctor(values, args.live, args.dashboard_only)
        elif args.command == "start":
            return start(values, args.dashboard_only, args.worker_only, args.port)
        elif args.command == "backup":
            backup(values, args.destination)
        else:
            chats = validate(values, worker=True)
            bot = Telegram(values["TELEGRAM_BOT_TOKEN"])
            for chat in sorted(chats):
                bot.send(chat, "FinYups setup test — your private Telegram delivery is working.")
            print("Test sent to configured chats.")
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        # Config/HTTP/OS errors can carry private data; never print raw exceptions.
        print(f"Setup could not finish ({type(exc).__name__}). Check SETUP.md and the selected configuration.", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
