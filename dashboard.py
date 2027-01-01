"""Local-only FinYups browser interface; uses the Telegram bot's domain engines."""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
import secrets
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from finyups import Store, News, MARKETS, rank, handle, headline_context
from research import Research, ResearchError, UTC, supported_prices, price_report, compare_windows, convert_inr
from income import Income, COMMANDS as INCOME_COMMANDS, scenario, budget_value
from portfolio import Tracker, COMMANDS as TRACK_COMMANDS, book_value, money, qtyfmt
from forecast import Forecasts

ROOT=Path(__file__).resolve().parent
WEB=ROOT/"web"
ACTIONS=set(("market","budget","watch","unwatch","watchlist","pause","resume","brief","news","filings","bond","value","settings",*INCOME_COMMANDS,*TRACK_COMMANDS))
# Dedicated structured endpoints cover search, research and compare.
MIME={"/":"text/html; charset=utf-8","/style.css":"text/css; charset=utf-8","/app.js":"text/javascript; charset=utf-8","/motion.js":"text/javascript; charset=utf-8","/fonts/space-grotesk-regular.ttf":"font/ttf","/fonts/space-grotesk-bold.ttf":"font/ttf","/fonts/OFL.txt":"text/plain; charset=utf-8"}
FILES={path:path.lstrip("/") for path in MIME if path!="/"} | {"/":"index.html"}

def end_date(now):
    return (now.astimezone(UTC)-dt.timedelta(hours=12)).date()-dt.timedelta(days=1)

def json_number(value):
    return None if value is None else float(value)

def point_list(points):
    return [[d.isoformat(),v] for d,v in points]

