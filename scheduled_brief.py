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
import time
from zoneinfo import ZoneInfo

from finyups import MARKETS, News, Telegram, rank, render, matches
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

INCOME_TERMS=("dividend","dividends","bond","bonds","coupon","credit rating","interest rate","rate cut","rate hike","reit","distribution")
def holding_matches(title,holdings):
    # Require the literal uppercase ticker (not a lowercase common word). This
    # is deliberately conservative; a company-name watch can capture aliases.
    matches_ref=[]
    for ref in holdings:
        ticker=ref.split("@",1)[0]
        if len(ticker)<3 or not any(c.isalpha() for c in ticker):
            continue
        if re.search(r"(?<![A-Za-z0-9])"+re.escape(ticker)+r"(?![A-Za-z0-9])",title):
            matches_ref.append(ref)
    return matches_ref

def briefing(news, market, label, now, watches=(), holdings=(), income_focus=False, *, follows=None, seen=(), detail=False):
    articles, failed = news.collect()
    utc=now.astimezone(dt.timezone.utc)
    hours=168 if label=="weekly" else 48
    follows=follows or {}
    general=rank(articles,utc,market,watch=watches,seen=seen,hours=hours)
    followed=rank([a for a in articles if any(matches(a.title,t) for t in follows)],utc,market,watch=watches,seen=seen,hours=hours,limit=1)
    holding_news=rank([a for a in articles if holding_matches(a.title,holdings)],utc,market,watch=watches,seen=seen,hours=hours,limit=2)
    income_news=rank([a for a in articles if any(matches(a.title,t) for t in INCOME_TERMS)],utc,market,watch=watches,seen=seen,hours=hours,limit=1) if income_focus else []
    # Reserve room for at least two overall market headlines, deduplicate all groups.
    selected=[]; seen=set()
    for a in followed+holding_news[:1 if followed else 2]+income_news+general:
        if a.key not in seen:
            selected.append(a);seen.add(a.key)
        if len(selected)==5:break
    holding_refs={a.key:holding_matches(a.title,holdings) for a in selected if holding_matches(a.title,holdings)}
    income_keys={a.key for a in income_news}
    topic_notes={};topic_updates=[]
    for a in selected:
        terms=[t for t in follows if matches(a.title,t)]
        if terms:
            t=terms[0];prior=follows[t]
            topic_notes[a.key]="Followed topic: "+t+(" · Earlier matched headline: "+prior if prior and prior!=a.title else "")
            if not any(x["term"]==t for x in topic_updates):topic_updates.append({"term":t,"title":a.title[:160]})
    message=render(selected,failed,now,market,label,len(news.sources),watches,
                   holding_refs=holding_refs,holding_count=len(holdings),income_keys=income_keys,income_focus=income_focus,topic_notes=topic_notes)
    base=(message,len(news.sources)-len(failed),len(news.sources))
    return (*base,[a.key for a in selected if a.title in message and a.url in message],[t for t in topic_updates if t["title"] in message]) if detail else base

def deliver(news, telegram, chats, market, label, now, bridge=None, evaluate=False, advanced=False):
    # Validate all recipients before sending. Never poll or consume bot updates.
    if not bridge:
        for chat in sorted(chats):
            if telegram.call("getChat", chat_id=chat).get("type") != "private":
                raise RuntimeError("Recipient is not a verified private chat.")
    preferences = bridge.profiles(chats) if bridge else {}
    # Same fetched snapshot for each profile; News caches the public feed collection.
    failed = skipped = cache_failed = healthy = 0
    total = len(news.sources)
    maintenance_chats=[]
    for chat in sorted(chats):
        pref = preferences.get(chat, {})
        message, healthy, total, keys, topics = briefing(news, pref.get("market") or market, label, now, pref.get("watches", ()),
                                            pref.get("holdings", ()), pref.get("income_focus", False), follows=pref.get("follows",{}), seen=pref.get("seen",()), detail=True)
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
                if not (bridge.notify(chat,message,keys,topics) if advanced else bridge.notify(chat,message)):
                    skipped += 1
            else:
                telegram.send(chat,message)
        except BridgeError as exc:
            print(str(exc))
            failed += 1
        except Exception:
            failed += 1
        if bridge and evaluate:
            maintenance_chats.append(chat)
    # Finish primary delivery to every recipient first; maintenance is best effort.
    deadline=time.monotonic()+90
    for chat in maintenance_chats:
        if time.monotonic()>deadline:break
        idle=True
        try:
            state=bridge.evaluate(chat)
            idle=state=="none"
            print(f"Forecast evaluation: {state}.")
        except BridgeError as exc:print(str(exc));idle=False
        except Exception:print("Forecast evaluation unavailable.");idle=False
        if advanced:
            for task in ("renew","alerts"):
                if time.monotonic()>deadline:break
                try:
                    result=bridge.maintenance(chat,task)
                    idle=idle and result=="none"
                    print(f"Cloud {task}: {result}.")
                except BridgeError as exc:print(str(exc));idle=False
                except Exception:print("Cloud maintenance unavailable.");idle=False
            if idle and time.monotonic()<deadline:
                try:print(f"Cloud marks: {bridge.maintenance(chat,'marks')}.")
                except BridgeError as exc:print(str(exc))
                except Exception:print("Cloud marks unavailable.")
            if time.monotonic()<deadline:
                try:process_filing(bridge,chat)
                except BridgeError as exc:print(str(exc))
                except Exception:print("Cloud filing processing unavailable.")
    print(f"Feeds responding: {healthy}/{total}. Private deliveries: {len(chats)-failed-skipped}/{len(chats)}. Paused: {skipped}. Cache failures: {cache_failed}.")
    return 1 if failed or cache_failed or not healthy else 0

def process_filing(bridge,chat):
    row=bridge.claim_filing(chat)
    if not row:return
    from research import SEC,filings_report
    agent=os.getenv("SEC_USER_AGENT","").strip()
    if not agent:
        bridge.finish_filing(chat,row,"unavailable","SEC filing report unavailable: optional SEC_USER_AGENT GitHub secret is not configured. Use official EDGAR company search: https://www.sec.gov/edgar/search/ . No reported facts inferred.")
        return
    try:
        facts=SEC(agent).annual(row["ticker"],row["venue"])
        report=filings_report(facts)
        if len(report)>3500:report=report[:3200]+"\nReport shortened. Source: "+facts["url"]
    except Exception:
        bridge.finish_filing(chat,row,"unavailable","Verified annual SEC data unavailable (network, issuer mapping or filing coverage). No reported facts inferred. https://www.sec.gov/edgar/search/")
        return
    bridge.finish_filing(chat,row,"ready",report)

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
        return deliver(news, Telegram(token), chats, market, label, now, Bridge.from_env(os.environ), evaluate=True, advanced=True)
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
