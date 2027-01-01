import datetime as dt
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from dashboard import Dashboard, handler_for
from http.server import HTTPServer
from finyups import Article, Store
from research import Instrument, Series, ResearchError, Research

UTC=dt.timezone.utc
NOW=dt.datetime(2027,1,1,18,tzinfo=UTC)
END=dt.date(2026,12,30)
A=Instrument("AAA","Fixture A","NASDAQ","XNGS","USD","United States","Common Stock")
B=Instrument("BBB","Fixture B","NSE","XNSE","INR","India","Common Stock")
F=Instrument("USD/INR","FX","","","INR","","Forex")
class Provider:
    key="fixture"
    def search(self,q,market): return [A,B]
    def resolve(self,ref,market="global"):
        if ref=="AAA@XNGS": return A
        if ref=="BBB@XNSE": return B
        raise ResearchError("Unknown listing")
    def history(self,asset,end,years=6):
        points=tuple((END-dt.timedelta(days=i),100+(800-i)*.1) for i in range(800,-1,-1))
        return Series(asset,points)
    def fx(self,currency,end):
        return Series(F,tuple((END-dt.timedelta(days=i),90.0) for i in range(800,-1,-1)))
class Sec: agent=""
class ResearchFixture: provider=Provider(); sec=Sec(); handle=Research.handle
class News:
    sources=[{"name":"Fixture"}]
    def collect(self):
        return [Article("Global market news","https://example.org/news","Fixture","global",NOW-dt.timedelta(hours=1),2)],[]
