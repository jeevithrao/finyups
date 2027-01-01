"""Source-backed asset research. No broker orders, forecasts or inferred fundamentals."""
from __future__ import annotations
import bisect
import calendar
import datetime as dt
import json
import math
import os
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

UTC = dt.timezone.utc
TD_DOCS = "https://twelvedata.com/docs"
SEC_DOCS = "https://www.sec.gov/search-filings/edgar-application-programming-interfaces"
COUNTRIES = {"india": ("India",), "us": ("United States",), "uk": ("United Kingdom",),
             "europe": ("Germany", "France", "Netherlands", "Italy", "Spain", "Switzerland", "Belgium", "Sweden", "Finland", "Denmark", "Norway", "Austria", "Portugal", "Ireland"),
             "japan": ("Japan",), "hongkong": ("Hong Kong",), "singapore": ("Singapore",), "canada": ("Canada",)}

class ResearchError(ValueError):
    """User-safe error without credentials or untrusted provider messages."""

@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    exchange: str
    mic: str
    currency: str
    country: str
    kind: str

    @property
    def ref(self):
        return self.symbol + ("@" + (self.mic or self.exchange) if self.mic or self.exchange else "")

@dataclass(frozen=True)
class Series:
    instrument: Instrument
    points: tuple[tuple[dt.date, float], ...]
    # Split-adjusted by explicit provider request. Not total return.
    basis: str = "split-adjusted price"

def request_json(url, headers=None, limit=15_000_000):
    try:
        request = urllib.request.Request(url, headers=headers or {"User-Agent":"FinYups/0.2 personal research"})
        with urllib.request.urlopen(request, timeout=15) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ResearchError("Provider response exceeded the size limit.")
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ResearchError("Provider returned an unexpected response.")
        return result
    except ResearchError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ResearchError("Data provider rate limit reached. Try again later.") from None
        if exc.code in (401, 403):
            raise ResearchError("Provider denied access. Check credentials, plan or provider policy.") from None
        raise ResearchError(f"Data provider returned HTTP {exc.code}.") from None
    except (OSError, ValueError):
        raise ResearchError("Data provider unavailable or returned invalid data.") from None

def instrument_from(row):
    if not isinstance(row, dict):
        return None
    symbol = str(row.get("symbol") or "").strip()
    if not symbol:
        return None
    return Instrument(symbol, str(row.get("instrument_name") or row.get("name") or symbol)[:120],
                      str(row.get("exchange") or ""), str(row.get("mic_code") or ""),
                      str(row.get("currency") or "").upper(), str(row.get("country") or ""),
                      str(row.get("instrument_type") or row.get("type") or "Unknown"))

