"""Stateless general briefings for a short-lived scheduled runner.

No polling or database uploads. The authenticated Worker can check stored forecast outcomes.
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
from briefing_bridge import Bridge, BridgeError, BridgeConfigError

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

def briefing(news, market, label, now, watches=()):
    articles, failed = news.collect()
    selected = rank(articles, now.astimezone(dt.timezone.utc), market,
                    watch=watches, hours=168 if label == "weekly" else 48)
    message = render(selected, failed, now, market, label, len(news.sources), watches)
    return message, len(news.sources)-len(failed), len(news.sources)

def deliver(news, telegram, chats, market, label, now, bridge=None, evaluate=False):
    # Validate all recipients before sending. Never poll or consume bot updates.
    if not bridge:
        for chat in sorted(chats):
            if telegram.call("getChat", chat_id=chat).get("type") != "private":
                raise RuntimeError("Recipient is not a verified private chat.")
    preferences = bridge.profiles(chats) if bridge else {}
    # Same fetched snapshot for each profile; News caches the public feed collection.
    failed = skipped = cache_failed = healthy = 0
    total = len(news.sources)
    for chat in sorted(chats):
        pref = preferences.get(chat, {})
        message, healthy, total = briefing(news, pref.get("market") or market, label, now, pref.get("watches", ()))
        if bridge:
            try:
                bridge.snapshot(chat, message)
            except BridgeError as exc:
                print(str(exc))
                cache_failed += 1
            except Exception:
                cache_failed += 1
        if pref.get("paused"):
            skipped += 1
            continue
        try:
            if bridge:
                if not bridge.notify(chat,message):
                    skipped += 1
            else:
                telegram.send(chat,message)
        except BridgeError as exc:
            print(str(exc))
            failed += 1
        except Exception:
            failed += 1
        if bridge and evaluate:
            try:
                state = bridge.evaluate(chat)
                print(f"Forecast evaluation: {state}.")
            except BridgeError as exc:
                print(str(exc))  # Briefing delivery remains independent of evaluation.
            except Exception:
                print("Forecast evaluation unavailable.")
    print(f"Feeds responding: {healthy}/{total}. Private deliveries: {len(chats)-failed-skipped}/{len(chats)}. Paused: {skipped}. Cache failures: {cache_failed}.")
    return 1 if failed or cache_failed or not healthy else 0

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
        return deliver(news, Telegram(token), chats, market, label, now, Bridge.from_env(os.environ), evaluate=True)
    except (BridgeError, BridgeConfigError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        # Never expose tokens, chat IDs, upstream payloads or headline text to CI logs.
        print(f"Briefing could not complete ({type(exc).__name__}). Check secrets, market focus and provider connectivity.",
              file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
