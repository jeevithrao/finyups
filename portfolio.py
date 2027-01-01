"""Private manual and paper ledgers, source-backed snapshots, and opt-in monitoring."""
from __future__ import annotations
import datetime as dt
import json
import math
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from research import Research, ResearchError, UTC, TD_DOCS, prior, supported_prices

BOOKS=("real","paper")
COMMANDS=("buy","sell","fund","withdraw","received","portfolio","transactions","undo","journal","journals","alert","alerts","unalert","follow","unfollow","follows","followups")
ZERO=Decimal("0")

def decimal(raw,label,minimum=ZERO,maximum=Decimal("1000000000000")):
    try:
        result=Decimal(str(raw))
    except (ValueError,InvalidOperation,TypeError):
        raise ResearchError(f"Invalid {label}.") from None
    if not result.is_finite() or result<minimum or result>maximum or result.as_tuple().exponent < -10:
        raise ResearchError(f"{label} outside supported range or precision (up to 10 decimal places).")
    return result

def money(n):
    return f"INR {n:,.2f}"

def qtyfmt(n):
    text=format(n,"f")
    return text.rstrip("0").rstrip(".") if "." in text else text

def ratio(n,d):
    return f"{n/d*100:+.2f}%" if d>0 else "N/A"

def ref_value(raw):
    ref=raw.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.^/_-]{1,25}@[A-Z0-9._ -]{2,25}",ref):
        raise ResearchError("Use an exact TICKER@MIC or TICKER@EXCHANGE reference from /search.")
    return ref

def currency_value(raw):
    c=raw.upper()
    if not re.fullmatch(r"[A-Z]{3}",c):
        raise ResearchError("Currency must be a three-letter code.")
    return c

def id_value(raw):
    if not raw.isdigit() or len(raw)>18 or int(raw)<=0:
        raise ResearchError("Invalid entry ID.")
    return int(raw)

def book_value(raw):
    value=raw.lower()
    if value not in BOOKS: raise ResearchError("Book must be real or paper.")
    return value

def date_value(raw,now):
    try:
        value=dt.date.fromisoformat(raw) if raw else now.date()
    except ValueError:
        raise ResearchError("Date must be YYYY-MM-DD.") from None
    if value>now.date() or value<dt.date(1900,1,1):
        raise ResearchError("Date must not be in the future or before 1900.")
    return value

def words(text):
    return re.findall(r"\w+",text.casefold())

def term_value(text):
    value=" ".join(words(text))[:80]
    if not value: raise ResearchError("Enter a company or topic.")
    return value

def matches(text,term):
    phrase=" ".join(words(term))
    return bool(phrase and f" {phrase} " in f" {' '.join(words(text))} ")