class TwelveData:
    def __init__(self, key, getter=request_json):
        self.key = key
        self.getter = getter
        self.cache = {}

    def get(self, endpoint, **params):
        if not self.key:
            raise ResearchError("Market data is not configured. Set TWELVEDATA_API_KEY; daily news remains available.")
        key = (endpoint, tuple(sorted(params.items())))
        entry = self.cache.get(key)
        if entry and time.monotonic() - entry[0] < (3600 if endpoint == "symbol_search" else 300):
            return entry[1]
        # Query URL contains a secret; request_json does not expose it in errors.
        url = "https://api.twelvedata.com/" + endpoint + "?" + urllib.parse.urlencode({**params, "apikey":self.key})
        payload = self.getter(url)
        if payload.get("status") == "error" or payload.get("code"):
            code = str(payload.get("code") or "")
            if code == "429":
                raise ResearchError("Market data credit limit reached. Try again later.")
            if code in ("401","403"):
                raise ResearchError("Market data access denied. Check provider key and exchange/plan permissions.")
            raise ResearchError("Market data unavailable for this request. Check asset, exchange and plan coverage.")
        if len(self.cache) >= 128:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = (time.monotonic(), payload)
        return payload

    def search(self, query, market="global"):
        query = query.strip()
        if not query or len(query) > 120:
            raise ResearchError("Enter an instrument name, ticker or supported identifier (up to 120 characters).")
        data = self.get("symbol_search", symbol=query, outputsize=50).get("data", [])
        if not isinstance(data, list):
            raise ResearchError("Market provider returned invalid search results.")
        assets, seen = [], set()
        for row in data:
            instrument = instrument_from(row)
            if instrument and instrument.ref.upper() not in seen:
                seen.add(instrument.ref.upper())
                assets.append(instrument)
        focus = COUNTRIES.get(market, ())
        return sorted(assets, key=lambda a: (a.country not in focus if focus else False))

    def resolve(self, query, market="global"):
        ticker, sep, venue = query.strip().partition("@")
        if not ticker or (sep and not venue.strip()) or "@" in venue:
            raise ResearchError("Use TICKER@EXCHANGE or TICKER@MIC, e.g. AAPL@XNGS.")
        matches = self.search(ticker, market)
        exact = [a for a in matches if a.symbol.casefold() == ticker.casefold()]
        if sep:
            exact = [a for a in exact if venue.strip().casefold() in (a.exchange.casefold(), a.mic.casefold())]
        if len(exact) == 1:
            return exact[0]
        if not exact:
            raise ResearchError("No exact listing found. Use /search with the company name or ticker first.")
        raise ResearchError("Multiple listings found. Specify one: " + ", ".join(a.ref for a in exact[:8]))

    def history(self, asset, end, years=6, fx=False):
        if not (asset.mic or asset.exchange) and not fx:
            raise ResearchError("Listing is missing an exchange identifier; cannot verify price identity.")
        params = {"symbol":asset.symbol, "interval":"1day", "end_date":end.isoformat(),
                  "start_date":months_ago(end, 12*years).isoformat(), "outputsize":5000}
        if not fx:
            params["adjust"] = "splits"
            if asset.mic:
                params["mic_code"] = asset.mic
            else:
                params["exchange"] = asset.exchange
        payload = self.get("time_series", **params)
        meta = payload.get("meta")
        if not isinstance(meta, dict) or str(meta.get("symbol","")).casefold() != asset.symbol.casefold():
            raise ResearchError("Provider did not verify the requested symbol.")
        if not fx:
            mic = str(meta.get("mic_code") or "")
            exchange = str(meta.get("exchange") or "")
            if asset.mic and mic:
                same_venue = mic.casefold() == asset.mic.casefold()
            else:
                same_venue = bool(exchange and asset.exchange and exchange.casefold() == asset.exchange.casefold())
            if not same_venue:
                raise ResearchError("Provider returned a different or unverifiable exchange.")
            currency = str(meta.get("currency") or "").upper()
            if not currency or currency != asset.currency:
                raise ResearchError("Provider returned a different or unknown trading currency.")
        points = {}
        rows = payload.get("values")
        if not isinstance(rows, list):
            raise ResearchError("Price history unavailable.")
        for row in rows:
            try:
                day = dt.date.fromisoformat(row["datetime"])
                close = float(row["close"])
                if day <= end and math.isfinite(close) and close > 0:
                    if day in points and points[day] != close:
                        raise ResearchError("Conflicting daily closes in provider response.")
                    points[day] = close
            except (KeyError, TypeError, ValueError) as exc:
                if isinstance(exc, ResearchError):
                    raise
                continue
        if len(points) < 2:
            raise ResearchError("Not enough valid historical closes for analysis.")
        return Series(asset, tuple(sorted(points.items())), "daily FX close" if fx else "split-adjusted price")

    def fx(self, currency, end):
        if not re.fullmatch("[A-Z]{3}", currency) or currency == "INR":
            raise ResearchError("Unsupported FX currency.")
        pair = currency + "/INR"
        return self.history(Instrument(pair, pair, "", "", "INR", "", "Forex"), end, fx=True)