class Dashboard:
    def __init__(self,db_path,chat=0,zone=None,research=None,news=None,clock=None,cloud_bridge=None,cloud_chat=None):
        self.cloud_bridge=cloud_bridge
        self.cloud_chat=cloud_chat
        self.db_path=db_path
        self.chat=chat
        self.zone=zone or ZoneInfo(os.getenv("FINYUPS_TIMEZONE","Asia/Kolkata"))
        self.clock=clock or (lambda:dt.datetime.now(self.zone))
        self.research=research or Research()
        self.income=Income(self.research)
        self.news=news or News(json.loads(Path(os.getenv("FINYUPS_SOURCES",str(ROOT/"sources.json"))).read_text(encoding="utf-8")))
        self.token=secrets.token_urlsafe(32)
        self.lock=threading.RLock()
    def state(self,store,tracker,now):
        u=store.user(self.chat)
        real=tracker.ledger(self.chat,"real"); paper=tracker.ledger(self.chat,"paper")
        return {"market":u["market"],"markets":list(MARKETS),"budget":store.budget(self.chat),"paused":bool(u["paused"]),
                "timezone":str(self.zone),"date":now.date().isoformat(),"profile":"local dashboard" if self.chat==0 else "selected Telegram profile",
                "cloud_readonly":self.cloud_bridge is not None,
                "market_data":bool(getattr(self.research.provider,"key",True)),
                "sec_data":bool(getattr(self.research.sec,"agent",False)),
                "watches":store.watches(self.chat),"follows":tracker.follows(self.chat),
                "real":{"holdings":len(tracker.holdings(self.chat,"real")),"basis":str(sum((p.basis for p in real.positions.values()),0)),"realised":str(real.realised),"income":str(real.dividends)},
                "paper":{"holdings":len(tracker.holdings(self.chat,"paper")),"cash":str(paper.cash),"contributed":str(paper.contributed)},
                "alerts":[dict(a) for a in tracker.alert_rows(self.chat) if not a["fired_date"]]}
    def news_data(self,store,tracker,now,topic=None):
        articles,failed=self.news.collect()
        focus=list(dict.fromkeys(store.watches(self.chat)+tracker.focus(self.chat)))
        chosen=rank(articles,now.astimezone(UTC),store.user(self.chat)["market"],focus,hours=48,query=topic or None,limit=8)
        rows=[]
        for a in chosen:
            old=tracker.related(self.chat,a)
            rows.append({"title":a.title,"url":a.url,"source":a.source,"market":a.market,
                         "published":a.published.astimezone(self.zone).isoformat(),"related":dict(old) if old else None,**headline_context(a,store.user(self.chat)["market"],focus)})
        return {"articles":rows,"failed":failed,"source_count":len(self.news.sources),"asof":now.isoformat(),"window_hours":48}
    def search(self,query,market):
        return {"results":[asdict(a)|{"ref":a.ref} for a in self.research.provider.search(query,market)[:15]]}
    def research_data(self,ref,market,now):
        provider=self.research.provider
        asset=provider.resolve(ref,market)
        if not supported_prices(asset):
            raise ResearchError("This type has no validated price report. Use income or bond calculator for relevant scenarios.")
        end=end_date(now)
        series=provider.history(asset,end)
        report=price_report(series,end)
        # Same research engine / method as Telegram; cache avoids extra provider calls.
        if asset.country=="United States" and "stock" in asset.kind.casefold() and getattr(self.research.sec,"agent",False):
            report=self.research.handle("research",ref,market,now)
        return {"asset":asdict(asset)|{"ref":asset.ref},"series":point_list(series.points),"report":report,
                "asof":series.points[-1][0].isoformat(),"basis":series.basis,"stale":(end-series.points[-1][0]).days>7}
    def compare_data(self,refs,market,now,inr=False,months=12,benchmark=None):
        if type(months) is not int or months not in (1,3,6,12,36,60):raise ResearchError("Choose a supported comparison period.")
        if not isinstance(refs,list) or not 2<=len(refs)<=4 or any(not isinstance(x,str) or not x.strip() or len(x)>120 for x in refs):
            raise ResearchError("Choose two to four exact listing references.")
        if benchmark is not None and (type(benchmark) is not int or not 0<=benchmark<len(refs)):
            raise ResearchError("Choose a benchmark from the included listings.")
        provider=self.research.provider; end=end_date(now)
        assets=[provider.resolve(x.strip(),market) for x in refs]
        if len({a.ref.upper() for a in assets})!=len(assets): raise ResearchError("Choose distinct listings.")
        if any(not supported_prices(a) for a in assets): raise ResearchError("Unsupported asset type for a price comparison.")
        series=[provider.history(a,end) for a in assets]
        if inr:
            fx={}
            for i,s in enumerate(series):
                if s.instrument.currency!="INR":
                    c=s.instrument.currency
                    if c not in fx: fx[c]=provider.fx(c,end)
                    series[i]=convert_inr(s,fx[c])
        start,finish,results=compare_windows(series,months=months,requested_end=end)
        output=[]
        for asset,s,m in zip(assets,series,results):
            points=[(d,v) for d,v in s.points if start<=d<=finish]
            base=points[0][1]
            output.append({"name":asset.name,"ref":asset.ref,"currency":"INR" if inr else asset.currency,
                           "points":point_list([(d,100*v/base) for d,v in points]),"metrics":m})
        if benchmark is not None:
            reference=output[benchmark]
            for item in output:
                item["excess_return"]=item["metrics"]["return"]-reference["metrics"]["return"] if item["currency"]==reference["currency"] else None
        return {"start":start.isoformat(),"end":finish.isoformat(),"inr":inr,"series":output,"benchmark":output[benchmark]["ref"] if benchmark is not None else None,
                "months":months,"basis":"Price returns, dividends and fees excluded. Indexed to 100 at the same opening date."}
    def portfolio_data(self,tracker,now,book):
        book=book_value(book)
        snap=tracker.snapshot(self.chat,book,now)
        ledger,positions,valued,missing=snap
        lookup={p.ref:(q,v) for p,q,v in valued}
        errors={p.ref:error for p,error in missing}
        rows=[]
        for p in positions:
            row={"ref":p.ref,"currency":p.currency,"quantity":qtyfmt(p.quantity),"basis":str(p.basis),"value":None,"close":None,"price_date":None,"fx_date":None,"error":errors.get(p.ref)}
            if p.ref in lookup:
                q,v=lookup[p.ref];row.update(value=str(v),close=str(q.price),price_date=str(q.day),fx_date=str(q.fx_day),pnl=str(v-p.basis))
            rows.append(row)
        total=None if missing else str(sum((v for _,_,v in valued),0))
        transactions=[dict(r) for r in reversed(tracker.rows(self.chat,book)[-15:])]
        return {"book":book,"positions":rows,"total":total,"basis":str(sum((p.basis for p in positions),0)),
                "realised":str(ledger.realised),"income":str(ledger.dividends),"cash":str(ledger.cash),"funding":str(ledger.contributed),
                "priced":len(valued),"missing":len(missing),"transactions":transactions,
                "report":tracker.report(self.chat,book,now,snapshot=snap)}
    def dispatch(self,path,payload=None):
        payload=payload or {}
        if not isinstance(payload,dict): raise ResearchError("Expected a JSON object.")
        if path=="/api/cloudsnapshot":
            if self.cloud_bridge is None or self.cloud_chat is None:
                raise ResearchError("Cloud read-only view is not connected. Restart with --cloud.")
            from briefing_bridge import BridgeError
            try:
                return self.cloud_bridge.read_cloud(self.cloud_chat,payload.get("section"))
            except BridgeError as exc:
                raise ResearchError(str(exc)) from None
        # Shared engines are serialised; SQLite connections live only within this request.
        with self.lock:
            store=Store(self.db_path)
            try:
                store.register(self.chat,os.getenv("FINYUPS_MARKET","global") if os.getenv("FINYUPS_MARKET","global") in MARKETS else "global")
                tracker=Tracker(store.db,self.research);now=self.clock()
                market=store.user(self.chat)["market"]
                if path=="/api/state": return self.state(store,tracker,now)
                if path=="/api/news": return self.news_data(store,tracker,now,str(payload.get("topic",""))[:120])
                if path=="/api/search": return self.search(str(payload.get("query","")),market)
                if path=="/api/research": return self.research_data(str(payload.get("ref","")),market,now)
                if path=="/api/compare": return self.compare_data(payload.get("refs"),market,now,payload.get("inr") is True,payload.get("months",12),payload.get("benchmark"))
                if path in ("/api/forecasts","/api/forecast","/api/evaluate","/api/forecasttrack","/api/forecaststop"):
                    engine=Forecasts(store.db,self.research.provider)
                    if path=="/api/forecast":
                        row=engine.issue(self.chat,payload.get("ref"),payload.get("horizon"),market,now)
                        return {"forecast":row,"journal":engine.overview(self.chat)}
                    if path=="/api/forecasttrack":
                        engine.track(self.chat,payload.get("id"));return engine.overview(self.chat)
                    if path=="/api/forecaststop":
                        engine.stop(self.chat,payload.get("id"));return engine.overview(self.chat)
                    if path=="/api/evaluate":return {"result":engine.advance(self.chat,now,market),"journal":engine.overview(self.chat)}
                    return engine.overview(self.chat)
                if path=="/api/portfolio": return self.portfolio_data(tracker,now,str(payload.get("book","real")))
                if path=="/api/income":
                    monthly=budget_value(payload.get("monthly",store.budget(self.chat)))
                    reinvest=payload.get("reinvest") is True
                    y=payload.get("yield",6);years=payload.get("years",5)
                    result=scenario(monthly,y,years,reinvest)
                    cash=scenario(monthly,y,years,False);compound=scenario(monthly,y,years,True)
                    timeline=[{"year":i,"cash":scenario(monthly,y,i,False)["balance"],"reinvest":scenario(monthly,y,i,True)["balance"]} for i in range(1,int(float(years))+1)]
                    return {"result":result,"cash":cash,"reinvest":compound,"timeline":timeline,"monthly":monthly,"yield":float(y),"years":int(float(years))}
                if path=="/api/action":
                    command=str(payload.get("command","")).lower().lstrip("/")
                    arg=payload.get("arg","")
                    if command not in ACTIONS or not isinstance(arg,str) or len(arg)>2500:
                        raise ResearchError("Unknown or invalid dashboard action.")
                    message="/"+command+(" "+arg if arg else "")
                    result=handle(store,self.news,self.chat,message,now,self.research,self.income,tracker)
                    return {"text":result,"state":self.state(store,tracker,now)}
                raise ResearchError("Unknown endpoint.")
            finally:
                store.db.close()

