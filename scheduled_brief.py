"""Stateless general briefings for a short-lived scheduled runner.

No polling, personal data, database uploads, or forecast state are involved.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

from finyups import MARKETS, News, Telegram, rank, render
from setup_finyups import chat_ids

ROOT = Path(__file__).resolve().parent
SLOTS = {"30 2 * * *": "morning", "30 12 * * *": "evening", "30 13 * * 0": "weekly"}

def label_for(event, schedule=""):
    if event == "workflow_dispatch":
        return "manual"
    if event == "schedule" and schedule in SLOTS:
        return SLOTS[schedule]
    raise ValueError("Unknown scheduled briefing trigger.")

def settings(env):
    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise ValueError("Missing or invalid Telegram bot token.")
    chats = chat_ids(env.get("TELEGRAM_CHAT_IDS", ""))
    if not chats:
        raise ValueError("Missing private Telegram chat allowlist.")
    market = env.get("FINYUPS_MARKET", "").strip() or "global"
    if market not in MARKETS:
        raise ValueError("Invalid market focus.")
    return token, chats, market

def briefing(news, market, label, now):
    articles, failed = news.collect()
    selected = rank(articles, now.astimezone(dt.timezone.utc), market,
                    hours=168 if label == "weekly" else 48)
    message = render(selected, failed, now, market, label, len(news.sources))
    return message, len(news.sources)-len(failed), len(news.sources)

def deliver(news, telegram, chats, market, label, now):
    # Validate all recipients before sending. Never poll or consume bot updates.
    for chat in sorted(chats):
        if telegram.call("getChat", chat_id=chat).get("type") != "private":
            raise RuntimeError("Recipient is not a verified private chat.")
    message, healthy, total = briefing(news, market, label, now)
    failed = 0
    for chat in sorted(chats):
        try:
            telegram.send(chat, message)
        except Exception:
            failed += 1
    print(f"Feeds responding: {healthy}/{total}. Private deliveries: {len(chats)-failed}/{len(chats)}.")
    # If all sources fail, the message is explicitly labelled as unavailable
    # and the run fails for visibility. Do not automatically resend.
    return 1 if failed or not healthy else 0

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Print general news locally; do not send.")
    args = parser.parse_args()
    try:
        market = os.environ.get("FINYUPS_MARKET", "").strip() or "global"
        if market not in MARKETS:
            raise ValueError("Unknown market")
        sources = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
        news = News(sources)
        now = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
        if args.preview:
            text, healthy, _ = briefing(news, market, "manual", now)
            print(text)
            return 0 if healthy else 1
        label = label_for(os.getenv("GITHUB_EVENT_NAME", ""), os.getenv("FINYUPS_CRON", ""))
        token, chats, market = settings(os.environ)
        return deliver(news, Telegram(token), chats, market, label, now)
    except Exception as exc:
        # Never expose tokens, chat IDs, upstream payloads or headline text to CI logs.
        print(f"Briefing could not complete ({type(exc).__name__}). Check secrets, market focus and provider connectivity.",
              file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