def months_ago(date, months):
    year, month0 = divmod(date.year*12 + date.month-1-months, 12)
    month = month0 + 1
    return date.replace(year=year, month=month, day=min(date.day, calendar.monthrange(year,month)[1]))

def prior(points, target, max_gap=7):
    dates = [day for day, _ in points]
    index = bisect.bisect_right(dates, target)-1
    if index < 0 or (target-dates[index]).days > max_gap:
        return None
    return points[index]

def metrics(points):
    if len(points) < 2:
        return None
    peak = points[0][1]
    drawdown = 0.0
    returns = []
    previous = peak
    for _, close in points[1:]:
        returns.append(close/previous-1)
        peak = max(peak, close)
        drawdown = min(drawdown, close/peak-1)
        previous = close
    return {"return":points[-1][1]/points[0][1]-1,
            "drawdown":drawdown,
            "volatility":statistics.stdev(returns)*math.sqrt(252) if len(returns)>=20 else None,
            "count":len(points)}

def convert_inr(series, fx):
    if series.instrument.currency == "INR":
        return series
    if fx.instrument.symbol != series.instrument.currency + "/INR":
        raise ResearchError("FX pair does not match the asset currency.")
    days = [d for d,_ in fx.points]
    converted = []
    for day, value in series.points:
        i = bisect.bisect_right(days, day)-1
        if i >= 0 and (day-days[i]).days <= 4:
            converted.append((day,value*fx.points[i][1]))
    if len(converted) < 2 or len(converted) < .95*len(series.points):
        raise ResearchError("Insufficient historical FX coverage for INR comparison.")
    return Series(series.instrument, tuple(converted), series.basis + " converted to INR")

def select_window(series, months):
    end, _ = series.points[-1]
    start = prior(series.points, months_ago(end, months))
    if start is None:
        return None
    points = tuple((d,v) for d,v in series.points if d >= start[0])
    if len(points)<2:
        return None
    return points

def compare_windows(series_list, months=12, requested_end=None):
    if len(series_list)<2:
        raise ResearchError("Choose at least two distinct listings.")
    common = set.intersection(*(set(d for d,_ in s.points) for s in series_list))
    if not common:
        raise ResearchError("No common trading dates for a fair comparison.")
    end = max(common)
    if requested_end and (requested_end-end).days>7:
        raise ResearchError("Common price history is stale; cannot present a current comparison.")
    target = months_ago(end, months)
    possible = [d for d in common if d <= target and (target-d).days<=10]
    if not possible:
        raise ResearchError("Not enough shared history for the requested comparison period.")
    start = max(possible)
    outputs = []
    for s in series_list:
        points = tuple((d,v) for d,v in s.points if start<=d<=end)
        outputs.append(metrics(points))
    return start,end,outputs

def pct(x):
    return "N/A" if x is None else f"{x*100:+.2f}%"

def supported_prices(asset):
    kind = asset.kind.casefold()
    # A price series alone cannot describe a bond's coupon or total return.
    return any(k in kind for k in ("stock", "equity", "etf", "etn", "fund", "reit", "index", "depositary")) and "bond" not in kind

def format_search(matches):
    if not matches:
        return "No matching instruments returned by the configured provider."
    lines = ["FinYups | Instrument search", "Use the exact reference after → for /research or /compare."]
    for a in matches[:8]:
        lines.append(f"{a.name[:80]} | {a.kind[:32]} | {a.country[:30]} | {a.currency or 'unknown currency'} → {a.ref}")
    lines.append("Catalog visibility does not establish market data access or broker availability. Source: " + TD_DOCS)
    return "\n".join(lines)

