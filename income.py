"""Income research, explicit-assumption scenarios and budget/cost feasibility."""
from __future__ import annotations
import datetime as dt
import math
import json
import os
from pathlib import Path
from dataclasses import dataclass
from research import Research, ResearchError, UTC, TD_DOCS, months_ago, select_window, metrics, pct, supported_prices

DEFAULT_BUDGET = 900
COMMANDS = ("dividends", "incomeplan", "target", "fees", "afford", "screen", "discover")
GROWW_INDIA = "https://groww.in/pricing"
GROWW_US = "https://groww.in/pricing/us-stocks"
VESTED_US = "https://support.vestedfinance.com/portal/en/kb/articles/is-there-any-commission-on-trading-us-securities-on-vested"
PRICE_CHECK_DATE = "2027-01-01"

def number(value, label, low, high):
    try:
        n=float(value)
    except (TypeError,ValueError):
        raise ResearchError(f"{label} must be a number.") from None
    if not math.isfinite(n) or not low<=n<=high:
        raise ResearchError(f"{label} must be between {low} and {high}.")
    return n

def budget_value(value):
    n=number(value,"Monthly budget (INR)",1,10_000_000)
    if n!=int(n):
        raise ResearchError("Use a whole-rupee monthly budget.")
    return int(n)

def rs(n):
    return f"INR {n:,.2f}"

def scenario(monthly, annual_yield, years, reinvest):
    monthly=number(monthly,"Monthly contribution",0,10_000_000)
    annual_yield=number(annual_yield,"Illustrative annual yield %",0,100)
    years=number(years,"Years",1,50)
    if years!=int(years):
        raise ResearchError("Use whole years.")
    balance=cash=0.0
    for _ in range(int(years)*12):
        payout=balance*annual_yield/1200
        if reinvest: balance+=payout
        else: cash+=payout
        balance+=monthly
    return {"contributed":monthly*int(years)*12,"balance":balance,"cash":cash,
            "annual":balance*annual_yield/100,"monthly_equivalent":balance*annual_yield/1200}

def target_capital(monthly_income, annual_yield):
    target=number(monthly_income,"Monthly income target",1,10_000_000)
    y=number(annual_yield,"Illustrative annual yield %",0.01,100)
    return target*12/(y/100)

# Brokerage snapshots, not complete broker/asset access guarantees. All fees per BUY order.
@dataclass(frozen=True)
class Broker:
    name: str
    market: str
    currency: str
    source: str
    fractional_minimum: float|None

BROKERS={
    "groww_in_nse":Broker("Groww India NSE delivery","India","INR",GROWW_INDIA,None),
    "groww_in_bse":Broker("Groww India BSE delivery","India","INR",GROWW_INDIA,None),
    "groww_us":Broker("Groww US shares","United States","USD",GROWW_US,1.0),
    "vested_us":Broker("Vested Basic US standard listed securities","United States","USD",VESTED_US,None),
}