def init_tracking(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS ledger_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL, book TEXT NOT NULL,
        action TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '', currency TEXT NOT NULL DEFAULT '',
        quantity TEXT NOT NULL DEFAULT '0', price TEXT NOT NULL DEFAULT '0',
        fx TEXT NOT NULL DEFAULT '1', fees TEXT NOT NULL DEFAULT '0',
        amount TEXT NOT NULL DEFAULT '0', trade_date TEXT NOT NULL,
        created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS ledger_owner ON ledger_entries(chat,book,id);
    CREATE TABLE IF NOT EXISTS investment_journal(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL, book TEXT NOT NULL,
        ref TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS price_alerts(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL, ref TEXT NOT NULL,
        currency TEXT NOT NULL, direction TEXT NOT NULL, threshold TEXT NOT NULL,
        created_date TEXT NOT NULL, fired_date TEXT);
    CREATE TABLE IF NOT EXISTS alert_checks(chat INTEGER NOT NULL, alert_id INTEGER NOT NULL, checked_at TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(chat,alert_id));
    CREATE TABLE IF NOT EXISTS followed_topics(chat INTEGER NOT NULL, term TEXT NOT NULL, PRIMARY KEY(chat,term));
    CREATE TABLE IF NOT EXISTS story_archive(
        chat INTEGER NOT NULL, article TEXT NOT NULL, title TEXT NOT NULL,
        url TEXT NOT NULL, published TEXT NOT NULL, PRIMARY KEY(chat,article));
    CREATE TABLE IF NOT EXISTS topic_deliveries(
        chat INTEGER NOT NULL, article TEXT NOT NULL, local_date TEXT NOT NULL, PRIMARY KEY(chat,article));
    """)

@dataclass
class Lot:
    quantity: Decimal
    basis: Decimal

@dataclass
class Position:
    ref: str
    currency: str
    lots: list=field(default_factory=list)
    @property
    def quantity(self):
        return sum((lot.quantity for lot in self.lots),ZERO)
    @property
    def basis(self):
        return sum((lot.basis for lot in self.lots),ZERO)

@dataclass
class Ledger:
    positions: dict=field(default_factory=dict)
    cash: Decimal=ZERO
    contributed: Decimal=ZERO
    realised: Decimal=ZERO
    disposed_basis: Decimal=ZERO
    dividends: Decimal=ZERO

def replay(rows,book):
    state=Ledger()
    for row in rows:
        action=row["action"]
        amount=Decimal(row["amount"])
        ref=row["ref"]
        if action in ("fund","withdraw"):
            if book!="paper": raise ResearchError("Funding entries apply to paper only.")
            signed=amount if action=="fund" else -amount
            state.cash+=signed; state.contributed+=signed
        elif action=="received":
            if ref not in state.positions: raise ResearchError("Record a buy for this listing before registering received income.")
            state.dividends+=amount
            if book=="paper": state.cash+=amount
        elif action in ("buy","sell"):
            quantity=Decimal(row["quantity"])
            gross=quantity*Decimal(row["price"])*Decimal(row["fx"])
            fees=Decimal(row["fees"])
            currency=row["currency"]
            if ref not in state.positions:
                if action=="sell": raise ResearchError("Cannot sell a listing with no recorded holding.")
                state.positions[ref]=Position(ref,currency)
            position=state.positions[ref]
            if position.currency!=currency:
                raise ResearchError("Currency differs from an earlier entry for this listing.")
            if action=="buy":
                total=gross+fees
                position.lots.append(Lot(quantity,total))
                if book=="paper": state.cash-=total
            else:
                if quantity>position.quantity: raise ResearchError("Sale exceeds recorded quantity; short selling is not supported.")
                if gross<fees: raise ResearchError("Sale fees exceed gross proceeds.")
                remaining=quantity; basis=ZERO
                while remaining>0:
                    lot=position.lots[0]; taken=min(lot.quantity,remaining)
                    allocated=lot.basis if taken==lot.quantity else lot.basis*taken/lot.quantity
                    lot.quantity-=taken; lot.basis-=allocated; remaining-=taken; basis+=allocated
                    if lot.quantity==0: position.lots.pop(0)
                state.disposed_basis+=basis
                state.realised+=gross-fees-basis
                if book=="paper": state.cash+=gross-fees
        else:
            raise ResearchError("Unsupported ledger action.")
        if book=="paper" and state.cash<0:
            raise ResearchError("Insufficient paper cash. Use /fund paper AMOUNT to add simulated funds.")
    return state

@dataclass(frozen=True)
class Quote:
    ref: str
    currency: str
    price: Decimal
    fx: Decimal|None
    day: dt.date
    fx_day: dt.date|None

class Tracker:
    def __init__(self,db,research=None):
        self.db=db; self.research=research or Research(); self.provider=self.research.provider
        self.quotes={}
    def rows(self,chat,book):
        return self.db.execute("SELECT * FROM ledger_entries WHERE chat=? AND book=? ORDER BY trade_date,id",(chat,book)).fetchall()
    def ledger(self,chat,book):
        return replay(self.rows(chat,book),book)
    def record(self,chat,book,action,now,day,ref="",currency="",quantity=ZERO,price=ZERO,fx=Decimal("1"),fees=ZERO,amount=ZERO):
        book=book_value(book)
        # Validate by replay before committing. Single bot writer; rollback on invalid transaction.
        with self.db:
            count=self.db.execute("SELECT count(*) FROM ledger_entries WHERE chat=? AND book=?",(chat,book)).fetchone()[0]
            if count>=2000: raise ResearchError("Ledger limit reached (2,000 entries per book).")
            rows=self.rows(chat,book)
            if rows and day.isoformat()<rows[-1]["trade_date"]:
                raise ResearchError("Entries must be chronological within each book. Undo the last entry to correct an input.")
            cur=self.db.execute("""INSERT INTO ledger_entries(chat,book,action,ref,currency,quantity,price,fx,fees,amount,trade_date,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(chat,book,action,ref,currency,str(quantity),str(price),str(fx),str(fees),str(amount),day.isoformat(),now.astimezone(UTC).isoformat()))
            self.ledger(chat,book)
            return cur.lastrowid
    def undo(self,chat,book,id):
        with self.db:
            row=self.db.execute("SELECT id FROM ledger_entries WHERE chat=? AND book=? ORDER BY id DESC LIMIT 1",(chat,book)).fetchone()
            if not row or row[0]!=id:
                raise ResearchError("Only your latest entry in this book can be undone. Use /transactions to confirm its ID.")
            self.db.execute("DELETE FROM ledger_entries WHERE chat=? AND book=? AND id=?",(chat,book,id))
            self.ledger(chat,book)
    def holdings(self,chat,book="real"):
        return [p for p in self.ledger(chat,book).positions.values() if p.quantity>0]
    def quote(self,ref,currency,now,with_fx=True):
        key=(ref,currency,with_fx)
        entry=self.quotes.get(key)
        if entry and time.monotonic()-entry[0]<900: return entry[1]
        # Avoid potentially incomplete same-day exchange bars.
        end=(now.astimezone(UTC)-dt.timedelta(hours=12)).date()-dt.timedelta(days=1)
        asset=self.provider.resolve(ref)
        if asset.currency!=currency: raise ResearchError("Recorded currency does not match the provider listing.")
        if not supported_prices(asset): raise ResearchError("No validated price adapter for this asset type.")
        series=self.provider.history(asset,end,years=1)
        day,p=series.points[-1]
        if (end-day).days>7: raise ResearchError("Latest daily close is stale.")
        fx=Decimal("1") if currency=="INR" else None
        fx_day=day if fx is not None else None
        if with_fx and currency!="INR":
            try:
                fx_series=self.provider.fx(currency,end)
                row=prior(fx_series.points,day,max_gap=4)
                if row:
                    fx_day,rate=row; fx=Decimal(str(rate))
            except ResearchError:
                pass
        quote=Quote(ref,currency,Decimal(str(p)),fx,day,fx_day)
        if len(self.quotes)>=128: self.quotes.pop(next(iter(self.quotes)))
        self.quotes[key]=(time.monotonic(),quote)
        return quote
    def snapshot(self,chat,book,now,max_quotes=8):
        ledger=self.ledger(chat,book)
        positions=[p for p in ledger.positions.values() if p.quantity>0]
        valued=[]; missing=[]
        for i,p in enumerate(positions):
            if i>=max_quotes:
                missing.append((p,"quote limit for this report"));continue
            try:
                q=self.quote(p.ref,p.currency,now)
                if q.fx is None:
                    missing.append((p,"FX close unavailable"));continue
                value=p.quantity*q.price*q.fx
                valued.append((p,q,value))
            except ResearchError as exc:
                missing.append((p,str(exc)))
        return ledger,positions,valued,missing
    def report(self,chat,book,now,snapshot=None):
        state,positions,valued,missing=snapshot if snapshot is not None else self.snapshot(chat,book,now)
        basis=sum((p.basis for p in positions),ZERO)
        marked=sum((v for _,_,v in valued),ZERO)
        priced_basis=sum((p.basis for p,_,_ in valued),ZERO)
        lines=[f"FinYups | {book.upper()} ledger",f"Open cost basis: {money(basis)}",
               f"Realized trade P/L (FIFO): {money(state.realised)} ({ratio(state.realised,state.disposed_basis)} of disposed basis)",
               f"Net income recorded: {money(state.dividends)}"]
        if book=="paper":
            lines.extend([f"Net simulated funding: {money(state.contributed)}",f"Simulated cash: {money(state.cash)}"])
        if not positions: lines.append("No open positions.")
        for p,q,value in valued:
            lines.append(f"\n{p.ref} · {qtyfmt(p.quantity)} units\nClose {q.price} {q.currency} ({q.day}) | INR FX {q.fx} ({q.fx_day})\nBasis {money(p.basis)} · Mark {money(value)} · Unrealized {money(value-p.basis)} ({ratio(value-p.basis,p.basis)})")
        for p,reason in missing:
            lines.append(f"\n{p.ref} · {qtyfmt(p.quantity)} units | basis {money(p.basis)}\nMark unavailable: {reason[:140]}")
        if missing:
            lines.append(f"\nPartial marked value ({len(valued)}/{len(positions)}): {money(marked) if valued else 'unavailable'}")
            lines.append("Portfolio-wide P/L/NAV withheld (unpriced holdings).")
        else:
            lines.append(f"\nTotal marked value: {money(marked)} | Unrealized P/L: {money(marked-basis)} ({ratio(marked-basis,basis)})")
            lines.append(f"Combined trading P/L + recorded income: {money(marked-basis+state.realised+state.dividends)}")
            if book=="paper":
                nav=state.cash+marked
                lines.append(f"Simulated NAV: {money(nav)} | Gain/loss vs net funding: {money(nav-state.contributed)}")
        lines.append("\nManual records; no broker synchronization. Daily split-adjusted close/FX, not live quote. FIFO is for tracking, not tax reporting; corporate actions, taxes and unrecorded cashflows not applied. Percentages are simple cost-basis ratios, not TWR/XIRR. "+TD_DOCS)
        return "\n".join(lines)
    def brief_summary(self,chat,now):
        state=self.ledger(chat,"real")
        positions=[p for p in state.positions.values() if p.quantity>0]
        if not positions and not self.rows(chat,"real"): return ""
        # Keep daily brief useful even without market credentials. Mark only first two.
        _,_,valued,missing=self.snapshot(chat,"real",now,max_quotes=2)
        basis=sum((p.basis for p in positions),ZERO)
        lines=[f"\nReal portfolio snapshot: {len(positions)} open positions | basis {money(basis)} | realized trade P/L {money(state.realised)} | recorded income {money(state.dividends)}"]
        for p,q,v in valued:
            lines.append(f"{p.ref}: {money(v)} ({ratio(v-p.basis,p.basis)} vs basis; {q.day})")
        if missing: lines.append(f"Mark coverage: {len(valued)}/{len(positions)}; full valuation withheld. /portfolio real for details.")
        elif positions: lines.append(f"Total marked value: {money(sum((v for _,_,v in valued),ZERO))} (daily closes)")
        return "\n".join(lines)
    def follows(self,chat):
        return [r[0] for r in self.db.execute("SELECT term FROM followed_topics WHERE chat=? ORDER BY term",(chat,))]
    def follow(self,chat,term,remove=False):
        term=term_value(term)
        with self.db:
            if remove: self.db.execute("DELETE FROM followed_topics WHERE chat=? AND term=?",(chat,term))
            elif len(self.follows(chat))>=20: raise ResearchError("Follow up to 20 topics.")
            else: self.db.execute("INSERT OR IGNORE INTO followed_topics VALUES(?,?)",(chat,term))
    def focus(self,chat):
        # Tickers are heuristic headline matches, not verified named-entity attribution.
        symbols=[p.ref.split("@")[0] for p in self.holdings(chat,"real") if len(p.ref.split("@")[0])>=3]
        return list(dict.fromkeys(self.follows(chat)+symbols))
    def archive(self,chat,articles,now):
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO story_archive VALUES(?,?,?,?,?)",
                                [(chat,a.key,a.title,a.url,a.published.isoformat()) for a in articles])
            self.db.execute("DELETE FROM story_archive WHERE published<?",((now.astimezone(UTC)-dt.timedelta(days=30)).isoformat(),))
            self.db.execute("DELETE FROM topic_deliveries WHERE local_date<?",((now.date()-dt.timedelta(days=30)).isoformat(),))
    def related(self,chat,article):
        stop={"the","and","for","with","from","this","that","after","over","into","says","about","will","new","market","stocks","stock","india","markets","news"}
        tokens=set(words(article.title))-stop
        if len(tokens)<3: return None
        best=None
        for row in self.db.execute("SELECT * FROM story_archive WHERE chat=? AND article<>? AND published<? ORDER BY published DESC LIMIT 200",(chat,article.key,article.published.isoformat())):
            old=set(words(row["title"]))-stop
            common=len(tokens&old); union=len(tokens|old)
            score=common/union if union else 0
            if common>=3 and score>=.35 and (best is None or score>best[0]): best=(score,row)
        return best[1] if best else None
    def follow_candidates(self,chat,articles,now,seen=()):
        terms=self.follows(chat)
        if not terms: return []
        existing={r[0] for r in self.db.execute("SELECT article FROM topic_deliveries WHERE chat=?",(chat,))}
        count=self.db.execute("SELECT count(*) FROM topic_deliveries WHERE chat=? AND local_date=?",(chat,now.date().isoformat())).fetchone()[0]
        blocked=set(seen)|existing
        chosen={}
        for a in articles:
            age=now.astimezone(UTC)-a.published
            if a.key in blocked or not dt.timedelta(0)<=age<=dt.timedelta(hours=24): continue
            if any(matches(a.title,t) for t in terms): chosen[a.key]=a
        return sorted(chosen.values(),key=lambda a:a.published,reverse=True)[:max(0,3-count)]
    def mark_follow(self,chat,articles,now):
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO topic_deliveries VALUES(?,?,?)",[(chat,a.key,now.date().isoformat()) for a in articles])
        self.archive(chat,articles,now)
    def follow_text(self,chat,articles,now,title="Followed topic updates"):
        lines=[f"FinYups | {title}"]
        if not articles: lines.append("No matching recent headlines.")
        for a in articles:
            lines.extend([f"\n{a.title}",f"{a.source} · {a.published.astimezone(now.tzinfo):%d %b %H:%M %Z}",a.url])
            related=self.related(chat,a)
            if related: lines.extend(["Possibly related earlier headline: "+related["title"],related["url"]])
        lines.append("\nKeyword match and title-similarity suggestions, not verified causal connections.")
        return "\n".join(lines)
    def add_alert(self,chat,ref,currency,direction,threshold,now):
        if direction not in ("above","below"): raise ResearchError("Direction must be above or below.")
        with self.db:
            count=self.db.execute("SELECT count(*) FROM price_alerts WHERE chat=? AND fired_date IS NULL",(chat,)).fetchone()[0]
            if count>=8: raise ResearchError("Maximum eight active alerts per chat.")
            cur=self.db.execute("INSERT INTO price_alerts(chat,ref,currency,direction,threshold,created_date) VALUES(?,?,?,?,?,?)",(chat,ref,currency,direction,str(threshold),now.date().isoformat()))
            return cur.lastrowid
    def alert_rows(self,chat,active=False):
        extra=" AND fired_date IS NULL" if active else ""
        return self.db.execute("SELECT * FROM price_alerts WHERE chat=?"+extra+" ORDER BY id DESC LIMIT 30",(chat,)).fetchall()
    def check_status(self,chat,id,now,status):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO alert_checks VALUES(?,?,?,?)",(chat,id,now.astimezone(UTC).isoformat(),status[:220]))
    def due_alerts(self,chat,now):
        hits=[]
        for a in self.alert_rows(chat,True):
            try:
                q=self.quote(a["ref"],a["currency"],now,with_fx=False)
            except ResearchError as error:
                self.check_status(chat,a["id"],now,"Unavailable: "+str(error))
                continue
            if q.day.isoformat()<a["created_date"]:
                self.check_status(chat,a["id"],now,f"Waiting for a newer daily close (latest {q.day})")
                continue
            threshold=Decimal(a["threshold"])
            if (a["direction"]=="above" and q.price>=threshold) or (a["direction"]=="below" and q.price<=threshold):
                hits.append((a,q))
                self.check_status(chat,a["id"],now,f"Condition met on {q.day}; delivery pending")
            else:
                self.check_status(chat,a["id"],now,f"Condition not met on {q.day}; close {q.price} {q.currency}")
        return hits
    def mark_alerts(self,chat,hits):
        with self.db:
            self.db.executemany("UPDATE price_alerts SET fired_date=? WHERE chat=? AND id=? AND fired_date IS NULL",[(q.day.isoformat(),chat,a["id"]) for a,q in hits])
    def handle(self,chat,command,arg,now,news=None):
        parts=arg.split()
        if command in ("buy","sell"):
            if len(parts) not in (7,8):
                raise ResearchError(f"Usage: /{command} real|paper TICKER@MIC quantity local_price CURRENCY INR_per_currency fees_INR [YYYY-MM-DD]")
            book=book_value(parts[0]); ref=ref_value(parts[1]); c=currency_value(parts[4])
            quantity=decimal(parts[2],"quantity",Decimal(".0000000001"))
            price=decimal(parts[3],"local price",Decimal(".0000000001"))
            fx=decimal(parts[5],"FX",Decimal(".0000000001"))
            fees=decimal(parts[6],"fees")
            if c=="INR" and fx!=1: raise ResearchError("INR trades require FX=1.")
            if quantity*price*fx>Decimal("1000000000000000"): raise ResearchError("Trade notional exceeds supported limit.")
            day=date_value(parts[7] if len(parts)==8 else None,now)
            id=self.record(chat,book,command,now,day,ref,c,quantity,price,fx,fees)
            return f"Recorded {book} {command} #{id}: {ref}, {qtyfmt(quantity)} units, {day}. Manual/simulated record only; no order placed."
        if command in ("fund","withdraw"):
            if len(parts) not in (2,3) or parts[0].lower()!="paper": raise ResearchError(f"Usage: /{command} paper amount_INR [YYYY-MM-DD]")
            amount=decimal(parts[1],"amount",Decimal(".01"))
            day=date_value(parts[2] if len(parts)==3 else None,now)
            id=self.record(chat,"paper",command,now,day,amount=amount)
            return f"Recorded paper {command} #{id}. Simulated cash: {money(self.ledger(chat,'paper').cash)}"
        if command=="received":
            if len(parts) not in (3,4): raise ResearchError("Usage: /received real|paper TICKER@MIC net_income_INR [YYYY-MM-DD]")
            book=book_value(parts[0]); ref=ref_value(parts[1]); amount=decimal(parts[2],"net received income",Decimal(".01"))
            day=date_value(parts[3] if len(parts)==4 else None,now)
            id=self.record(chat,book,"received",now,day,ref=ref,amount=amount)
            return f"Recorded manually entered cash income #{id}: {money(amount)}. No entitlement or tax inferred."
        if command in ("portfolio","transactions"):
            book=book_value(parts[0] if parts else "real")
            if len(parts)>1: raise ResearchError(f"Usage: /{command} [real|paper]")
            if command=="portfolio": return self.report(chat,book,now)
            rows=self.rows(chat,book)[-15:]
            lines=[f"FinYups | {book} ledger (latest 15)"]
            for r in reversed(rows):
                suffix=(f"{r['ref']} {r['quantity']} × {r['price']} {r['currency']} FX {r['fx']} fees {r['fees']} INR" if r["action"] in ("buy","sell") else f"{r['ref']} {r['amount']} INR")
                lines.append(f"#{r['id']} {r['trade_date']} {r['action']} {suffix}")
            return "\n".join(lines) if rows else lines[0]+"\nNo entries."
        if command=="undo":
            if len(parts)!=2 or not parts[1].isdigit(): raise ResearchError("Usage: /undo real|paper latest_entry_ID")
            self.undo(chat,book_value(parts[0]),id_value(parts[1]))
            return "Latest ledger entry removed; accounting replayed."
        if command=="journal":
            pieces=arg.split(maxsplit=2)
            if len(pieces)!=3 or not pieces[2].strip() or len(pieces[2])>1000: raise ResearchError("Usage: /journal real|paper TICKER@MIC note (up to 1,000 characters)")
            with self.db:
                self.db.execute("INSERT INTO investment_journal(chat,book,ref,note,created_at) VALUES(?,?,?,?,?)",(chat,book_value(pieces[0]),ref_value(pieces[1]),pieces[2].strip(),now.astimezone(UTC).isoformat()))
            return "Private investment journal note saved."
        if command=="journals":
            book=book_value(parts[0] if parts else "real")
            if len(parts)>1: raise ResearchError("Usage: /journals [real|paper]")
            rows=self.db.execute("SELECT * FROM investment_journal WHERE chat=? AND book=? ORDER BY id DESC LIMIT 5",(chat,book)).fetchall()
            return "FinYups | Recent journal notes\n"+"\n\n".join(f"#{r['id']} {r['ref']} {r['created_at'][:10]}\n{r['note']}" for r in rows) if rows else "No journal notes."
        if command=="alert":
            if len(parts)!=4: raise ResearchError("Usage: /alert TICKER@MIC CURRENCY above|below daily_close_threshold")
            id=self.add_alert(chat,ref_value(parts[0]),currency_value(parts[1]),parts[2].lower(),decimal(parts[3],"threshold",Decimal(".0000000001")),now)
            return f"Price alert #{id} saved. One-shot daily-close condition; checks periodically while running, not real-time. Requires provider access."
        if command=="unalert":
            if len(parts)!=1 or not parts[0].isdigit(): raise ResearchError("Usage: /unalert ALERT_ID")
            with self.db:
                id=id_value(parts[0])
                self.db.execute("DELETE FROM price_alerts WHERE chat=? AND id=?",(chat,id))
                self.db.execute("DELETE FROM alert_checks WHERE chat=? AND alert_id=?",(chat,id))
            return "Alert removed if it belonged to this chat."
        if command=="alerts":
            rows=self.alert_rows(chat)
            lines=["FinYups | Price alerts"]
            for a in rows:
                status=f"triggered {a['fired_date']}" if a["fired_date"] else "active"
                lines.append(f"#{a['id']} {a['ref']} {a['direction']} {a['threshold']} {a['currency']} | {status}")
                if not a["fired_date"]:
                    check=self.db.execute("SELECT * FROM alert_checks WHERE chat=? AND alert_id=?",(chat,a["id"])).fetchone()
                    lines.append(f"  Last check {check['checked_at'][:16]} UTC: {check['status']}" if check else "  Not checked yet.")
            return "\n".join(lines) if rows else "No price alerts."
        if command in ("follow","unfollow"):
            self.follow(chat,arg,command=="unfollow"); return "Followed topics updated. Opt-in headline notifications capped at three per day."
        if command=="follows": return "Followed topics: "+(", ".join(self.follows(chat)) or "none")
        if command=="followups":
            if news is None: raise ResearchError("News service unavailable.")
            terms=self.follows(chat)
            if arg.strip(): terms=[term_value(arg)]
            articles,failed=news.collect()
            chosen={a.key:a for a in articles if any(matches(a.title,t) for t in terms) and dt.timedelta(0)<=now.astimezone(UTC)-a.published<=dt.timedelta(days=7)}
            ordered=sorted(chosen.values(),key=lambda a:a.published,reverse=True)[:5]
            text=self.follow_text(chat,ordered,now,"Recent follow-ups")
            if failed: text+="\nUnavailable feeds: "+", ".join(failed)
            return text
        raise ResearchError("Unknown portfolio command.")
