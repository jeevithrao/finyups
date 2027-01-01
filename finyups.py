"""FinYups: private, source-linked financial news briefings. Python 3.11+."""
from __future__ import annotations
import argparse
import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import json
import logging
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo
from research import Research, ResearchError
from income import Income, COMMANDS as INCOME_COMMANDS, DEFAULT_BUDGET, budget_value
from portfolio import Tracker, init_tracking, COMMANDS as TRACK_COMMANDS, matches
from forecast import Forecasts, format_prediction, init_forecasts

UTC = dt.timezone.utc
MARKETS = ("global", "india", "us", "uk", "europe", "japan", "hongkong", "singapore", "canada")
KEYWORDS = ("interest rate", "inflation", "central bank", "earnings", "dividend", "bond",
            "market", "tariff", "recession", "gdp", "rate cut", "rate hike", "default")
LOG = logging.getLogger("finyups")

@dataclass(frozen=True)
class Article:
    title: str
    url: str
    source: str
    market: str
    published: dt.datetime
    weight: int

    @property
    def key(self):
        return hashlib.sha256(normalize(self.title).encode()).hexdigest()

def normalize(s):
    return " ".join(re.findall(r"\w+", s.casefold()))

def parse_date(s):
    try:
        value = email.utils.parsedate_to_datetime(s)
    except (ValueError, TypeError, OverflowError):
        try:
            value = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except (ValueError, TypeError, AttributeError):
            return None
    if value is None or value.tzinfo is None:
        return None
    return value.astimezone(UTC)

def parse_feed(data, source):
    root = ET.fromstring(data)
    result = []
    for node in root.findall(".//item") + root.findall(".//{*}entry"):
        def value(*names):
            for name in names:
                elem = node.find("{*}" + name)
                if elem is not None:
                    return "".join(elem.itertext()).strip()
            return ""
        title = html.unescape(value("title")).strip()
        url = value("link")
        if not url:
            for link in node.findall("{*}link"):
                if link.get("rel", "alternate") == "alternate":
                    url = link.get("href", "")
                    break
        published = parse_date(value("pubDate", "published", "updated", "date"))
        parsed = urllib.parse.urlparse(url)
        if title and published and parsed.scheme in ("https", "http") and parsed.hostname:
            result.append(Article(title[:260], url, source["name"], source["market"], published, int(source["weight"])))
    return result

def fetch_source(source):
    request = urllib.request.Request(source["url"], headers={"User-Agent": "FinYups/0.1 personal RSS reader"})
    with urllib.request.urlopen(request, timeout=12) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("feed exceeds size limit")
    return parse_feed(data, source)

class News:
    def __init__(self, sources):
        self.sources = sources
        self.cached = None
        self.fetched = 0

    def collect(self):
        if self.cached is not None and time.monotonic() - self.fetched < 300:
            return self.cached
        articles, failed = [], []
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            futures = {executor.submit(fetch_source, source): source for source in self.sources}
            for future in concurrent.futures.as_completed(futures):
                try:
                    articles.extend(future.result())
                except Exception:
                    failed.append(futures[future]["name"])
        self.cached = (articles, sorted(failed))
        self.fetched = time.monotonic()
        return self.cached

HEADLINE_TOPICS=(
    ("Monetary policy",("interest rate","rate cut","rate hike","central bank","repo rate","monetary policy")),
    ("Inflation & economy",("inflation","gdp","unemployment","recession","consumer price")),
    ("Company results",("earnings","quarterly results","profit","revenue","financial results")),
    ("Income & credit",("dividend","distribution","coupon","bond","default","credit rating")),
    ("Trade & regulation",("tariff","sanction","regulation","trade deal")),
)
def headline_context(article, market="global", watch=()):
    """Explain keyword/market matches without claiming bullish/bearish sentiment."""
    category=next((label for label,words in HEADLINE_TOPICS if any(matches(article.title,k) for k in words)),"General market")
    reasons=[]
    if market!="global" and article.market==market:reasons.append("Selected market")
    matching=[w[:40] for w in watch if matches(article.title,w)]
    if matching:reasons.append("Watch/portfolio terms: "+", ".join(matching[:3]))
    if not reasons:reasons.append("General market coverage")
    return {"category":category,"relevance":" · ".join(reasons)}