def costs(broker_key, notional, fx, markup, funding):
    if broker_key not in BROKERS:
        raise ResearchError("Unknown broker. Available: "+", ".join(BROKERS))
    b=BROKERS[broker_key]
    # Notional expressed in trading currency; FX is assumed INR per unit.
    notional=number(notional,"Order value in trading currency",0.000001,10_000_000_000)
    fx=number(fx,"INR per local currency unit",0.00001,1_000_000)
    markup=number(markup,"FX markup %",0,100)
    funding=number(funding,"Allocated fixed funding cost INR",0,10_000_000)
    if b.currency=="INR" and (fx!=1 or markup!=0 or funding!=0):
        raise ResearchError("For an INR delivery order use FX=1, FX markup=0, funding cost=0.")
    commission=gst=statutory=0.0
    if broker_key in ("groww_in_nse","groww_in_bse"):
        # Groww minimum INR5, max INR20, 0.1%; delivery cap 2.5% on brokerage.
        commission=min(max(5,min(20,notional*.001)),notional*.025)
        exchange=notional*(.0000307 if broker_key=="groww_in_nse" else .0000375)
        sebi=notional*.000001
        ipft=notional*.000000001 if broker_key=="groww_in_nse" else 0
        gst=.18*(commission+exchange+sebi+ipft)
        statutory=notional*(.001+.00015)+exchange+sebi+ipft
    elif broker_key=="groww_us":
        commission=max(1,notional*.001)
        gst=.18*commission
    elif broker_key=="vested_us":
        commission=min(35,notional*.0025)
        # Do not infer taxes or other Vested charges from incomplete published inputs.
    local_fees=commission+gst+statutory
    base=(notional+local_fees)*fx
    fx_cost=base*markup/100
    total=base+fx_cost+funding
    return {"principal":notional*fx,"commission":commission*fx,"gst":gst*fx,"statutory":statutory*fx,
            "fx_cost":fx_cost,"funding":funding,"modeled_cost":total-notional*fx,"total":total}

def format_costs(key,c):
    b=BROKERS[key]
    caveat=("US regulatory, other bank and sale/withdrawal charges are not modeled." if b.currency=="USD"
            else "Buy-side schedule estimate; contract-note rounding, any other charges and sale/DP fees excluded.")
    if key=="vested_us": caveat+=" Additional taxes, fees and order minimum are unverified."
    return (f"{b.name}\nTrade principal: {rs(c['principal'])}\nBrokerage: {rs(c['commission'])}\n"+
            f"Modeled GST: {rs(c['gst']) if key!='vested_us' else 'unknown'} | modeled statutory charges: {rs(c['statutory']) if b.currency=='INR' else 'not included'}\n"+
            f"Assumed FX markup: {rs(c['fx_cost'])} | assumed funding cost: {rs(c['funding'])}\n"+
            f"Modeled buy cost: {rs(c['modeled_cost'])} ({c['modeled_cost']/c['principal']*100:.2f}% of principal)\n"+
            f"Modeled total outlay: {rs(c['total'])}\n{caveat}\nFee snapshot {PRICE_CHECK_DATE}: {b.source}")