def price_report(series, requested_end):
    a=series.instrument
    day, price=series.points[-1]
    lines = [f"FinYups | {a.name} ({a.ref})", f"{a.kind} · {a.country} · {a.currency}",
             f"Latest available daily close: {price:,.4f} {a.currency} ({day})",
             f"History: {series.points[0][0]} to {day} ({len(series.points)} sessions)"]
    if (requested_end-day).days>7:
        lines.append("WARNING: latest close is older than seven days relative to the requested end date.")
    lines.append("\nHistorical price returns (dividends excluded)")
    for label, months in (("1M",1),("3M",3),("6M",6),("1Y",12),("3Y",36),("5Y",60)):
        window=select_window(series,months)
        lines.append(f"{label}: {pct(metrics(window)['return'])} ({window[0][0]} → {day})" if window else f"{label}: insufficient history")
    window=select_window(series,12)
    if window:
        m=metrics(window)
        values=[v for _,v in window]
        lines.extend(["\nRisk / performance — 1Y", f"Annualized daily volatility: {pct(m['volatility'])}",
                      f"Maximum drawdown: {pct(m['drawdown'])}", f"1Y closing range: {min(values):,.4f}–{max(values):,.4f} {a.currency}"])
    else:
        lines.append("\n1Y risk metrics: insufficient history.")
    for n in (50,200):
        if len(series.points)>=n:
            lines.append(f"{n}-session simple moving average: {statistics.mean(v for _,v in series.points[-n:]):,.4f} {a.currency}")
    lines.extend(["\nSource: Twelve Data daily close, split-adjusted; exchange-local session dates.", TD_DOCS,
                  "Not total return. Fees, dividends, tax and inflation excluded. No live quote or valuation inferred."])
    return "\n".join(lines)

class SEC:
    def __init__(self, agent, getter=request_json):
        self.agent=agent
        self.getter=getter
        self.mapping=None
        self.cache={}
    def get(self,url):
        if not self.agent:
            raise ResearchError("SEC filings not configured. Set SEC_USER_AGENT to your name and real contact email.")
        return self.getter(url, headers={"User-Agent":self.agent,"Accept":"application/json"}, limit=60_000_000)
    def cik(self,ticker,venue=""):
        if self.mapping is None:
            payload=self.get("https://www.sec.gov/files/company_tickers_exchange.json")
            fields=payload.get("fields",[])
            data=payload.get("data",[])
            self.mapping=[dict(zip(fields,row)) for row in data if isinstance(row,list)]
        hits=[r for r in self.mapping if str(r.get("ticker","")).casefold()==ticker.casefold()]
        if venue:
            hits=[r for r in hits if str(r.get("exchange","")).casefold()==venue.casefold()]
        ciks={r.get("cik") for r in hits if r.get("cik") is not None}
        if len(ciks)!=1:
            raise ResearchError("SEC issuer could not be uniquely matched by ticker/exchange.")
        return str(next(iter(ciks))).zfill(10)
    def annual(self,ticker,venue=""):
        cik=self.cik(ticker,venue)
        cached=self.cache.get(cik)
        if cached and time.monotonic()-cached[0]<3600:
            return cached[1]
        url=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        report=annual_facts(self.get(url),dt.date.today())
        report["url"]=url
        if len(self.cache)>=64:
            self.cache.pop(next(iter(self.cache)))
        self.cache[cik]=(time.monotonic(),report)
        return report

FLOW_TAGS={"Revenue":("RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet"),
           "Net income":("NetIncomeLoss","ProfitLoss"),
           "Operating cash flow":("NetCashProvidedByUsedInOperatingActivities",),
           "Cash dividends paid":("PaymentsOfDividends","PaymentsOfDividendsCommonStock"),
           "Capital expenditure":("PaymentsToAcquirePropertyPlantAndEquipment",)}
STOCK_TAGS={"Assets":("Assets",),"Liabilities":("Liabilities",),"Equity":("StockholdersEquity",),
            "Cash":("CashAndCashEquivalentsAtCarryingValue",)}
