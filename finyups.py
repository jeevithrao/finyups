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

def rank(articles, now, market="global", watch=(), seen=(), hours=48, query=None, limit=5):
    seen = set(seen)
    unique = {}
    for article in articles:
        age = (now - article.published).total_seconds() / 3600
        if age < -0.25 or age > hours or article.key in seen:
            continue
        title = normalize(article.title)
        if query and normalize(query) not in title:
            continue
        score = article.weight + 4 * max(0, 1 - age / hours)
        score += min(4, sum(k in title for k in KEYWORDS))
        if market != "global" and market == article.market:
            score += 4
        score += min(6, sum(3 for w in watch if normalize(w) and normalize(w) in title))
        old = unique.get(article.key)
        if old is None or score > old[0]:
            unique[article.key] = (score, article)
    ordered = sorted(unique.values(), key=lambda pair: (-pair[0], -pair[1].published.timestamp(), pair[1].key))
    # Preserve a general headline even where a watchlist dominates.
    selected = [a for _, a in ordered[:limit]]
    if query is None and watch and selected and all(any(normalize(w) in normalize(a.title) for w in watch) for a in selected):
        general = next((a for _, a in ordered if not any(normalize(w) in normalize(a.title) for w in watch)), None)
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

def render(articles, failed, now, market, label, source_count, watch=()):
    headings = {"morning":"Morning briefing", "evening":"Evening briefing", "weekly":"Weekly review", "manual":"Market briefing", "search":"News search"}
    lines = [f"FinYups | {headings[label]}", f"{now:%Y-%m-%d %H:%M %Z} · Focus: {market.upper()}",
             "General market news" + (" + watchlist focus" if watch else " (no portfolio required)"), ""]
    if not articles:
        lines.append("No verified new matching headlines in the selected time window. No stale prices or invented updates.")
    for index, a in enumerate(articles, 1):
        local = a.published.astimezone(now.tzinfo)
        lines.extend([f"{index}. {a.title}", f"{a.source} · {a.market.upper()} · {local:%d %b %H:%M %Z}", a.url, ""])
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

HELP = """FinYups — financial news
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
/bond <price face coupon% years frequency> — yield calculator
/budget [INR] — inspect or set monthly scenario budget
/dividends <listing> — distribution history and reported yield
/incomeplan <yield% years reinvest|cash> — income scenario
/target <monthly_income_INR yield%> — required capital
/fees <broker principal_INR FX markup% funding_INR> — modeled cost
/afford <listing broker FX markup% funding_INR> — budget fit
/screen <listing, listing> — income candidate comparison
/discover — configured sample universe
/settings — show preferences
/pause — pause scheduled updates
/resume — resume scheduled updates
Updates: 08:00, 18:00 daily; Sunday weekly at 19:00 (configured timezone).
Research uses configured market/SEC providers; portfolios are not yet available."""

def make_brief(store, news, chat, now, label="manual", query=None, slot=None):
    user = store.user(chat)
    articles, failed = news.collect()
    watches = store.watches(chat)
    hours = 168 if label == "weekly" else 48
    selected = rank(articles, now.astimezone(UTC), user["market"], watches,
                    store.seen(chat, now.astimezone(UTC)) if slot and label != "weekly" else (),
                    hours, query)
    return render(selected, failed, now, user["market"], label, len(news.sources), watches), selected

def handle(store, news, chat, message, now, research=None, income=None):
    command, _, arg = message.strip().partition(" ")
    command = command.split("@")[0].lower()
    arg = arg.strip()
    if command in ("/start", "/help"):
        store.pause(chat, False) if command == "/start" else None
        return HELP
    if command == "/brief":
        return make_brief(store, news, chat, now)[0]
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
        return make_brief(store, news, chat, now, "search", arg)[0]
    if command in ("/search", "/research", "/compare", "/compareinr", "/filings", "/bond"):
        try:
            return (research or Research()).handle(command[1:], arg, store.user(chat)["market"], now)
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
    if command in ("/pause", "/resume"):
        store.pause(chat, command == "/pause")
        return "Scheduled updates " + ("paused." if command == "/pause" else "enabled.")
    if command == "/settings":
        u = store.user(chat)
        return f"Focus: {u['market']}\nScheduled updates: {'paused' if u['paused'] else 'enabled'}\nTimezone: {now.tzinfo}\nMonthly scenario budget: INR {store.budget(chat):,}\nWatchlist: {', '.join(store.watches(chat)) or 'empty'}"
    return HELP

def run(store, news, telegram, chats, zone):
    for chat in chats:
        store.register(chat, os.getenv("FINYUPS_MARKET", "global"))
    offset = store.offset()
    research = Research()
    income = Income(research)
    while True:
        now = dt.datetime.now(zone)
        for slot, label in due_slots(now):
            for chat in chats:
                if store.user(chat)["paused"] or store.delivered(chat, slot):
                    continue
                try:
                    text, selected = make_brief(store, news, chat, now, label, slot=slot)
                    telegram.send(chat, text)
                    store.record(chat, slot, selected, now.astimezone(UTC))
                except Exception:
                    LOG.warning("Scheduled delivery failed; will retry.")
        try:
            updates = telegram.call("getUpdates", offset=offset, timeout=20, allowed_updates=["message"])
            for update in updates:
                message = update.get("message", {})
                chat = message.get("chat", {}).get("id")
                if chat in chats and message.get("chat", {}).get("type") == "private" and isinstance(message.get("text"), str):
                    try:
                        reply = handle(store, news, chat, message["text"], dt.datetime.now(zone), research, income)
                    except ValueError as error:
                        reply = str(error)
                    telegram.send(chat, reply)
                offset = update["update_id"] + 1
                store.save_offset(offset)
        except RuntimeError:
            LOG.warning("Telegram unavailable; retrying in 15 seconds.")
            time.sleep(15)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "preview", "search", "research", "compare", "compareinr", "filings", "bond", *INCOME_COMMANDS), nargs="?", default="preview")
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
