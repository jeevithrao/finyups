import datetime as dt
import unittest
from urllib.parse import urlparse, parse_qs
from research import (Instrument, Series, TwelveData, Research, ResearchError, months_ago, metrics,
                      select_window, compare_windows, convert_inr, annual_facts, bond_math, price_report, financial_ratios, valuation_scenario, SEC, filings_report)
from finyups import Store, handle

END=dt.date(2026,12,30)
A=Instrument("AAA","Fixture A","NASDAQ","XNGS","USD","United States","Common Stock")
B=Instrument("BBB","Fixture B","NSE","XNSE","INR","India","Common Stock")

def series(asset, factor=1.0, start=dt.date(2025,12,30), end=END):
    dates=[start+dt.timedelta(days=i) for i in range((end-start).days+1)]
    return Series(asset,tuple((day,(100+i)*factor) for i,day in enumerate(dates) if day.weekday()<5))

class Provider:
    def search(self, q, market="global"):
        return [A,B]
    def resolve(self, q, market="global"):
        return A if q.startswith("AAA") else B
    def history(self, asset, end):
        return series(asset,end=end)
    def fx(self, currency, end):
        return series(Instrument(currency+"/INR","FX","","","INR","","Forex"),factor=.8,end=end)

class ResearchTests(unittest.TestCase):
    def test_calendar_month(self):
        self.assertEqual(months_ago(dt.date(2024,3,31),1),dt.date(2024,2,29))
    def test_drawdown_and_return(self):
        pts=((dt.date(2026,1,1),100),(dt.date(2026,1,2),110),(dt.date(2026,1,3),88),(dt.date(2026,1,4),99))
        self.assertAlmostEqual(metrics(pts)["return"],-.01)
        self.assertAlmostEqual(metrics(pts)["drawdown"],-.2)
        self.assertIsNone(metrics(pts)["volatility"])
    def test_no_partial_period(self):
        s=series(A,start=dt.date(2026,11,1))
        self.assertIsNone(select_window(s,12))
        self.assertIsNotNone(select_window(s,1))
    def test_compare_exact_endpoints(self):
        first, second=series(A,start=dt.date(2025,12,20)),series(B,2,start=dt.date(2025,12,20))
        dates=second.points[:-1]
        start,end,results=compare_windows([first,Series(B,dates)],requested_end=END)
        self.assertEqual(end,dates[-1][0])
        self.assertEqual(start,dt.date(2025,12,29))
        self.assertAlmostEqual(results[0]["return"],results[1]["return"])
    def test_short_comparison_rejected(self):
        short=series(B,start=dt.date(2026,11,1))
        with self.assertRaisesRegex(ResearchError,"shared history"):
            compare_windows([series(A),short],requested_end=END)
    def test_fx_alignment_and_coverage(self):
        a=series(A)
        fx=Series(Instrument("USD/INR","FX","","","INR","","Forex"),tuple((d,80) for d,_ in a.points))
        converted=convert_inr(a,fx)
        self.assertAlmostEqual(converted.points[0][1],a.points[0][1]*80)
        wrong=Series(Instrument("JPY/INR","FX","","","INR","","Forex"),fx.points)
        with self.assertRaises(ResearchError): convert_inr(a,wrong)
        with self.assertRaises(ResearchError): convert_inr(a,Series(fx.instrument,fx.points[:2]))
    def test_provider_identity_and_data(self):
        def getter(url):
            path=urlparse(url).path
            q=parse_qs(urlparse(url).query)
            if path.endswith("symbol_search"):
                return {"data":[{"symbol":"AAA","instrument_name":"Fixture A","exchange":"NASDAQ","mic_code":"XNGS","currency":"USD","country":"United States","instrument_type":"Common Stock"}]}
            self.assertEqual(q["mic_code"],["XNGS"])
            self.assertEqual(q["adjust"],["splits"])
            return {"meta":{"symbol":"AAA","mic_code":"XNGS","exchange":"NASDAQ","currency":"USD"},"values":[{"datetime":"2026-12-30","close":"110"},{"datetime":"2026-12-29","close":"100"},{"datetime":"2026-12-28","close":"NaN"}]}
        provider=TwelveData("fixture",getter)
        asset=provider.resolve("AAA@XNGS")
        hist=provider.history(asset,END)
        self.assertEqual(len(hist.points),2)
        self.assertEqual(hist.points[0][1],100)
    def test_provider_rejects_wrong_exchange(self):
        p=TwelveData("fixture",lambda url:{"meta":{"symbol":"AAA","mic_code":"XNSE","currency":"USD"},"values":[]})
        with self.assertRaisesRegex(ResearchError,"exchange"): p.history(A,END)
    def test_ambiguous_listing(self):
        p=TwelveData("fixture",lambda url:{"data":[{"symbol":"AAA","exchange":"NASDAQ","mic_code":"XNGS"},{"symbol":"AAA","exchange":"NSE","mic_code":"XNSE"}]})
        with self.assertRaisesRegex(ResearchError,"Multiple listings"): p.resolve("AAA","india")
        self.assertEqual(p.resolve("AAA@XNSE").mic,"XNSE")
    def test_missing_credentials(self):
        with self.assertRaisesRegex(ResearchError,"not configured"): TwelveData("").search("AAA")
    def test_key_not_leaked(self):
        p=TwelveData("SECRET",lambda url:{"status":"error","code":403,"message":"SECRET"})
        with self.assertRaises(ResearchError) as exc: p.search("AAA")
        self.assertNotIn("SECRET",str(exc.exception))
    def test_sec_period_matching(self):
        def record(value,end="2025-12-31",start="2025-01-01",filed="2026-02-01"):
            return {"val":value,"start":start,"end":end,"filed":filed,"form":"10-K"}
        payload={"entityName":"Fixture","facts":{"us-gaap":{
            "RevenueFromContractWithCustomerExcludingAssessedTax":{"units":{"USD":[record(100),record(999,filed="2028-02-01")]}},
            "NetIncomeLoss":{"units":{"USD":[record(10),record(90,end="2024-12-31",start="2024-01-01")]}},
            "Assets":{"units":{"USD":[record(200)]}},
            "Liabilities":{"units":{"USD":[record(20,end="2024-12-31",start="2024-01-01")]}}
        }}}
        result=annual_facts(payload,END)
        self.assertEqual(result["values"],{"Revenue":100,"Net income":10,"Assets":200})
    def test_dcf_and_sensitivity(self):
        # A constant perpetual FCFE of 10 discounted at 10% is worth 100 regardless of forecast length.
        result=valuation_scenario(10,0,10,0,5)
        self.assertAlmostEqual(result["value"],100)
        self.assertGreater(result["sensitivity"][0][1][1],result["sensitivity"][2][1][1])
        self.assertGreater(result["sensitivity"][1][1][2],result["sensitivity"][1][1][0])
        self.assertIsNone(valuation_scenario(10,0,.4,.2,5)["sensitivity"][0][1][1])
        for bad in ((10,0,10,10,5),(0,0,10,2,5),(10,0,10,2,1.5)):
            with self.assertRaises(ResearchError):valuation_scenario(*bad)
    def test_fiscal_history_and_ratios(self):
        def row(value,year,tag):
            end=f"{year}-12-31";filed=f"{year+1}-02-01"
            return {"val":value,"start":f"{year}-01-01","end":end,"filed":filed,"form":"10-K"}
        tags={"RevenueFromContractWithCustomerExcludingAssessedTax":(100,120),"NetIncomeLoss":(10,18),
              "NetCashProvidedByUsedInOperatingActivities":(15,24),"PaymentsToAcquirePropertyPlantAndEquipment":(5,8),
              "PaymentsOfDividends":(4,5),"StockholdersEquity":(50,70)}
        data={"entityName":"Example","facts":{"us-gaap":{tag:{"units":{"USD":[row(a,2024,tag),row(b,2025,tag)]}} for tag,(a,b) in tags.items()}}}
        latest=annual_facts(data,END);prior=annual_facts(data,END,before=latest["period"])
        result=financial_ratios(latest,prior)
        self.assertAlmostEqual(result["Revenue growth (YoY)"],.2)
        self.assertAlmostEqual(result["Return on average equity"],.3)
        self.assertAlmostEqual(result["Free cash flow proxy"],16)
        self.assertAlmostEqual(result["Cash dividend coverage"],3.2)
        prior["tags"]["Revenue"]="A different reporting tag"
        self.assertIsNone(financial_ratios(latest,prior)["Revenue growth (YoY)"])
        latest["values"].pop("Capital expenditure")
        self.assertIsNone(financial_ratios(latest,prior)["Cash dividend coverage"])
        latest["url"]="https://example.test";latest["history"]=[prior]
        self.assertIn("Annual history",filings_report(latest))
    def test_bond_par_and_discount(self):
        self.assertAlmostEqual(bond_math(1000,1000,6,5,2)["ytm"],.06)
        self.assertGreater(bond_math(900,1000,6,5,2)["ytm"],.06)
        self.assertLess(bond_math(1100,1000,6,5,2)["ytm"],.06)
        self.assertAlmostEqual(bond_math(100,100,0,1,1)["ytm"],0,places=7)
        with self.assertRaises(ResearchError): bond_math(100,100,6,1.2,2)
    def test_report_and_telegram_command(self):
        r=Research(provider=Provider())
        st=Store(":memory:"); st.register(1)
        now=dt.datetime(2027,1,1,18,tzinfo=dt.timezone.utc)
        msg=handle(st,None,1,"/research AAA@XNGS",now,r)
        self.assertIn("dividends excluded",msg)
        self.assertIn("insufficient history",msg)
        msg=handle(st,None,1,"/compareinr AAA@XNGS, BBB@XNSE",now,r)
        self.assertIn("INR-converted",msg)
        self.assertIn("Shared endpoints",msg)
    def test_stale_price_warning(self):
        text=price_report(series(A),END+dt.timedelta(days=20))
        self.assertIn("WARNING",text)

if __name__=="__main__":
    unittest.main()