def rank(articles, now, market="global", watch=(), seen=(), hours=48, query=None, limit=5):
    seen = set(seen)
    unique = {}
    for article in articles:
        age = (now - article.published).total_seconds() / 3600
        if age < -0.25 or age > hours or article.key in seen:
            continue
        title = normalize(article.title)
        if query and not matches(title,query):
            continue
        score = article.weight + 4 * max(0, 1 - age / hours)
        score += min(4, sum(k in title for k in KEYWORDS))
        if market != "global" and market == article.market:
            score += 4
        score += min(6, sum(3 for w in watch if matches(title,w)))
        old = unique.get(article.key)
        if old is None or score > old[0]:
            unique[article.key] = (score, article)
    ordered = sorted(unique.values(), key=lambda pair: (-pair[0], -pair[1].published.timestamp(), pair[1].key))
    # Preserve a general headline even where a watchlist dominates.
    selected = [a for _, a in ordered[:limit]]
    if query is None and watch and selected and all(any(matches(a.title,w) for w in watch) for a in selected):
        general = next((a for _, a in ordered if not any(matches(a.title,w) for w in watch)), None)
        if general:
            selected[-1] = general
    return selected

class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users(chat INTEGER PRIMARY KEY, market TEXT NOT NULL, paused INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS budgets(chat INTEGER PRIMARY KEY, monthly INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS watches(chat INTEGER, term TEXT, PRIMARY KEY(chat,term));
        CREATE TABLE IF NOT EXISTS deliveries(chat INTEGER, slot TEXT, PRIMARY KEY(chat,slot));
        CREATE TABLE IF NOT EXISTS seen(chat INTEGER, article TEXT, sent_at TEXT, PRIMARY KEY(chat,article));
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        """)
        init_tracking(self.db)
        init_forecasts(self.db)

    def register(self, chat, market="global"):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO users(chat,market) VALUES (?,?)", (chat, market))

    def user(self, chat):
        return self.db.execute("SELECT * FROM users WHERE chat=?", (chat,)).fetchone()

    def set_market(self, chat, market):
        if market not in MARKETS:
            raise ValueError("unknown market")
        with self.db:
            self.db.execute("UPDATE users SET market=? WHERE chat=?", (market, chat))

    def budget(self, chat):
        row = self.db.execute("SELECT monthly FROM budgets WHERE chat=?", (chat,)).fetchone()
        return row[0] if row else DEFAULT_BUDGET

    def set_budget(self, chat, value):
        amount = budget_value(value)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO budgets VALUES (?,?)", (chat, amount))

    def pause(self, chat, paused):
        with self.db:
            self.db.execute("UPDATE users SET paused=? WHERE chat=?", (int(paused), chat))

    def watches(self, chat):
        return [row[0] for row in self.db.execute("SELECT term FROM watches WHERE chat=? ORDER BY term", (chat,))]

    def watch(self, chat, term, remove=False):
        term = normalize(term)[:80]
        if not term:
            raise ValueError("empty watch term")
        with self.db:
            if remove:
                self.db.execute("DELETE FROM watches WHERE chat=? AND term=?", (chat, term))
            elif len(self.watches(chat)) < 30:
                self.db.execute("INSERT OR IGNORE INTO watches VALUES (?,?)", (chat, term))
            else:
                raise ValueError("watchlist limit reached")

    def delivered(self, chat, slot):
        return self.db.execute("SELECT 1 FROM deliveries WHERE chat=? AND slot=?", (chat, slot)).fetchone() is not None

    def seen(self, chat, now):
        since = (now - dt.timedelta(days=7)).isoformat()
        return {row[0] for row in self.db.execute("SELECT article FROM seen WHERE chat=? AND sent_at>=?", (chat, since))}

    def record(self, chat, slot, articles, now):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO deliveries VALUES (?,?)", (chat, slot))
            self.db.executemany("INSERT OR REPLACE INTO seen VALUES (?,?,?)",
                                [(chat, a.key, now.isoformat()) for a in articles])
            self.db.execute("DELETE FROM seen WHERE sent_at < ?", ((now-dt.timedelta(days=14)).isoformat(),))
            self.db.execute("DELETE FROM deliveries WHERE slot < ?", ((now-dt.timedelta(days=90)).date().isoformat(),))

    def remember_articles(self, chat, articles, now):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO seen VALUES (?,?,?)",
                                [(chat,a.key,now.astimezone(UTC).isoformat()) for a in articles])

    def offset(self):
        row = self.db.execute("SELECT value FROM meta WHERE key='offset'").fetchone()
        return int(row[0]) if row else 0

    def save_offset(self, offset):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('offset',?)", (str(offset),))

def due_slots(now):
    # Local times; one slot per briefing, with a 90-minute restart grace window.
    schedule = [(8, 0, "morning"), (18, 0, "evening")]
    if now.weekday() == 6:
        schedule.append((19, 0, "weekly"))
    for hour, minute, label in schedule:
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if dt.timedelta(0) <= now - target < dt.timedelta(minutes=90):
            yield f"{now.date().isoformat()}:{label}", label

def render(articles, failed, now, market, label, source_count, watch=(), *, holding_refs=None, holding_count=0, income_keys=(), income_focus=False, topic_notes=None):
    holding_refs=holding_refs or {}
    topic_notes=topic_notes or {}
    headings = {"morning":"Morning briefing", "evening":"Evening briefing", "weekly":"Weekly review", "manual":"Market briefing", "search":"News search"}
    lines = [f"FinYups | {headings[label]}", f"{now:%Y-%m-%d %H:%M %Z} · Focus: {market.upper()}",
             "General market news" + (" + watchlist focus" if watch else " (no portfolio required)"), ""]
    if holding_count:
        lines[2]="General market news + real-holding ticker focus"
        lines.append(f"Ticker matches: {len(holding_refs)} headlines across up to {holding_count} open listings checked. Keyword matches only; /watch company names for aliases.")
    if income_focus:
        lines.append("Income topics prioritized when available (not personalized payout forecasts).")
    if not articles:
        lines.append("No verified new matching headlines in the selected time window. No stale prices or invented updates.")
    for index, a in enumerate(articles, 1):
        local = a.published.astimezone(now.tzinfo)
        context=headline_context(a,market,watch)
        relevance=context["category"]+" · "+context["relevance"]
        if a.key in holding_refs:
            relevance+=" · Holding ticker match: "+", ".join(holding_refs[a.key][:3])
        if a.key in income_keys:
            relevance+=" · Income topic"
        if a.key in topic_notes:
            relevance+=" · "+topic_notes[a.key]+" (keyword linkage only)"
        lines.extend([f"{index}. {a.title}", f"{a.source} · {a.market.upper()} · {local:%d %b %H:%M %Z}", relevance, a.url, ""])
    lines.append(f"Feeds responding: {source_count-len(failed)}/{source_count}.")
    if failed:
        lines.append("Unavailable: " + ", ".join(failed))
    lines.append("Headline-only coverage; not live prices, portfolio analysis or investment advice.")
    # Telegram limit is 4096; URL length and Unicode can vary, keep margin.
    return "\n".join(lines)[:3700]

class Telegram:
    def __init__(self, token):
        self.token = token

    def call(self, method, **params):
        try:
            request = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/{method}",
                                             data=json.dumps(params).encode(),
                                             headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=35) as response:
                payload = json.load(response)
            if not payload.get("ok"):
                raise RuntimeError("Telegram request rejected")
            return payload["result"]
        except Exception:
            # Never log the token, which appears in the request URL.
            raise RuntimeError(f"Telegram {method} failed") from None

    def send(self, chat, message):
        # Split by line to preserve complete report sections and source URLs.
        chunks, current = [], ""
        for line in message.splitlines():
            # Conservative bound for Telegram UTF-16 length even with emoji.
            for i in range(0, max(1,len(line)), 1800):
                piece = line[i:i+1800]
                if len(current)+len(piece)+1 > 1800:
                    chunks.append(current)
                    current = ""
                current += ("\n" if current else "") + piece
        if current:
            chunks.append(current)
        for chunk in chunks:
            self.call("sendMessage", chat_id=chat, text=chunk, link_preview_options={"is_disabled": True})

WELCOME = """Welcome to FinYups — your financial research and tracking assistant.
You don't need a portfolio to begin. Morning and evening general market updates are enabled, with a Sunday weekly review.
Start here:
/brief — latest market briefing
/market — choose between global and regional market focus
/search <name> — look up a listing
/budget — set a monthly scenario budget
/portfolio real — manually recorded holdings (optional)
/follow <topic> — opt into relevant headline alerts
/forecast <listing> 7 — experimental forecast with recorded outcomes
/help — all available commands
Research needs configured market-data access; general news and manual ledger entries do not. No orders are placed."""
HELP = """FinYups — financial intelligence
/brief — latest general briefing
/market [global|india|us|uk|europe|japan|hongkong|singapore|canada] — change market focus
/watch <company or topic> — prioritize a keyword
/unwatch <term> — remove keyword
/watchlist — list tracked keywords
/news <keyword> — search recent collected headlines
/search <name or ticker> — find exact listings
/research <ticker@exchange> — price history and risk
/compare <listing, listing> — same-window price comparison
/compareinr <listing, listing> — compare in INR
/filings <US ticker> — SEC annual financial facts
/forecast <listing> 7|30 — experimental price forecast
/forecasts — recorded predictions and errors
/evaluate — check due forecast outcomes and renew enabled tracks
/forecasttrack <forecast ID> — opt into recurring forecasts
/forecaststop <forecast ID> — stop recurrence
/bond <price face coupon% years frequency> — yield calculator
/value <FCFE/share growth% discount% terminal_growth% years> — illustrative equity DCF
/budget [INR] — inspect or set monthly scenario budget
/dividends <listing> — distribution history and reported yield
/incomeplan <yield% years reinvest|cash> — income scenario
/target <monthly_income_INR yield%> — required capital
/fees <broker principal_INR FX markup% funding_INR> — modeled cost
/afford <listing broker FX markup% funding_INR> — budget fit
/screen <listing, listing> — income candidate comparison
/discover — configured sample universe
/buy or /sell <real|paper listing qty price currency FX fees [date]> — manual trades
/fund or /withdraw <paper INR [date]> — simulated cash
/received <book listing net_INR [date]> — record actual/simulated income
/portfolio [real|paper] — holdings and P/L
/transactions [real|paper] — recent entries
/undo <book latest_ID> — correct last entry
/journal <book listing note> — private investment thesis
/journals [book] — recent notes
/alert <listing currency above|below threshold> — one-shot daily-close alert
/alerts, /unalert <ID> — manage alert rules
/follow <topic>, /unfollow <topic>, /follows — monitored topics
/followups [topic] — recent stories and possible earlier links
/settings — show preferences
/pause — pause scheduled updates
/resume — resume scheduled updates
Updates: 08:00, 18:00 daily; Sunday weekly at 19:00 (configured timezone).
Research and valuations depend on provider access. The real ledger is manual; paper trading is simulation only."""

def make_brief(store, news, chat, now, label="manual", query=None, slot=None, tracker=None):
    user = store.user(chat)
    articles, failed = news.collect()
    tracker = tracker or Tracker(store.db)
    watches = list(dict.fromkeys(store.watches(chat) + tracker.focus(chat)))
    hours = 168 if label == "weekly" else 48
    selected = rank(articles, now.astimezone(UTC), user["market"], watches,
                    store.seen(chat, now.astimezone(UTC)) if slot and label != "weekly" else (),
                    hours, query)
    text=render(selected, failed, now, user["market"], label, len(news.sources), watches)
    related=[]
    for a in selected:
        prior_story=tracker.related(chat,a)
        if prior_story:
            related.append(f"{a.title}\nPossibly related: {prior_story['title']}\n{prior_story['url']}")
    if related:
        text+="\n\nEarlier story connections (title similarity, unverified):\n"+"\n\n".join(related[:2])
    if label!="search":
        snapshot=tracker.brief_summary(chat,now)
        if snapshot: text+="\n"+snapshot
        counts=store.db.execute("SELECT count(*),count(actual),sum(evaluated IS NULL) FROM predictions WHERE chat=?",(chat,)).fetchone()
        if counts[0]:text+=f"\nForecast lab (experimental): {counts[1]} scored, {counts[2] or 0} pending. /forecasts to inspect actual errors."
    return text, selected

def handle(store, news, chat, message, now, research=None, income=None, tracker=None):
    command, _, arg = message.strip().partition(" ")
    command = command.split("@")[0].lower()
    arg = arg.strip()
    if command in ("/start", "/help"):
        store.pause(chat, False) if command == "/start" else None
        return WELCOME if command=="/start" else HELP
    if command == "/brief":
        return make_brief(store, news, chat, now, tracker=tracker)[0]
    if command == "/market":
        if not arg:
            return "Current focus: " + store.user(chat)["market"] + "\nAvailable: " + ", ".join(MARKETS)
        store.set_market(chat, arg.lower())
        return "Market focus: " + arg.lower() + ". Global news remains included; coverage varies by source."
    if command in ("/watch", "/unwatch"):
        store.watch(chat, arg, command == "/unwatch")
        return "Watchlist updated."
    if command == "/watchlist":
        return "Watchlist: " + (", ".join(store.watches(chat)) or "empty; general updates remain active.")
    if command == "/news":
        if not normalize(arg):
            return "Usage: /news company or topic"
        return make_brief(store, news, chat, now, "search", arg, tracker=tracker)[0]
    if command in ("/search", "/research", "/compare", "/compareinr", "/filings", "/bond", "/value"):
        try:
            return (research or Research()).handle(command[1:], arg, store.user(chat)["market"], now)
        except ResearchError as exc:
            return str(exc)
    if command in ("/forecast","/forecasts","/evaluate","/forecasttrack","/forecaststop"):
        try:
            engine=Forecasts(store.db,(research or Research()).provider)
            if command=="/forecast":
                parts=arg.split()
                if len(parts)!=2:raise ResearchError("Usage: /forecast TICKER@EXCHANGE 7|30")
                return format_prediction(engine.issue(chat,parts[0],parts[1],store.user(chat)["market"],now))
            if command in ("/forecasttrack","/forecaststop"):
                if not arg.isdigit():raise ResearchError("Enter a recorded forecast ID from /forecasts.")
                if command=="/forecasttrack":engine.track(chat,int(arg));return "Recurring forecast enabled. The worker checks completed outcomes and renews eligible forecasts."
                engine.stop(chat,int(arg));return "Recurring forecast stopped. Existing pending outcomes can still be evaluated."
            if command=="/evaluate":
                result=engine.advance(chat,now,store.user(chat)["market"])
                return (f"Checked {result['checked']} due forecasts; scored {result['scored']}, "
                        f"unavailable {result['unavailable']}, provider errors {result['provider_errors']}, renewed {result['renewed']}, renewal errors {result['renewal_errors']}. "
                        "Remaining outcomes stay pending. Use /forecasts.")
            result=engine.overview(chat)
            if not result["rows"]:return "No forecasts yet. Search a listing, then use /forecast TICKER@EXCHANGE 7."
            lines=["FinYups | Experimental forecast journal",str(result["counts"]),f"Recurring tracks: {len(result['tracks'])}/5."]
            if result["mae"] is not None:
                lines.append(f"Mean absolute error: {result['mae']:.2%}; no-change baseline: {result['baseline_mae']:.2%}. Mixed horizons; windows may overlap.")
            for row in result["rows"][:5]:
                lines.append(f"#{row['id']} {row['ref']} {row['horizon']}d • predicted {row['predicted']:+.2%} • {row['status']}"+
                             (f" • actual {row['actual']:+.2%}" if row["actual"] is not None else ""))
            return "\n".join(lines)
        except ResearchError as exc:
            return str(exc)
    if command == "/budget":
        if arg:
            try:
                store.set_budget(chat,arg)
            except ResearchError as exc:
                return str(exc)
        return f"Monthly scenario budget: INR {store.budget(chat):,}. Default INR {DEFAULT_BUDGET:,} is illustrative; change with /budget AMOUNT."
    if command[1:] in INCOME_COMMANDS and command.startswith("/"):
        try:
            return (income or Income(research)).handle(command[1:], arg, store.user(chat)["market"], now, store.budget(chat))
        except ResearchError as exc:
            return str(exc)
    if command.startswith("/") and command[1:] in TRACK_COMMANDS:
        try:
            return (tracker or Tracker(store.db,research)).handle(chat,command[1:],arg,now,news)
        except ResearchError as exc:
            return str(exc)
    if command in ("/pause", "/resume"):
        store.pause(chat, command == "/pause")
        return "Scheduled updates and alerts " + ("paused." if command == "/pause" else "enabled.")
    if command == "/settings":
        u = store.user(chat)
        return f"Focus: {u['market']}\nScheduled updates: {'paused' if u['paused'] else 'enabled'}\nTimezone: {now.tzinfo}\nMonthly scenario budget: INR {store.budget(chat):,}\nWatchlist: {', '.join(store.watches(chat)) or 'empty'}"
    return HELP

def monitor_once(store,news,telegram,tracker,chats,now,check_prices=False):
    """Best-effort opt-in checks; persist dedup and one-shot status only after send."""
    for chat in chats:
        if store.user(chat)["paused"]:
            continue
        try:
            if tracker.follows(chat):
                articles,_=news.collect()
                selected=tracker.follow_candidates(chat,articles,now,store.seen(chat,now.astimezone(UTC)))
                if selected:
                    telegram.send(chat,tracker.follow_text(chat,selected,now))
                    tracker.mark_follow(chat,selected,now)
                    store.remember_articles(chat,selected,now)
        except Exception:
            LOG.warning("Follow-up delivery failed; will retry on next scan.")
        if check_prices:
            try:
                hits=tracker.due_alerts(chat,now)
                if hits:
                    lines=["FinYups | Daily-close threshold alerts"]
                    for a,q in hits:
                        lines.append(f"#{a['id']} {q.ref}: {q.price} {q.currency} ({q.day}) met {a['direction']} {a['threshold']}.")
                    lines.append("One-shot condition on completed daily data; not an intraday execution signal.")
                    telegram.send(chat,"\n".join(lines))
                    tracker.mark_alerts(chat,hits)
            except Exception:
                LOG.warning("Price alert delivery failed; will retry on next scan.")

def process_update(store,news,telegram,chats,update,now,research=None,income=None,tracker=None):
    update_id=update["update_id"]
    if update_id<store.offset():
        return
    # At-most-once processing for financial ledger mutations: a failed response
    # must never automatically replay a recorded buy/sell. Crash before command
    # execution may lose an update; users should inspect /transactions before retrying.
    store.save_offset(update_id+1)
    message=update.get("message",{})
    chat=message.get("chat",{}).get("id")
    if chat in chats and message.get("chat",{}).get("type")=="private" and isinstance(message.get("text"),str):
        try:
            reply=handle(store,news,chat,message["text"],now,research,income,tracker)
        except ValueError as error:
            reply=str(error)
        telegram.send(chat,reply)

def run(store, news, telegram, chats, zone):
    for chat in chats:
        store.register(chat, os.getenv("FINYUPS_MARKET", "global"))
    research = Research()
    income = Income(research)
    tracker = Tracker(store.db,research)
    forecasts=Forecasts(store.db,research.provider)
    last_news_check=last_price_check=-3600.0
    while True:
        now = dt.datetime.now(zone)
        for slot, label in due_slots(now):
            for chat in chats:
                if store.user(chat)["paused"] or store.delivered(chat, slot):
                    continue
                try:
                    text, selected = make_brief(store, news, chat, now, label, slot=slot, tracker=tracker)
                    telegram.send(chat, text)
                    store.record(chat, slot, selected, now.astimezone(UTC))
                    tracker.archive(chat,selected,now)
                except Exception:
                    LOG.warning("Scheduled delivery failed; will retry.")
        tick=time.monotonic()
        if tick-last_news_check>=900:
            prices=tick-last_price_check>=3600
            monitor_once(store,news,telegram,tracker,chats,now,prices)
            last_news_check=tick
            if prices:
                last_price_check=tick
                for chat in chats:
                    if store.user(chat)["paused"]:continue
                    try:
                        forecasts.advance(chat,now,store.user(chat)["market"],limit=3)
                    except Exception:
                        LOG.warning("Forecast evaluation deferred; will retry.")
        try:
            updates = telegram.call("getUpdates", offset=store.offset(), timeout=20, allowed_updates=["message"])
            for update in updates:
                process_update(store,news,telegram,chats,update,dt.datetime.now(zone),research,income,tracker)
        except RuntimeError:
            LOG.warning("Telegram unavailable; retrying in 15 seconds.")
            time.sleep(15)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "preview", "search", "research", "compare", "compareinr", "filings", "bond", "value", *INCOME_COMMANDS), nargs="?", default="preview")
    parser.add_argument("query", nargs="*")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    zone = ZoneInfo(os.getenv("FINYUPS_TIMEZONE", "Asia/Kolkata"))
    source_file = Path(os.getenv("FINYUPS_SOURCES", str(Path(__file__).with_name("sources.json"))))
    sources = json.loads(source_file.read_text(encoding="utf-8"))
    news = News(sources)
    market = os.getenv("FINYUPS_MARKET", "global")
    if market not in MARKETS:
        parser.error("Unknown FINYUPS_MARKET")
    if args.mode not in ("preview", "run"):
        try:
            if args.mode in INCOME_COMMANDS:
                print(Income().handle(args.mode, " ".join(args.query), market, dt.datetime.now(zone),
                                      budget_value(os.getenv("FINYUPS_MONTHLY_BUDGET",str(DEFAULT_BUDGET)))))
            else:
                print(Research().handle(args.mode, " ".join(args.query), market, dt.datetime.now(zone)))
        except ResearchError as exc:
            parser.exit(2, str(exc)+"\n")
        return
    if args.mode == "preview":
        now = dt.datetime.now(zone)
        articles, failed = news.collect()
        print(render(rank(articles, now.astimezone(UTC), market), failed, now, market, "manual", len(sources)))
        return
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    try:
        chats = {int(s.strip()) for s in os.getenv("TELEGRAM_CHAT_IDS", "").split(",") if s.strip()}
    except ValueError:
        parser.error("TELEGRAM_CHAT_IDS must contain numeric IDs")
    if not token or not chats or any(chat <= 0 for chat in chats):
        parser.error("Set TELEGRAM_BOT_TOKEN and positive private TELEGRAM_CHAT_IDS")
    store = Store(os.getenv("FINYUPS_DATABASE", "finyups.sqlite3"))
    run(store, news, Telegram(token), chats, zone)

if __name__ == "__main__":
    main()
