import datetime as dt
import tempfile
import sqlite3
import json
from unittest.mock import patch
import unittest
from pathlib import Path
from income import (scenario,target_capital,costs,max_order,dividend_rows,split_rows,
                    income_summary,Income,ResearchError,coverage_text,budget_value)
from research import Instrument,Series,annual_facts
from finyups import Store,handle

END=dt.date(2026,12,30)
NOW=dt.datetime(2027,1,1,18,tzinfo=dt.timezone.utc)
US=Instrument("AAA","Fixture","NASDAQ","XNGS","USD","United States","Common Stock")
IN=Instrument("BBB","Fixture","NSE","XNSE","INR","India","Common Stock")
START=dt.date(2023,12,29)
def series(a):
    return Series(a,tuple((START+dt.timedelta(days=i),100.0+i*.01) for i in range((END-START).days+1) if (START+dt.timedelta(days=i)).weekday()<5))
def event(year,amount):
    return (dt.date(year,6,1),amount)
EVENTS=(event(2024,1),event(2025,2),event(2026,3))
def payload(a, rows, name="dividends"):
    return {"meta":{"symbol":a.symbol,"mic_code":a.mic,"exchange":a.exchange,"currency":a.currency},name:rows}
class Provider:
    def resolve(self, ref, market): return US if ref.startswith("AAA") else IN
    def history(self,a,end): return series(a)
    def get(self, endpoint,**kwargs):
        a=US if kwargs["symbol"]=="AAA" else IN
        if endpoint=="dividends":
            return payload(a,[{"ex_date":d.isoformat(),"amount":v} for d,v in EVENTS])
        return payload(a,[],"splits")
class Sec:
    agent=""
class ResearchFixture:
    provider=Provider()
    sec=Sec()