def handler_for(app):
    class Handler(BaseHTTPRequestHandler):
        server_version="FinYupsLocal/0.7"
        def log_message(self,format,*args):
            # Paths/arguments may reveal portfolio details; don't log them.
            pass
        def headers_secure(self,content_type,length,status=200):
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(length))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
        def response(self,payload,status=200):
            data=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode("utf-8")
            self.headers_secure("application/json; charset=utf-8",len(data),status)
            self.wfile.write(data)
        def allowed_hosts(self):
            port=self.server.server_port
            return {f"127.0.0.1:{port}",f"localhost:{port}"}
        def host_ok(self):
            if self.headers.get("Host","").lower() not in self.allowed_hosts():
                self.response({"error":"Local dashboard host required."},403);return False
            return True
        def authorized(self):
            origin=self.headers.get("Origin")
            token=self.headers.get("X-FinYups-Session","")
            if origin and origin not in {"http://"+h for h in self.allowed_hosts()}:
                self.response({"error":"Cross-origin request rejected."},403);return False
            if not secrets.compare_digest(token,app.token):
                self.response({"error":"Dashboard session expired. Reload the page."},403);return False
            return True
        def call_api(self,path,payload=None):
            try:
                self.response(app.dispatch(path,payload))
            except (ResearchError,ValueError) as e:
                self.response({"error":str(e)[:300]},400)
            except Exception:
                # Do not leak DB paths, tokens, or provider responses.
                self.response({"error":"Local dashboard could not complete this request. Check the configuration and try again."},500)
        def do_GET(self):
            if not self.host_ok(): return
            path=urlsplit(self.path).path
            if path in FILES:
                data=(WEB/FILES[path]).read_bytes()
                if path=="/": data=data.replace(b"__FINYUPS_SESSION__",app.token.encode("ascii"))
                self.headers_secure(MIME[path],len(data));self.wfile.write(data);return
            if path=="/api/state":
                if self.authorized(): self.call_api(path)
                return
            self.response({"error":"Not found."},404)
        def do_POST(self):
            if not self.host_ok() or not self.authorized(): return
            path=urlsplit(self.path).path
            if path not in ("/api/cloudsnapshot","/api/news","/api/search","/api/research","/api/compare","/api/portfolio","/api/income","/api/action","/api/forecasts","/api/forecast","/api/evaluate","/api/forecasttrack","/api/forecaststop"):
                self.response({"error":"Not found."},404);return
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 1<=n<=16384 or self.headers.get("Content-Type","").split(";")[0]!="application/json":
                    raise ValueError
                payload=json.loads(self.rfile.read(n))
            except (ValueError,UnicodeError):
                self.response({"error":"Invalid JSON request."},400);return
            self.call_api(path,payload)
    return Handler