def annual_facts(payload, today):
    gaap=payload.get("facts",{}).get("us-gaap",{})
    def rows(tag, flow):
        entries=gaap.get(tag,{}).get("units",{}).get("USD",[])
        result=[]
        for r in entries:
            try:
                end=dt.date.fromisoformat(r["end"]); filed=dt.date.fromisoformat(r["filed"])
                val=float(r["val"])
                if r.get("form") not in ("10-K","10-K/A") or not math.isfinite(val) or filed>today or end>filed:
                    continue
                if flow and not 330 <= (end-dt.date.fromisoformat(r["start"])).days <= 385:
                    continue
                result.append((end,filed,val))
            except (ValueError,TypeError,KeyError):
                continue
        return result
    # Use an annual income statement and never join different fiscal year ends.
    anchor=[r for name in ("Revenue","Net income","Operating cash flow") for tag in FLOW_TAGS[name] for r in rows(tag,True)]
    if not anchor:
        raise ResearchError("No comparable USD annual US-GAAP facts found in the SEC filing dataset.")
    year_end=max(r[0] for r in anchor)
    values={}
    sources={}
    dates=[]
    for flow,group in ((True,FLOW_TAGS),(False,STOCK_TAGS)):
        for name,tags in group.items():
            for tag in tags:
                candidates=[r for r in rows(tag,flow) if r[0]==year_end]
                if candidates:
                    chosen=max(candidates,key=lambda r:r[1])
                    values[name]=chosen[2]; sources[name]=tag; dates.append(chosen[1]); break
    return {"name":payload.get("entityName") or "Issuer", "period":year_end, "filed":max(dates), "values":values,"tags":sources}

def filings_report(report):
    lines=[f"FinYups | SEC annual company facts — {report['name']}",
           f"Fiscal year end: {report['period']} | Latest source filing date used: {report['filed']}", "USD (US GAAP, annual filings)"]
    values=report["values"]
    for key in (*FLOW_TAGS,*STOCK_TAGS):
        value=values.get(key)
        lines.append(f"{key}: {value:,.0f} USD" if value is not None else f"{key}: not available")
    if values.get("Revenue",0)>0 and "Net income" in values:
        lines.append("Net margin: "+pct(values["Net income"]/values["Revenue"]))
    if values.get("Assets",0)>0 and "Liabilities" in values:
        lines.append("Liabilities / assets: "+pct(values["Liabilities"]/values["Assets"]))
    lines.extend(["SEC company facts (may include restatements):",report["url"],
                  "These are reported accounting figures, not live market valuation. IFRS, quarterly TTM and broker data not included."])
    return "\n".join(lines)

def bond_math(price, face, coupon, years, frequency):
    # Full coupon periods, settlement on coupon date, fixed non-callable bond, no accrued interest.
    if not all(math.isfinite(v) for v in (price,face,coupon,years,frequency)) or price<=0 or face<=0 or not 0<=coupon<=100 or not 0<years<=50 or frequency not in (1,2,4,12):
        raise ResearchError("Invalid bond inputs. Positive price, face, years; coupon 0–100%; frequency 1, 2, 4 or 12.")
    n=round(years*frequency)
    if n<1 or abs(years*frequency-n)>1e-8:
        raise ResearchError("Years × frequency must equal a whole number of remaining coupon periods.")
    cash=face*coupon/100/frequency
    def value(r):
        try:
            discount=(1+r)**(-n)
            return (cash*n+face) if abs(r)<1e-10 else cash*(1-discount)/r+face*discount
        except (ZeroDivisionError,OverflowError):
            return math.inf
    low, high=-.95,10.0
    if value(low)<price or value(high)>price:
        raise ResearchError("Yield outside supported numerical range.")
    for _ in range(100):
        mid=(low+high)/2
        if value(mid)>price: low=mid
        else: high=mid
    return {"ytm":(low+high)/2*frequency,"current_yield":face*coupon/100/price,"annual_coupon":cash*frequency}