class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=str(Path(self.tmp.name)/"db.sqlite")
        self.app=Dashboard(self.db,research=ResearchFixture(),news=News(),clock=lambda:NOW)
    def tearDown(self): self.tmp.cleanup()
    def test_state_and_general_news_without_holdings(self):
        state=self.app.dispatch("/api/state")
        self.assertEqual(state["real"]["holdings"],0)
        self.assertEqual(state["budget"],900)
        self.assertEqual(state["profile"],"local dashboard")
        self.assertEqual(len(self.app.dispatch("/api/news")["articles"]),1)
        self.assertIn("category",self.app.dispatch("/api/news")["articles"][0])
    def test_research_and_compare(self):
        self.assertEqual(self.app.dispatch("/api/search",{"query":"Fixture"})["results"][0]["ref"],A.ref)
        data=self.app.dispatch("/api/research",{"ref":A.ref})
        self.assertEqual(data["asset"]["ref"],A.ref)
        self.assertIn("dividends excluded",data["report"])
        self.assertGreater(len(data["series"]),300)
        cmp=self.app.dispatch("/api/compare",{"refs":[A.ref,B.ref],"inr":True})
        self.assertEqual(cmp["series"][0]["points"][0][1],100)
        self.assertEqual(cmp["series"][0]["currency"],"INR")
    def test_forecast_and_benchmark(self):
        response=self.app.dispatch("/api/forecast",{"ref":A.ref,"horizon":7})
        self.assertEqual(response["forecast"]["status"],"pending")
        self.assertEqual(self.app.dispatch("/api/forecasts")["counts"],{"pending":1})
        self.assertEqual(self.app.dispatch("/api/evaluate")["result"]["checked"],0)
        fid=response["forecast"]["id"]
        self.assertEqual(len(self.app.dispatch("/api/forecasttrack",{"id":fid})["tracks"]),1)
        self.assertEqual(self.app.dispatch("/api/forecaststop",{"id":fid})["tracks"],[])
        comparison=self.app.dispatch("/api/compare",{"refs":[A.ref,B.ref],"months":3,"benchmark":1})
        self.assertEqual(comparison["benchmark"],B.ref)
        self.assertIsNone(comparison["series"][0]["excess_return"])
        comparison=self.app.dispatch("/api/compare",{"refs":[A.ref,B.ref],"months":3,"benchmark":1,"inr":True})
        self.assertAlmostEqual(comparison["series"][0]["excess_return"],0)
        self.assertEqual(comparison["months"],3)
    def test_income_and_manual_book(self):
        r=self.app.dispatch("/api/income",{"monthly":900,"yield":6,"years":5,"reinvest":True})
        self.assertEqual(r["result"]["contributed"],54000)
        self.assertGreater(r["result"]["balance"],54000)
        self.app.dispatch("/api/action",{"command":"fund","arg":"paper 1000"})
        self.app.dispatch("/api/action",{"command":"buy","arg":"paper BBB@XNSE 1 100 INR 1 5"})
        p=self.app.dispatch("/api/portfolio",{"book":"paper"})
        self.assertEqual(p["cash"],"895")
        self.assertEqual(len(p["positions"]),1)
        self.assertEqual(self.app.dispatch("/api/portfolio",{"book":"real"})["positions"],[])
        self.assertIn("PAPER ledger",p["report"])
    def test_dashboard_profile_isolated(self):
        s=Store(self.db);s.register(123);s.set_budget(123,777);s.db.close()
        self.assertEqual(self.app.dispatch("/api/state")["budget"],900)
        self.app.dispatch("/api/action",{"command":"budget","arg":"850"})
        telegram=Dashboard(self.db,chat=123,research=ResearchFixture(),news=News(),clock=lambda:NOW)
        self.assertEqual(telegram.dispatch("/api/state")["budget"],777)
    def test_valuation_action(self):
        result=self.app.dispatch("/api/action",{"command":"value","arg":"10 0 10 0 5"})
        self.assertIn("100.00",result["text"])
        self.assertIn("Sensitivity",result["text"])
    def test_reject_invalid_actions(self):
        with self.assertRaises(ResearchError):self.app.dispatch("/api/action",{"command":"exec","arg":"anything"})
        with self.assertRaises(ResearchError):self.app.dispatch("/api/compare",{"refs":["A"]})
    def test_http_security_and_static_assets(self):
        server=HTTPServer(("127.0.0.1",0),handler_for(self.app))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        port=server.server_port
        def request(method,path,headers=None,data=None):
            conn=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
            conn.request(method,path,body=data,headers=headers or {})
            r=conn.getresponse();body=r.read();code=r.status;conn.close();return code,body
        try:
            code,body=request("GET","/")
            self.assertEqual(code,200);self.assertIn(self.app.token.encode(),body)
            self.assertEqual(request("GET","/app.js")[0],200)
            self.assertEqual(request("GET","/motion.js")[0],200)
            self.assertEqual(request("GET","/fonts/space-grotesk-regular.ttf")[0],200)
            self.assertEqual(request("GET","/fonts/space-grotesk-bold.ttf")[0],200)
            self.assertEqual(request("GET","/fonts/OFL.txt")[0],200)
            self.assertEqual(request("GET","/api/state")[0],403)
            self.assertEqual(request("GET","/api/state",{"X-FinYups-Session":self.app.token})[0],200)
            self.assertEqual(request("GET","/",{"Host":"evil.example"})[0],403)
            headers={"X-FinYups-Session":self.app.token,"Content-Type":"application/json","Origin":"https://evil.example"}
            self.assertEqual(request("POST","/api/action",headers,json.dumps({"command":"budget","arg":"400"}))[0],403)
            headers["Origin"]=f"http://127.0.0.1:{port}"
            self.assertEqual(request("POST","/api/action",headers,json.dumps({"command":"budget","arg":"400"}))[0],200)
            self.assertEqual(self.app.dispatch("/api/state")["budget"],400)
            self.assertEqual(request("GET","/../README.md")[0],404)
        finally:server.shutdown();thread.join();server.server_close()

    def test_cloud_snapshot_opt_in_and_local_state_separate(self):
        from unittest.mock import Mock
        from briefing_bridge import Bridge
        before=self.app.dispatch("/api/state")
        self.assertFalse(before["cloud_readonly"])
        with self.assertRaises(ResearchError):
            self.app.dispatch("/api/cloudsnapshot",{"section":"real"})
        bridge=Mock(spec=Bridge)
        bridge.read_cloud.return_value={"section":"real","asof":"2027-01-01T00:00:00Z","text":"Cloud fixture"}
        self.app.cloud_bridge=bridge
        self.app.cloud_chat=123
        self.assertTrue(self.app.dispatch("/api/state")["cloud_readonly"])
        self.assertEqual(self.app.dispatch("/api/cloudsnapshot",{"section":"real"})["text"],"Cloud fixture")
        bridge.read_cloud.assert_called_once_with(123,"real")
        self.assertEqual(self.app.dispatch("/api/state")["real"],before["real"])

if __name__=="__main__":unittest.main()
