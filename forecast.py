"""Experimental, auditable price-return forecasts; never investment signals."""
from __future__ import annotations
import datetime as dt
import json
import math
import statistics
from research import ResearchError, UTC, supported_prices, TD_DOCS

VERSION = "price-drift-v1"
MODELS = ("no_change", "drift_20", "drift_60")
HORIZONS = (7, 30)
GAP = 7
MIN_HISTORY = 120
MIN_LIVE = 5

def cutoff(now):
    return (now.astimezone(UTC)-dt.timedelta(hours=12)).date()-dt.timedelta(days=1)

def horizon_value(value):
    if isinstance(value,bool) or str(value) not in ("7","30"):
        raise ResearchError("Choose a 7 or 30 calendar-day forecast.")
    return int(value)

def predictions(points, horizon):
    """Fixed candidates, using only the closes available at the origin."""
    if len(points)<61:
        raise ResearchError("Insufficient historical closes.")
    day, price = points[-1]
    result = {"no_change":0.0}
    for n in (20,60):
        oldday, oldprice = points[-1-n]
        # Limit exaggerated extrapolation; this is a heuristic, not a safety bound.
        log_drift = math.log(price/oldprice)*horizon/(day-oldday).days
        result[f"drift_{n}"] = math.expm1(max(-0.5,min(0.5,log_drift)))
    return result

def points_for(series, end):
    points = [(d,p) for d,p in series.points if d<=end]
    if any(not math.isfinite(p) or p<=0 for d,p in points) or any(a[0]>=b[0] for a,b in zip(points,points[1:])):
        raise ResearchError("Unusable or non-unique price history.")
    if len(points)<2:
        raise ResearchError("No usable completed daily prices.")
    return points

def target_index(points, origin, horizon, start):
    target=origin+dt.timedelta(days=horizon)
    for i in range(start,len(points)):
        if points[i][0]>=target:
            return i if (points[i][0]-target).days<=GAP else None
    return None

def historical_rows(points,horizon):
    # Disjoint price-return windows. Data available after each origin is used only as its label.
    rows=[];i=MIN_HISTORY-1
    while i<len(points)-1:
        j=target_index(points,points[i][0],horizon,i+1)
        if j is None:
            i+=1;continue
        if (points[i][0]-points[i-60][0]).days<=120:
            rows.append((predictions(points[:i+1],horizon),points[j][1]/points[i][1]-1))
        i=j
    return rows

def errors(rows):
    if not rows:return {}
    return {m:statistics.mean(abs(p[m]-a) for p,a in rows) for m in MODELS}

def better(a,b):
    return b>0 and a<=b*.95

def select_model(points,horizon,live):
    rows=historical_rows(points,horizon)
    split=int(len(rows)*.7)
    train,test=rows[:split],rows[split:]
    tr,va,lv=errors(train),errors(test),errors(live)
    eligible=[]
    if len(train)>=20 and len(test)>=8:
        for m in MODELS[1:]:
            if better(tr[m],tr["no_change"]) and better(va[m],va["no_change"]):
                if len(live)<MIN_LIVE or better(lv[m],lv["no_change"]):
                    eligible.append(m)
    selected=min(eligible,key=lambda m: ((lv if len(live)>=MIN_LIVE else tr)[m],m)) if eligible else "no_change"
    # Historical absolute residual magnitude, not a statistical confidence interval.
    residuals=sorted(abs(p[selected]-a) for p,a in test)
    band=residuals[math.ceil(.8*len(residuals))-1] if len(residuals)>=8 else None
    return selected,{"training_windows":len(train),"validation_windows":len(test),"live_windows":len(live),
                    "train_mae":tr,"validation_mae":va,"live_mae":lv,
                    "residual_radius":band,"eligible":eligible,
                    "selection":"prospective error plus historical gates" if len(live)>=MIN_LIVE else "historical gates; prospective evidence not yet sufficient"}