class Research:
    def __init__(self, provider=None, sec=None):
        self.provider=provider or TwelveData(os.getenv("TWELVEDATA_API_KEY",""))
        self.sec=sec or SEC(os.getenv("SEC_USER_AGENT",""))
    def handle(self, command, arg, market="global", now=None):
        now=now or dt.datetime.now(UTC)
        # Avoid potentially incomplete same-day bars across timezones.
        end=(now.astimezone(UTC)-dt.timedelta(hours=12)).date()-dt.timedelta(days=1)
        if command=="search":
            return format_search(self.provider.search(arg,market))
        if command=="filings":
            ticker, _, venue=arg.strip().partition("@")
            if not re.fullmatch(r"[A-Za-z0-9.\-]{1,20}",ticker):
                raise ResearchError("Usage: /filings TICKER or TICKER@SEC-EXCHANGE")
            return filings_report(self.sec.annual(ticker,venue))
        if command=="bond":
            try:
                values=[float(x) for x in arg.split()]
                if len(values)!=5: raise ValueError
            except ValueError:
                raise ResearchError("Usage: /bond price face_value annual_coupon_percent years remaining_payments_per_year") from None
            result=bond_math(*values)
            return ("FinYups | Illustrative fixed-rate bond calculator\n"+
                    f"Annual coupon: {result['annual_coupon']:,.2f}\nCurrent yield: {pct(result['current_yield'])}\nNominal annual YTM: {pct(result['ytm'])}\n"+
                    "User-input calculation only; assumes full coupon periods, timely payments, non-callable bond, no accrued interest, tax or fees. Not a current bond quote.")
        if command=="research":
            asset=self.provider.resolve(arg,market)
            if not supported_prices(asset):
                raise ResearchError("This asset class has no validated price report yet. For a bond, use /bond with verified terms.")
            series=self.provider.history(asset,end)
            report=price_report(series,end)
            if asset.country=="United States" and "stock" in asset.kind.casefold() and self.sec.agent:
                try:
                    venue="Nasdaq" if "NASDAQ" in asset.exchange.upper() else "NYSE" if asset.exchange.upper()=="NYSE" else ""
                    if venue:
                        report+="\n\n"+filings_report(self.sec.annual(asset.symbol,venue))
                except ResearchError:
                    report+="\n\nSEC fundamentals not available for verified issuer/period."
            return report
        if command in ("compare","compareinr"):
            refs=[x.strip() for x in arg.split(",") if x.strip()]
            if not 2<=len(refs)<=4:
                raise ResearchError("Compare two to four comma-separated exact listings: /compare AAPL@XNGS, MSFT@XNGS")
            assets=[self.provider.resolve(x,market) for x in refs]
            if len({a.ref.upper() for a in assets})!=len(assets):
                raise ResearchError("Choose distinct listings.")
            if any(not supported_prices(a) for a in assets):
                raise ResearchError("One or more instrument types do not support price comparisons yet.")
            series=[self.provider.history(a,end) for a in assets]
            if command=="compareinr":
                currencies={}
                for i,s in enumerate(series):
                    c=s.instrument.currency
                    if c!="INR":
                        if c not in currencies: currencies[c]=self.provider.fx(c,end)
                        series[i]=convert_inr(s,currencies[c])
            start,finish,results=compare_windows(series,requested_end=end)
            lines=["FinYups | 1Y comparison",f"Shared endpoints: {start} → {finish}",
                   "INR-converted price returns (daily FX; closes not synchronized)" if command=="compareinr" else "Local-currency price returns; NOT currency-normalized"]
            for a,m in zip(assets,results):
                lines.append(f"\n{a.ref} ({a.currency})\nReturn: {pct(m['return'])} | Volatility: {pct(m['volatility'])} | Maximum drawdown: {pct(m['drawdown'])}\nSessions: {m['count']}")
            lines.append("\nSame start/end dates; risk metrics use each listing's own valid session closes. Include benchmark ETF/index as a comparison listing. Excludes dividends, tax, fees. Source: "+TD_DOCS)
            return "\n".join(lines)
        raise ResearchError("Unknown research command.")
