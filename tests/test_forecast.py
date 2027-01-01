import datetime as dt
import math
import unittest
from finyups import Store,handle
from forecast import Forecasts,VERSION,MODELS,predictions,historical_rows,select_model,cutoff
from research import Instrument, Series, ResearchError

UTC=dt.timezone.utc
NOW=dt.datetime(2027,1,1,18,tzinfo=UTC)
END=cutoff(NOW)
A=Instrument("AAA","Fixture A","NASDAQ","XNGS","USD","United States","Common Stock")
class Provider:
    def __init__(self):self.split=False;self.fail=False;self.skip=False;self.truncate=False
    def resolve(self,ref,market="global"):
        if self.fail:raise ResearchError("Unavailable")
        if ref!=A.ref:raise ResearchError("Unknown")
        return A
    def history(self,asset,end):
        initial=END-dt.timedelta(days=1500)
        dates=[initial+dt.timedelta(days=i) for i in range((end-initial).days+1)]
        # Artificial geometric trend, not live stock data. Simulate a later split adjustment.
        points=tuple((d,100*math.exp((d-initial).days*.0005)/(2 if self.split else 1))
                     for d in dates if not (self.skip and END<d<=END+dt.timedelta(days=14)) and not (self.truncate and d==END))
        return Series(asset,points)

class Tests(unittest.TestCase):
    def setUp(self):
        self.store=Store(":memory:");self.store.register(1);self.store.register(2)
        self.provider=Provider();self.engine=Forecasts(self.store.db,self.provider)
    def tearDown(self):self.store.db.close()
    def issue(self,h=7,now=NOW):return self.engine.issue(1,A.ref,h,"global",now)
    def test_maturity_original_immutable_and_split(self):
        r=self.issue();self.assertEqual(r["origin"],END.isoformat())
        self.assertIn(r["model"],MODELS[1:])
        self.assertEqual(self.issue()["id"],r["id"])
        self.assertEqual(self.engine.evaluate(1,NOW)["checked"],0)
        self.provider.split=True
        future=NOW+dt.timedelta(days=10)
        self.assertEqual(self.engine.evaluate(1,future)["scored"],1)
        a=self.engine.overview(1)["rows"][0]
        self.assertEqual(a["estimates"],r["estimates"]);self.assertEqual(a["origin_price"],r["origin_price"])
        self.assertAlmostEqual(a["actual"],math.expm1(.0005*7),places=10)
        self.assertAlmostEqual(a["error"],0,places=10)
        self.assertEqual(self.engine.evaluate(1,future)["scored"],0)
        self.assertEqual(self.engine.overview(2)["rows"],[])
    def test_missing_data_stays_pending_then_unavailable(self):
        self.issue();self.provider.fail=True
        self.assertEqual(self.engine.evaluate(1,NOW+dt.timedelta(days=10))["provider_errors"],1)
        self.assertEqual(self.engine.overview(1)["counts"],{"pending":1})
        self.provider.fail=False;self.provider.skip=True
        self.assertEqual(self.engine.evaluate(1,NOW+dt.timedelta(days=11))["unavailable"],0)
        self.assertEqual(self.engine.evaluate(1,NOW+dt.timedelta(days=20))["unavailable"],1)
        self.assertIsNone(self.engine.overview(1)["mae"])
    def test_validate_and_fallback(self):
        points=self.provider.history(A,END).points
        model,d=select_model(points,7,[])
        self.assertIn(model,MODELS[1:]);self.assertGreaterEqual(d["validation_windows"],8)
        live=[({"no_change":0,"drift_20":.05,"drift_60":.05},0)]*5
        model,d=select_model(points,7,live)
        self.assertEqual(model,"no_change")
        self.assertEqual(d["live_windows"],5)
        flat=[(date,100.0) for date,price in points]
        self.assertEqual(select_model(flat,7,[])[0],"no_change")
    def test_train_past_only(self):
        points=self.provider.history(A,END).points
        origin=points[:200]
        forecast=predictions(origin,7)
        changed=list(points[:200])+[(day,price*20) for day,price in points[200:]]
        self.assertEqual(forecast,predictions(changed[:200],7))
        rows=historical_rows(points,7)
        self.assertTrue(rows)
        self.assertEqual(rows[0][0],predictions(points[:120],7))
    def test_prospective_learning_count_only_disjoint_matured(self):
        for day in (0,1,8,16,24,32):
            self.issue(now=NOW+dt.timedelta(days=day))
        self.assertEqual(len(self.engine.live_rows(1,A.ref,A.currency,7,NOW+dt.timedelta(days=50))),0)
        future=NOW+dt.timedelta(days=50)
        self.engine.evaluate(1,future,limit=20)
        self.assertEqual(len(self.engine.live_rows(1,A.ref,A.currency,7,future)),5)
        r=self.issue(now=future)
        self.assertEqual(r["diagnostics"]["live_windows"],5)
        self.assertEqual(r["version"],VERSION)
    def test_opt_in_renewal_and_stop(self):
        first=self.issue()
        self.engine.track(1,first["id"])
        with self.assertRaises(ResearchError):self.engine.track(2,first["id"])
        self.assertEqual(self.engine.advance(1,NOW)["renewed"],0)
        future=NOW+dt.timedelta(days=10)
        result=self.engine.advance(1,future)
        self.assertEqual((result["scored"],result["renewed"]),(1,1))
        journal=self.engine.overview(1)
        self.assertEqual(journal["counts"],{"pending":1,"scored":1})
        self.assertEqual(len(journal["tracks"]),1)
        self.assertEqual(self.engine.advance(1,future)["renewed"],0)
        self.engine.stop(1,first["id"])
        result=self.engine.advance(1,future+dt.timedelta(days=10))
        self.assertEqual((result["scored"],result["renewed"]),(1,0))
        self.assertEqual(self.engine.overview(1)["tracks"],[])
    def test_validation_and_commands(self):
        for horizon in (1,7.1,True,0,365):
            with self.assertRaises(ResearchError):self.issue(horizon)
        with self.assertRaises(ResearchError):self.engine.issue(1,"AAA",7,"global",NOW)
        research=type("Research",(),{"provider":self.provider})()
        self.assertIn("Experimental forecast",handle(self.store,None,1,"/forecast AAA@XNGS 7",NOW,research=research))
        self.assertIn("pending",handle(self.store,None,1,"/forecasts",NOW,research=research))
        self.assertIn("Checked 0",handle(self.store,None,1,"/evaluate",NOW,research=research))

if __name__=="__main__":unittest.main()