def init_forecasts(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS predictions (
        id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, ref TEXT NOT NULL COLLATE NOCASE,
        currency TEXT NOT NULL, horizon INTEGER NOT NULL, origin TEXT NOT NULL,
        target TEXT NOT NULL, created TEXT NOT NULL, origin_price REAL NOT NULL,
        version TEXT NOT NULL, model TEXT NOT NULL, estimates TEXT NOT NULL,
        diagnostics TEXT NOT NULL, actual REAL, actual_date TEXT, evaluated TEXT,
        last_check TEXT, unavailable TEXT,
        UNIQUE(chat,ref,currency,horizon,origin,version)
    );
    CREATE INDEX IF NOT EXISTS predictions_pending ON predictions(chat,evaluated,target,last_check);
    CREATE TABLE IF NOT EXISTS forecast_tracks (
        chat INTEGER NOT NULL, ref TEXT NOT NULL COLLATE NOCASE, currency TEXT NOT NULL,
        horizon INTEGER NOT NULL, last_attempt TEXT,
        PRIMARY KEY(chat,ref,currency,horizon)
    );
    """)

class Forecasts:
    def __init__(self, db, provider):
        self.db=db
        self.provider=provider
        init_forecasts(db)

    def live_rows(self,chat,ref,currency,horizon,now):
        # Only prospective, completed, disjoint origins of matching version and currency.
        rows=self.db.execute("""SELECT * FROM predictions WHERE chat=? AND ref=? AND currency=?
            AND horizon=? AND version=? AND actual IS NOT NULL AND evaluated<=?
            ORDER BY origin,id""",(chat,ref,currency,horizon,VERSION,now.astimezone(UTC).isoformat())).fetchall()
        result=[];last=""
        for r in rows:
            if r["origin"]>=last:
                result.append((json.loads(r["estimates"]),r["actual"]))
                last=r["actual_date"]
        return result[-30:]

    def issue(self,chat,ref,horizon,market,now):
        horizon=horizon_value(horizon)
        if not isinstance(ref,str) or "@" not in ref or len(ref)>120:
            raise ResearchError("Choose an exact listing (TICKER@EXCHANGE) from search.")
        asset=self.provider.resolve(ref.strip(),market)
        if not supported_prices(asset) or not asset.currency:
            raise ResearchError("Price forecasts are not supported for this asset type or currency.")
        end=cutoff(now)
        series=self.provider.history(asset,end)
        points=points_for(series,end)
        origin,price=points[-1]
        target=origin+dt.timedelta(days=horizon)
        if (end-origin).days>5 or target<=now.astimezone(UTC).date():
            raise ResearchError("Latest completed price is stale or forecast horizon has already passed.")
        if len(points)<MIN_HISTORY or (origin-points[-61][0]).days>120:
            raise ResearchError("Need at least 120 recent usable daily closes for an experimental forecast.")
        existing=self.db.execute("""SELECT * FROM predictions WHERE chat=? AND ref=? AND currency=? AND horizon=?
            AND origin=? AND version=?""",(chat,asset.ref,asset.currency,horizon,origin.isoformat(),VERSION)).fetchone()
        if existing:return self.row(existing)
        pending=self.db.execute("SELECT count(*) FROM predictions WHERE chat=? AND evaluated IS NULL",(chat,)).fetchone()[0]
        if pending>=100:raise ResearchError("100 pending forecasts; evaluate outcomes before adding another.")
        live=self.live_rows(chat,asset.ref,asset.currency,horizon,now)
        model,diagnostics=select_model(points,horizon,live)
        estimates=predictions(points,horizon)
        with self.db:
            self.db.execute("""INSERT OR IGNORE INTO predictions
             (chat,ref,currency,horizon,origin,target,created,origin_price,version,model,estimates,diagnostics)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(chat,asset.ref,asset.currency,horizon,origin.isoformat(),target.isoformat(),
              now.astimezone(UTC).isoformat(),price,VERSION,model,json.dumps(estimates),json.dumps(diagnostics)))
        return self.row(self.db.execute("""SELECT * FROM predictions WHERE chat=? AND ref=? AND currency=? AND horizon=?
            AND origin=? AND version=?""",(chat,asset.ref,asset.currency,horizon,origin.isoformat(),VERSION)).fetchone())

    def row(self,r):
        d=dict(r);d.pop("chat",None)
        d["estimates"]=json.loads(d["estimates"]);d["diagnostics"]=json.loads(d["diagnostics"])
        d["predicted"]=d["estimates"][d["model"]]
        d["error"]=None if d["actual"] is None else abs(d["actual"]-d["predicted"])
        d["status"]="scored" if d["actual"] is not None else "unavailable" if d["unavailable"] else "pending"
        return d

    def evaluate(self,chat,now,limit=5):
        end=cutoff(now); stamp=now.astimezone(UTC).isoformat()
        pending=self.db.execute("""SELECT * FROM predictions WHERE chat=? AND evaluated IS NULL AND target<=?
            ORDER BY coalesce(last_check,''),target,id LIMIT ?""",(chat,end.isoformat(),limit)).fetchall()
        scored=failed=unavailable=0;cache={}
        for row in pending:
            try:
                key=(row["ref"],row["currency"])
                if key not in cache:
                    asset=self.provider.resolve(row["ref"],"global")
                    if asset.ref.casefold()!=row["ref"].casefold() or asset.currency!=row["currency"]:
                        raise ResearchError("Listing or currency no longer matches.")
                    cache[key]=points_for(self.provider.history(asset,end),end)
                pts=cache[key]; dates=dict(pts)
                origin=dt.date.fromisoformat(row["origin"]);target=dt.date.fromisoformat(row["target"])
                result=next(((d,p) for d,p in pts if target<=d<=target+dt.timedelta(days=GAP)),None)
                actual=actual_date=reason=None
                if origin in dates and result:
                    # Rebase both closes to SAME split-adjusted history snapshot, not the stored
                    # price level. Splits between issue and outcome do not simulate a price crash.
                    actual=result[1]/dates[origin]-1;actual_date=result[0].isoformat()
                    if not math.isfinite(actual):raise ResearchError("Invalid realized return.")
                elif pts[-1][0]>target+dt.timedelta(days=GAP):
                    reason="Origin close or target-window close missing in provider history."
                with self.db:
                    if actual is not None or reason:
                        changed=self.db.execute("""UPDATE predictions SET actual=?,actual_date=?,evaluated=?,last_check=?,unavailable=?
                            WHERE id=? AND chat=? AND evaluated IS NULL""",(actual,actual_date,stamp,stamp,reason,row["id"],chat)).rowcount
                        scored+=changed if actual is not None else 0
                        unavailable+=changed if reason else 0
                    else:
                        self.db.execute("UPDATE predictions SET last_check=? WHERE id=? AND evaluated IS NULL",(stamp,row["id"]))
            except ResearchError:
                failed+=1
                with self.db:self.db.execute("UPDATE predictions SET last_check=? WHERE id=? AND evaluated IS NULL",(stamp,row["id"]))
        return {"checked":len(pending),"scored":scored,"unavailable":unavailable,"provider_errors":failed}

    def track(self,chat,forecast_id):
        if type(forecast_id) is not int:raise ResearchError("Select a recorded forecast ID.")
        row=self.db.execute("SELECT ref,currency,horizon FROM predictions WHERE chat=? AND id=?",(chat,forecast_id)).fetchone()
        if not row:raise ResearchError("Forecast not found for this profile.")
        args=(chat,row["ref"],row["currency"],row["horizon"])
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            existing=self.db.execute("SELECT 1 FROM forecast_tracks WHERE chat=? AND ref=? AND currency=? AND horizon=?",args).fetchone()
            if not existing and self.db.execute("SELECT count(*) FROM forecast_tracks WHERE chat=?",(chat,)).fetchone()[0]>=5:
                raise ResearchError("At most five recurring forecast tracks are supported.")
            self.db.execute("INSERT OR IGNORE INTO forecast_tracks(chat,ref,currency,horizon) VALUES(?,?,?,?)",args)

    def stop(self,chat,forecast_id):
        if type(forecast_id) is not int:raise ResearchError("Select a recorded forecast ID.")
        row=self.db.execute("SELECT ref,currency,horizon FROM predictions WHERE chat=? AND id=?",(chat,forecast_id)).fetchone()
        if not row:raise ResearchError("Forecast not found for this profile.")
        with self.db:
            self.db.execute("DELETE FROM forecast_tracks WHERE chat=? AND ref=? AND currency=? AND horizon=?",
                            (chat,row["ref"],row["currency"],row["horizon"]))

    def advance(self,chat,now,market="global",limit=5):
        result=self.evaluate(chat,now,limit)
        result["renewed"]=0;result["renewal_errors"]=0
        # Wait for outstanding predictions for each listing/horizon to settle before issuing a new one.
        tracks=self.db.execute("""SELECT t.* FROM forecast_tracks t WHERE chat=?
            AND NOT EXISTS(SELECT 1 FROM predictions p WHERE p.chat=t.chat AND p.ref=t.ref
              AND p.currency=t.currency AND p.horizon=t.horizon AND p.evaluated IS NULL)
            ORDER BY coalesce(last_attempt,''),ref,horizon LIMIT 2""",(chat,)).fetchall()
        for t in tracks:
            with self.db:
                self.db.execute("UPDATE forecast_tracks SET last_attempt=? WHERE chat=? AND ref=? AND currency=? AND horizon=?",
                                (now.astimezone(UTC).isoformat(),chat,t["ref"],t["currency"],t["horizon"]))
            try:
                asset=self.provider.resolve(t["ref"],market)
                if asset.ref.casefold()!=t["ref"].casefold() or asset.currency!=t["currency"]:
                    raise ResearchError("Tracked listing identity changed.")
                before=self.db.execute("SELECT max(id) FROM predictions WHERE chat=?",(chat,)).fetchone()[0] or 0
                row=self.issue(chat,t["ref"],t["horizon"],market,now)
                result["renewed"]+=int(row["id"]>before)
            except ResearchError:
                result["renewal_errors"]+=1
        return result

    def overview(self,chat):
        counts=dict(self.db.execute("""SELECT CASE WHEN actual IS NOT NULL THEN 'scored' WHEN unavailable IS NOT NULL
            THEN 'unavailable' ELSE 'pending' END AS status, count(*) FROM predictions WHERE chat=? GROUP BY status""",(chat,)).fetchall())
        tracks=[dict(r) for r in self.db.execute("SELECT ref,currency,horizon FROM forecast_tracks WHERE chat=? ORDER BY ref,horizon",(chat,))]
        rows=[self.row(r) for r in self.db.execute("SELECT * FROM predictions WHERE chat=? ORDER BY id DESC LIMIT 50",(chat,))]
        # Aggregate descriptive metrics across scored issued forecasts (may overlap).
        samples=[(r["actual"],json.loads(r["estimates"])[r["model"]]) for r in self.db.execute(
            "SELECT actual,estimates,model FROM predictions WHERE chat=? AND actual IS NOT NULL",(chat,))]
        mae=statistics.mean(abs(a-p) for a,p in samples) if samples else None
        baseline=statistics.mean(abs(a) for a,p in samples) if samples else None
        direction=statistics.mean((a>0)==(p>0) and (a<0)==(p<0) for a,p in samples) if samples else None
        return {"counts":counts,"rows":rows,"tracks":tracks,"mae":mae,"baseline_mae":baseline,"direction_accuracy":direction,
                "source":TD_DOCS,"version":VERSION}

def format_prediction(r):
    d=r["diagnostics"];band=d["residual_radius"]
    lines=[f"Experimental forecast #{r['id']} | {r['ref']} ({r['currency']})",
           f"Anchor close: {r['origin_price']:,.2f} on {r['origin']}",
           f"Target: first close on/after {r['target']} (up to 7 calendar days later)",
           f"Estimated price return: {r['predicted']:+.2%} | Model: {r['model']}",
           f"Historical validation: {d['validation_windows']} disjoint windows; prospective learning: {d['live_windows']} settled disjoint windows."]
    if band is not None:
        lines.append(f"Historical residual scale: ±{band:.2%} (not a confidence interval or loss limit).")
    if r["actual"] is not None:lines.append(f"Actual: {r['actual']:+.2%} on {r['actual_date']} | Error: {r['error']:.2%}")
    lines.append("Price return only, in local currency. No distributions, fees, taxes, news or FX. No trade signal. Source: "+TD_DOCS)
    return "\n".join(lines)