def main():
    parser=argparse.ArgumentParser(description="Run FinYups private local web dashboard")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--cloud",action="store_true",help="Opt in to authenticated, read-only cloud snapshots. Prompts for bridge credentials.")
    parser.add_argument("--cloud-chat",type=int,help="Choose a chat from the configured Telegram allowlist when multiple exist.")
    args=parser.parse_args()
    if not 1024<=args.port<=65535: parser.error("Choose a port 1024–65535.")
    try:
        chat=int(os.getenv("FINYUPS_DASHBOARD_CHAT_ID","0"))
        allowed={int(s) for s in os.getenv("TELEGRAM_CHAT_IDS","").split(",") if s.strip()}
    except ValueError: parser.error("Invalid dashboard chat ID / Telegram allowlist.")
    if chat<0 or (chat and chat not in allowed):
        parser.error("Dashboard uses local profile 0 by default; a Telegram profile must be explicitly allowlisted.")
    cloud_bridge=cloud_chat=None
    if args.cloud_chat is not None and not args.cloud:
        parser.error("--cloud-chat requires --cloud.")
    if args.cloud:
        import getpass
        from setup_finyups import config,chat_ids
        from briefing_bridge import Bridge,BridgeError,BridgeConfigError
        try:
            values=config(ROOT/".env")
            recipients=chat_ids(values.get("TELEGRAM_CHAT_IDS",""))
            cloud_chat=args.cloud_chat if args.cloud_chat is not None else next(iter(recipients)) if len(recipients)==1 else None
            if cloud_chat not in recipients:
                raise ValueError("Select a configured private chat using --cloud-chat.")
            origin=os.getenv("FINYUPS_WORKER_URL","").strip() or input("Cloudflare Worker HTTPS origin: ").strip()
            secret=os.getenv("FINYUPS_BRIDGE_SECRET","").strip() or getpass.getpass("Cloudflare BRIEFING_BRIDGE_SECRET (not Telegram token): ").strip()
            cloud_bridge=Bridge(origin,secret)
            cloud_bridge.profiles(recipients)
            print("Cloud authenticated: read-only snapshots enabled.",flush=True)
        except (BridgeError,BridgeConfigError) as exc:
            parser.error(str(exc))
        except (ValueError,EOFError,OSError):
            parser.error("Cloud configuration invalid. Check local allowlist, origin and secret; use --cloud-chat for multiple chats.")
    app=Dashboard(os.getenv("FINYUPS_DATABASE","finyups.sqlite3"),chat,cloud_bridge=cloud_bridge,cloud_chat=cloud_chat)
    server=HTTPServer(("127.0.0.1",args.port),handler_for(app))
    print(f"FinYups dashboard: http://127.0.0.1:{args.port} (local only)",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=="__main__": main()