def max_order(key,budget,price,fx,markup,funding):
    b=BROKERS[key]
    budget=budget_value(budget)
    price=number(price,"Daily close",0.000001,1_000_000_000)
    # Validate even if the budget is exhausted.
    costs(key,price,fx,markup,funding)
    if key=="vested_us":
        raise ResearchError("Vested minimum order/fractional eligibility is unverified. Use /fees for a modeled cost comparison.")
    if b.currency=="INR":
        lo,hi=0,int(budget//price)
        while lo<hi:
            mid=(lo+hi+1)//2
            if costs(key,mid*price,fx,markup,funding)["total"]<=budget: lo=mid
            else: hi=mid-1
        return float(lo), (costs(key,lo*price,fx,markup,funding) if lo else None)
    # Fractional order in USD cents; actual share quantity is only an approximation.
    lo,hi=0,int(budget/fx*100)
    while lo<hi:
        mid=(lo+hi+1)//2
        if costs(key,mid/100,fx,markup,funding)["total"]<=budget: lo=mid
        else: hi=mid-1
    notional=lo/100
    if notional < (b.fractional_minimum or math.inf): return 0.0,None
    return notional/price,costs(key,notional,fx,markup,funding)

def validate_identity(payload,asset,require_currency):
    meta=payload.get("meta",{})
    if not isinstance(meta,dict) or str(meta.get("symbol","")).casefold()!=asset.symbol.casefold():
        raise ResearchError("Corporate action response did not verify symbol.")
    mic=str(meta.get("mic_code") or "")
    exchange=str(meta.get("exchange") or "")
    same=mic.casefold()==asset.mic.casefold() if mic and asset.mic else bool(exchange and asset.exchange and exchange.casefold()==asset.exchange.casefold())
    if not same:
        raise ResearchError("Corporate action response did not verify exchange.")
    currency=str(meta.get("currency") or "").upper()
    if (require_currency and not currency) or (currency and currency!=asset.currency):
        raise ResearchError("Corporate action response currency is missing or inconsistent.")

def corporate_params(asset,start,end):
    params={"symbol":asset.symbol,"start_date":start.isoformat(),"end_date":end.isoformat()}
    if asset.mic: params["mic_code"]=asset.mic
    elif asset.exchange: params["exchange"]=asset.exchange
    else: raise ResearchError("Missing listing identity.")
    return params

def dividend_rows(payload,asset,start,end):
    validate_identity(payload,asset,True)
    rows=payload.get("dividends")
    if not isinstance(rows,list):
        raise ResearchError("Dividend history unavailable.")
    # Do not discard malformed or conflicting rows and then report a misleading yield.
    dedup={}
    for row in rows:
        try:
            day=dt.date.fromisoformat(row["ex_date"]); value=float(row["amount"])
            if not math.isfinite(value) or value<0: raise ValueError
        except (ValueError,KeyError,TypeError):
            raise ResearchError("Dividend history includes invalid records.") from None
        if start<day<=end:
            if day in dedup and dedup[day]!=value:
                raise ResearchError("Multiple different amounts on one ex-date; cannot establish dividend basis.")
            dedup[day]=value
    return tuple(sorted(dedup.items()))

def split_rows(payload,asset,start,end):
    validate_identity(payload,asset,False)
    rows=payload.get("splits")
    if not isinstance(rows,list):
        raise ResearchError("Split history unavailable.")
    dates=[]
    for row in rows:
        try:
            day=dt.date.fromisoformat(row["date"])
        except (ValueError,KeyError,TypeError):
            raise ResearchError("Invalid split history.") from None
        if start<=day<=end: dates.append(day)
    return dates

@dataclass(frozen=True)
class DividendSummary:
    asset: object
    close: float
    day: dt.date
    events: tuple
    yearly: tuple
    yield_ratio: float|None
    pattern_score: int|None
    caveat: str
    drawdown: float|None
    volatility: float|None

def income_summary(series,events,splits_verified,split_dates,end_requested):
    day,close=series.points[-1]
    if (end_requested-day).days>7:
        raise ResearchError("Price history is stale; trailing income yield is not meaningful.")
    yearly=[]
    for i in range(3):
        end=months_ago(day,12*i); start=months_ago(day,12*(i+1))
        current=[v for d,v in events if start<d<=end]
        yearly.append(sum(current) if current else None)
    # Incomplete source coverage or a split can make per-share amounts incomparable.
    usable=splits_verified and not split_dates and yearly[0] is not None and series.points[0][0]<=months_ago(day,12)
    ratio=yearly[0]/close if usable else None
    score=None
    if usable and all(x is not None and x>0 for x in yearly) and series.points[0][0]<=months_ago(day,36):
        # Historical pattern only: 60 for observed payments across all three windows;
        # 20 at each annual transition for non-declining amounts, 10 for <=20% decline.
        changes=[yearly[0]/yearly[1],yearly[1]/yearly[2]]
        score=60+sum(20 if r>=1 else 10 if r>=.8 else 0 for r in changes)
    if not splits_verified: caveat="Split coverage not verified; yield and pattern score withheld."
    elif split_dates: caveat="Split detected in lookback; raw amounts not normalized; yield and score withheld."
    elif not usable: caveat="Insufficient reported events or price history; missing records do not mean zero dividends."
    else: caveat="Reported historical ex-date amounts; distributions may include special payouts; completeness not guaranteed."
    window=select_window(series,12)
    risk=metrics(window) if window else {}
    return DividendSummary(series.instrument,close,day,events,tuple(yearly) if splits_verified and not split_dates else (None,None,None),
                           ratio,score,caveat,risk.get("drawdown"),risk.get("volatility"))

def distribution_asset(a):
    kind=a.kind.casefold()
    return any(k in kind for k in ("stock","etf","reit","depositary receipt")) and "index" not in kind and "bond" not in kind

def get_dividend_summary(provider, asset, requested_end, asof):
    if not distribution_asset(asset):
        raise ResearchError("Distribution history not supported for this asset type; use /bond for verified fixed-rate bond terms.")
    series=provider.history(asset,requested_end)
    day=series.points[-1][0]; start=months_ago(day,36)
    events=dividend_rows(provider.get("dividends",**corporate_params(asset,start,day)),asset,start,day)
    try:
        splits=split_rows(provider.get("splits",**corporate_params(asset,start,asof)),asset,start,asof)
        verified=True
    except ResearchError:
        splits=[]; verified=False
    return income_summary(series,events,verified,splits,requested_end)

def coverage_text(research, asset, asof):
    if asset.country!="United States" or "stock" not in asset.kind.casefold() or not research.sec.agent:
        return "Financial payout coverage: not available (SEC US GAAP adapter only when configured)."
    venue="Nasdaq" if "NASDAQ" in asset.exchange.upper() else "NYSE" if asset.exchange.upper()=="NYSE" else ""
    if not venue: return "Financial payout coverage: issuer mapping unavailable."
    try:
        report=research.sec.annual(asset.symbol,venue)
        v=report["values"]; dividend=v.get("Cash dividends paid")
        if (asof-report["period"]).days>550:
            return f"Financial payout coverage: stale fiscal year {report['period']}; withheld."
        if dividend is None or dividend<=0:
            return "Financial payout coverage: reported positive cash dividends paid unavailable."
        lines=[f"Financial payout coverage (SEC FY end {report['period']}; USD):", f"Dividend tag: {report.get('tags',{}).get('Cash dividends paid','unavailable')}"]
        net=v.get("Net income")
        cfo=v.get("Operating cash flow")
        capex=v.get("Capital expenditure")
        lines.append(f"Dividends / net income: {pct(dividend/net)}" if net is not None and net>0 else "Dividends / net income: not meaningful or unavailable")
        lines.append(f"Operating cash flow / dividends: {cfo/dividend:.2f}x" if cfo is not None else "Operating cash flow / dividends: unavailable")
        lines.append(f"Simple FCF proxy / dividends: {(cfo-capex)/dividend:.2f}x" if cfo is not None and capex is not None and capex>=0 else "Simple FCF proxy / dividends: unavailable")
        return "\n".join(lines)+"\n"+report["url"]+"\nAnnual issuer-wide amounts are not trailing listing-level data."
    except ResearchError:
        return "Financial payout coverage: verified SEC annual figures unavailable."

class Income:
    def __init__(self,research=None):
        self.research=research or Research()
        self.provider=self.research.provider
    def handle(self,command,arg,market="global",now=None,budget=DEFAULT_BUDGET):
        now=now or dt.datetime.now(UTC)
        end=(now.astimezone(UTC)-dt.timedelta(hours=12)).date()-dt.timedelta(days=1)
        today=now.astimezone(UTC).date()
        budget=budget_value(budget)
        if command=="incomeplan":
            parts=arg.split()
            if len(parts)!=3 or parts[2].lower() not in ("reinvest","cash"):
                raise ResearchError("Usage: /incomeplan annual_yield_percent years reinvest|cash (uses /budget).")
            y=number(parts[0],"Illustrative yield %",0,100); years=number(parts[1],"Years",1,50)
            mode=parts[2].lower()=="reinvest"
            r=scenario(budget,y,years,mode)
            return (f"FinYups | Illustrative income scenario\nMonthly contribution: {rs(budget)} | {y:g}% annual income assumption | {years:g} years\n"+
                    f"Total contributions: {rs(r['contributed'])}\nEnding modeled capital: {rs(r['balance'])}\nCumulative cash withdrawn: {rs(r['cash'])}\n"+
                    f"Ending annual income run-rate: {rs(r['annual'])}\nMonthly equivalent: {rs(r['monthly_equivalent'])}\n"+
                    "Assumes constant yield and value, monthly payments on opening balance, contributions at month-end; no tax, fees, inflation, price loss, or guarantee. Real payouts may be irregular.")
        if command=="target":
            parts=arg.split()
            if len(parts)!=2: raise ResearchError("Usage: /target desired_monthly_income_INR illustrative_annual_yield_percent")
            capital=target_capital(*parts)
            return f"FinYups | Illustrative capital requirement\nCapital: {rs(capital)}\nMonthly budget: {rs(budget)}\nAt zero growth and no reinvestment, accumulation time: {capital/budget/12:.1f} years. Assumed constant yield; not a forecast or guaranteed income."
        if command=="fees":
            parts=arg.split()
            if len(parts)!=5: raise ResearchError("Usage: /fees broker trade_principal_INR fx_INR_per_local_unit fx_markup_percent allocated_funding_INR. Broker: "+", ".join(BROKERS)+", compare_us")
            key=parts[0].lower()
            amount=number(parts[1],"Trade principal INR",.01,10_000_000)
            fx=number(parts[2],"INR per local unit",.00001,1_000_000)
            markup=number(parts[3],"FX markup %",0,100)
            funding=number(parts[4],"Funding cost INR",0,10_000_000)
            keys=("groww_us","vested_us") if key=="compare_us" else (key,)
            return "FinYups | Modeled buy-side fee estimate\n"+ "\n\n".join(format_costs(k,costs(k,amount/fx,fx,markup,funding)) for k in keys) + ("\n\nSame user-entered funding assumptions; actual funding/tax/regulatory costs may differ. Not total cost or broker ranking." if len(keys)>1 else "")
        if command=="afford":
            parts=arg.split()
            if len(parts)!=5: raise ResearchError("Usage: /afford ticker@venue broker fx_INR_per_local_unit fx_markup_percent allocated_funding_INR (uses /budget).")
            ref,key=parts[0],parts[1].lower()
            fx=number(parts[2],"INR per local unit",.00001,1_000_000)
            markup=number(parts[3],"FX markup %",0,100)
            funding=number(parts[4],"Funding cost INR",0,10_000_000)
            if key not in BROKERS: raise ResearchError("Unknown broker.")
            b=BROKERS[key]; a=self.provider.resolve(ref,market)
            if a.country!=b.market or a.currency!=b.currency or not distribution_asset(a):
                raise ResearchError("Listing market/currency/type does not match the supported broker scenario.")
            if (key=="groww_in_nse" and a.mic!="XNSE") or (key=="groww_in_bse" and a.mic!="XBOM"):
                raise ResearchError("Listing exchange does not match the delivery cost schedule.")
            hist=self.provider.history(a,end); day,price=hist.points[-1]
            if (end-day).days>7: raise ResearchError("Daily close stale; budget fit withheld.")
            units,c=max_order(key,budget,price,fx,markup,funding)
            lines=[f"FinYups | Illustrative budget fit — {a.ref}",f"Monthly budget: {rs(budget)}",f"Daily close: {price:.4f} {a.currency} ({day})"]
            if c:
                lines.extend([f"Modeled maximum quantity: {units:.6f} (not executable quantity)",format_costs(key,c),f"Unallocated modeled budget: {rs(max(0,budget-c['total']))}"])
            else:
                lines.append("Minimum assumed order does not fit the modeled budget.")
            lines.append("Scenario only. Actual instrument eligibility, order lot/precision, quote, remittance minimum, missing charges and rounding must be confirmed with broker. Not an order instruction.")
            return "\n".join(lines)
        if command=="dividends":
            asset=self.provider.resolve(arg,market)
            s=get_dividend_summary(self.provider,asset,end,today)
            lines=[f"FinYups | Distribution history — {asset.ref}",f"Price: {s.close:.4f} {asset.currency} ({s.day})","Gross distributions per share, by ex-date (not payment date):"]
            if not s.events: lines.append("No reported events in requested period; coverage unknown.")
            for day,amount in reversed(s.events[-12:]): lines.append(f"{day}: {amount:.6g} {asset.currency}")
            for i,total in enumerate(s.yearly):
                lines.append(f"Trailing window {i+1} distribution sum: {total:.6g} {asset.currency}" if total is not None else f"Trailing window {i+1}: not comparable / unavailable")
            lines.extend([f"Trailing reported gross yield: {pct(s.yield_ratio)}",f"Historical distribution pattern score: {s.pattern_score}/100" if s.pattern_score is not None else "Historical distribution pattern score: withheld",
                          f"1Y price drawdown: {pct(s.drawdown)} | daily annualized volatility: {pct(s.volatility)}",s.caveat,
                          coverage_text(self.research,asset,today),"Source: "+TD_DOCS,"Not a forward yield, safety rating, cash receipt calendar or investment recommendation."])
            return "\n".join(lines)
        if command=="discover":
            if arg.strip(): raise ResearchError("Usage: /discover (uses selected market and configured universe).")
            path=Path(os.getenv("FINYUPS_UNIVERSE", str(Path(__file__).with_name("universe.json"))))
            try:
                catalog=json.loads(path.read_text(encoding="utf-8"))
                refs=catalog.get(market,[])
                if not isinstance(refs,list) or any(not isinstance(x,str) or "," in x or not x.strip() for x in refs):
                    raise ValueError
            except (OSError,ValueError,AttributeError):
                raise ResearchError("Candidate universe file is missing or invalid.") from None
            if not refs:
                raise ResearchError("No configured candidates for this market. Use /screen with exact listings or configure the universe file.")
            return "Configured sample universe (first four listings only; not a comprehensive scanner or recommendations).\n"+self.handle("screen",", ".join(refs[:4]),market,now,budget)
        if command=="screen":
            refs=[x.strip() for x in arg.split(",") if x.strip()]
            if not 1<=len(refs)<=4: raise ResearchError("Usage: /screen listing[, listing] (1–4 explicit candidates).")
            results=[]; failed=[]; seen=set()
            for ref in refs:
                try:
                    a=self.provider.resolve(ref,market)
                    if a.ref.upper() in seen: continue
                    seen.add(a.ref.upper())
                    s=get_dividend_summary(self.provider,a,end,today)
                    results.append(s)
                except ResearchError as e:
                    failed.append(f"{ref[:70]}: {str(e)[:200]}")
            # Ordered by reported yield only, never imply safety or overall investment suitability.
            results.sort(key=lambda s:(s.yield_ratio is None,-(s.yield_ratio or 0),s.asset.ref))
            lines=[f"FinYups | Income candidate comparison (user-specified universe)",f"Monthly budget assumption: {rs(budget)}","Sorted by available trailing gross yield, not risk-adjusted suitability."]
            for s in results:
                a=s.asset
                fit=("One-share price within budget before fees" if s.close<=budget else "One-share price exceeds budget before fees") if a.currency=="INR" else "Budget fit unknown without FX/broker assumptions"
                lines.append(f"\n{a.ref} | {s.day}\nYield {pct(s.yield_ratio)} | Price max drawdown {pct(s.drawdown)} | Volatility {pct(s.volatility)}\nPattern: {str(s.pattern_score)+'/100' if s.pattern_score is not None else 'withheld'}\n{s.close:.4f} {a.currency}: {fit}")
            if failed: lines.append("\nUnavailable / not scored:\n"+"\n".join(failed))
            lines.append("\nCompare only observed metrics. Partial coverage and special dividends can distort yield. Use /dividends and /afford for details. Source: "+TD_DOCS)
            return "\n".join(lines)
        raise ResearchError("Unknown income command.")