class IncomeTests(unittest.TestCase):
    def test_scenario(self):
        r=scenario(900,6,1,False)
        self.assertEqual(r["balance"],10800)
        self.assertAlmostEqual(r["annual"],648)
        self.assertAlmostEqual(r["cash"],297)
        self.assertGreater(scenario(900,6,2,True)["balance"],21600)
        self.assertEqual(target_capital(1000,6),200000)
    def test_invalid(self):
        for value in ("NaN","inf","-1","1.2"):
            with self.assertRaises(ResearchError): budget_value(value)
        with self.assertRaises(ResearchError): scenario(900,6,1.5,False)
        with self.assertRaises(ResearchError): target_capital(1000,0)
    def test_groww_us_floor(self):
        r=costs("groww_us",10,90,0,0)
        self.assertEqual(r["commission"],90)
        self.assertAlmostEqual(r["gst"],16.2)
        self.assertAlmostEqual(r["total"],1006.2)
        r=costs("groww_us",10,90,2,50)
        self.assertGreater(r["total"],1006.2)
    def test_india_delivery_cap(self):
        self.assertAlmostEqual(costs("groww_in_nse",100,1,0,0)["commission"],2.5)
        self.assertEqual(costs("groww_in_nse",1000,1,0,0)["commission"],5)
        with self.assertRaises(ResearchError): costs("groww_in_nse",1000,90,0,0)
    def test_vested(self):
        self.assertAlmostEqual(costs("vested_us",100,90,0,0)["commission"],22.5)
        self.assertEqual(costs("vested_us",20000,90,0,0)["commission"],3150)
    def test_budget_fit(self):
        units,c=max_order("groww_in_nse",900,100,1,0,0)
        self.assertEqual(units,8)
        self.assertLessEqual(c["total"],900)
        self.assertEqual(max_order("groww_in_nse",100,100,1,0,0),(0,None))
        units,c=max_order("groww_us",900,350,90,0,0)
        self.assertGreater(units,0)
        self.assertLessEqual(c["total"],900)
        self.assertEqual(max_order("groww_us",100,350,90,0,0),(0,None))
    def test_dividend_identity_dates(self):
        rows=[{"ex_date":d.isoformat(),"amount":v} for d,v in EVENTS]
        self.assertEqual(dividend_rows(payload(US,rows),US,START,END),EVENTS)
        with self.assertRaises(ResearchError): dividend_rows(payload(IN,rows),US,START,END)
        with self.assertRaises(ResearchError): dividend_rows(payload(US,rows+[{"ex_date":"2026-06-01","amount":9}]),US,START,END)
        self.assertEqual(split_rows(payload(US,[{"date":"2025-01-01"}],"splits"),US,START,END),[dt.date(2025,1,1)])
    def test_yield_and_pattern(self):
        s=income_summary(series(US),EVENTS,True,[],END)
        self.assertAlmostEqual(s.yield_ratio,3/s.close)
        self.assertEqual(s.yearly,(3,2,1))
        self.assertEqual(s.pattern_score,100)
        decline=income_summary(series(US),(event(2024,4),event(2025,2),event(2026,1)),True,[],END)
        self.assertEqual(decline.pattern_score,60)
    def test_suppress_missing_split_and_history(self):
        for verified,splits in ((False,[]),(True,[dt.date(2025,1,1)])):
            s=income_summary(series(US),EVENTS,verified,splits,END)
            self.assertIsNone(s.yield_ratio)
            self.assertEqual(s.yearly,(None,None,None))
            self.assertIsNone(s.pattern_score)
        s=income_summary(series(US),(),True,[],END)
        self.assertIsNone(s.yield_ratio)
        self.assertIsNone(s.pattern_score)
        s=income_summary(series(US),(EVENTS[-1],),True,[],END)
        self.assertIsNotNone(s.yield_ratio)
        self.assertIsNone(s.pattern_score)
    def test_stale_price(self):
        with self.assertRaises(ResearchError): income_summary(series(US),EVENTS,True,[],END+dt.timedelta(days=8))
    def test_budget_migration_and_commands(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db"
            st=Store(path); st.register(1)
            self.assertEqual(st.budget(1),900)
            self.assertIn("750",handle(st,None,1,"/budget 750",NOW))
            st.db.close()
            st=Store(path)
            self.assertEqual(st.budget(1),750)
            self.assertIn("750.00",handle(st,None,1,"/incomeplan 6 5 cash",NOW,income=Income(ResearchFixture())))
            st.db.close()
    def test_old_database_migration(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"old.db"
            original=sqlite3.connect(db)
            original.execute("CREATE TABLE users(chat INTEGER PRIMARY KEY, market TEXT NOT NULL, paused INTEGER DEFAULT 0)")
            original.execute("INSERT INTO users VALUES(1,'india',1)")
            original.commit(); original.close()
            st=Store(db)
            self.assertEqual(st.user(1)["market"],"india")
            self.assertEqual(st.budget(1),900)
            st.set_budget(1,800)
            self.assertEqual(st.budget(1),800)
            st.db.close()
    def test_discover_configured_universe(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"universe.json"
            p.write_text(json.dumps({"india":["BBB@XNSE"]}))
            with patch.dict("os.environ",{"FINYUPS_UNIVERSE":str(p)}):
                inc=Income(ResearchFixture())
                self.assertIn("sample universe",inc.handle("discover","","india",NOW))
                with self.assertRaises(ResearchError): inc.handle("discover","","japan",NOW)
    def test_screen_and_report(self):
        inc=Income(ResearchFixture())
        result=inc.handle("screen","AAA@XNGS, BBB@XNSE","global",NOW,900)
        self.assertIn("Budget fit unknown",result)
        self.assertIn("One-share price within budget",result)
        self.assertIn("not risk-adjusted",result)
        report=inc.handle("dividends","AAA@XNGS","global",NOW)
        self.assertIn("ex-date (not payment date)",report)
        self.assertIn("100/100",report)
        self.assertIn("not available",report)
        affordable=inc.handle("afford","BBB@XNSE groww_in_nse 1 0 0","india",NOW,900)
        self.assertIn("Modeled maximum quantity",affordable)
    def test_fee_report_limitations(self):
        inc=Income(ResearchFixture())
        msg=inc.handle("fees","compare_us 500 90 1 50","us",NOW)
        self.assertIn("not total cost",msg.lower())
        self.assertIn("unknown",msg)
        self.assertIn("Groww",msg)
        self.assertIn("Vested",msg)
    def test_sec_annual_sources(self):
        def record(value): return {"val":value,"start":"2025-01-01","end":"2025-12-31","filed":"2026-02-01","form":"10-K"}
        payload={"entityName":"Fixture","facts":{"us-gaap":{k:{"units":{"USD":[record(v)]}} for k,v in {"NetIncomeLoss":100,"NetCashProvidedByUsedInOperatingActivities":120,"PaymentsOfDividends":40,"PaymentsToAcquirePropertyPlantAndEquipment":20}.items()}}}
        report=annual_facts(payload,END); report["url"]="https://data.sec.gov/test"
        class FixtureSEC:
            agent="fixture"
            def annual(self,t,v): return report
        class R: sec=FixtureSEC()
        result=coverage_text(R(),US,END)
        self.assertIn("+40.00%",result)
        self.assertIn("3.00x",result)
        self.assertIn("2.50x",result)

if __name__=="__main__": unittest.main()
