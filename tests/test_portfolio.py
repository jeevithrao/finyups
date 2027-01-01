import datetime as dt
import unittest
import tempfile
from pathlib import Path
from decimal import Decimal
from finyups import Store, Article, handle, make_brief, monitor_once, process_update, rank
from portfolio import Tracker, ResearchError, matches
from research import Instrument, Series
UTC=dt.timezone.utc
NOW=dt.datetime(2027,1,1,18,tzinfo=UTC)
END=dt.date(2026,12,30)
IN=Instrument("BBB","Fixture B","NSE","XNSE","INR","India","Common Stock")
US=Instrument("AAA","Fixture A","NASDAQ","XNGS","USD","United States","Common Stock")
FX=Instrument("USD/INR","FX","","","INR","","Forex")
class Provider:
    def resolve(self,ref,market="global"):
        if ref=="BBB@XNSE": return IN
        if ref=="AAA@XNGS": return US
        raise ResearchError("Unknown listing")
    def history(self,asset,end,years=1):
        return Series(asset,((END-dt.timedelta(days=1),90.0),(END,100.0 if asset.currency=="INR" else 10.0)))
    def fx(self,currency,end):
        return Series(FX,((END-dt.timedelta(days=1),89.0),(END,90.0)))
class ResearchFixture:
    provider=Provider()
class News:
    sources=[{"name":"Fixture"}]
    def __init__(self,items): self.items=items
    def collect(self): return self.items,[]
class Telegram:
    def __init__(self,fail=False): self.sent=[]; self.fail=fail
    def send(self,chat,text):
        if self.fail: raise RuntimeError("fixture unavailable")
        self.sent.append((chat,text))
def article(title,age=1):
    return Article(title,"https://example.org/"+str(age),"Fixture","global",NOW-dt.timedelta(hours=age),2)
class Tests(unittest.TestCase):
    def setUp(self):
        self.store=Store(":memory:");self.store.register(1);self.store.register(2)
        self.t=Tracker(self.store.db,ResearchFixture())
    def call(self,cmd,arg,chat=1,now=NOW):
        return self.t.handle(chat,cmd,arg,now)
    def test_fifo_realized_and_basis(self):
        self.call("buy","real BBB@XNSE 10 50 INR 1 10")
        self.call("buy","real BBB@XNSE 5 80 INR 1 5")
        self.call("sell","real BBB@XNSE 12 100 INR 1 6")
        s=self.t.ledger(1,"real");p=s.positions["BBB@XNSE"]
        self.assertEqual(p.quantity,Decimal(3))
        self.assertEqual(p.basis,Decimal(243))
        self.assertEqual(s.disposed_basis,Decimal(672))
        self.assertEqual(s.realised,Decimal(522))
        self.assertEqual(self.t.ledger(2,"real").positions,{})
    def test_rollback_and_undo(self):
        self.call("buy","real BBB@XNSE 1 50 INR 1 0")
        with self.assertRaisesRegex(ResearchError,"exceeds"): self.call("sell","real BBB@XNSE 2 60 INR 1 0")
        self.assertEqual(len(self.t.rows(1,"real")),1)
        id=self.t.rows(1,"real")[0]["id"]
        with self.assertRaises(ResearchError): self.call("undo",f"real {id}",chat=2)
        self.call("undo",f"real {id}")
        self.assertEqual(self.t.rows(1,"real"),[])
    def test_paper_cash_separation(self):
        with self.assertRaisesRegex(ResearchError,"Insufficient"): self.call("buy","paper BBB@XNSE 1 50 INR 1 0")
        self.call("fund","paper 1000")
        self.call("buy","paper AAA@XNGS 1 5 USD 90 10")
        self.call("received","paper AAA@XNGS 20")
        self.call("sell","paper AAA@XNGS 0.5 10 USD 90 5")
        state=self.t.ledger(1,"paper")
        self.assertEqual(state.cash,Decimal(1005))
        self.assertEqual(state.realised,Decimal(215))
        self.assertEqual(state.dividends,Decimal(20))
        self.assertEqual(self.t.ledger(1,"real").positions,{})
        with self.assertRaises(ResearchError): self.call("withdraw","paper 2000")
    def test_date_and_currency(self):
        self.call("buy","real BBB@XNSE 1 50 INR 1 0 2026-06-01")
        with self.assertRaisesRegex(ResearchError,"chronological"): self.call("buy","real BBB@XNSE 1 50 INR 1 0 2026-05-01")
        with self.assertRaisesRegex(ResearchError,"Currency differs"): self.call("buy","real BBB@XNSE 1 50 USD 90 0")
        with self.assertRaises(ResearchError): self.call("buy","real BBB@XNSE NaN 50 INR 1 0")
        with self.assertRaises(ResearchError): self.call("buy","real BBB@XNSE 1 50 INR 2 0")
    def test_valuation_and_partial(self):
        self.call("buy","real BBB@XNSE 2 50 INR 1 0")
        self.call("buy","real AAA@XNGS 1 5 USD 90 0")
        result=self.call("portfolio","real")
        self.assertIn("Total marked value: INR 1,100.00",result)
        self.assertIn("Unrealized P/L: INR 550.00",result)
        self.call("buy","real UNKNOWN@XNSE 1 100 INR 1 0")
        result=self.call("portfolio","real")
        self.assertIn("Partial marked value (2/3)",result)
        self.assertIn("Portfolio-wide P/L/NAV withheld",result)
        self.assertNotIn("Total marked value",result)
    def test_news_no_portfolio_and_focus(self):
        items=[article("BBB quarterly results"),article("International bond news",2)]
        news=News(items)
        text,_=make_brief(self.store,news,1,NOW,tracker=self.t)
        self.assertIn("no portfolio required",text)
        self.call("buy","real BBB@XNSE 2 50 INR 1 0")
        self.call("follow","international bond")
        text,selected=make_brief(self.store,news,1,NOW,tracker=self.t)
        self.assertIn("Real portfolio snapshot",text)
        self.assertEqual(len(selected),2)
        self.assertIn("BBB",self.t.focus(1))
        self.assertFalse(matches("chairperson meeting","air"))
    def test_alert_after_observed_date_and_ack(self):
        past=NOW-dt.timedelta(days=5)
        self.call("alert","BBB@XNSE INR above 100",now=past)
        self.call("alert","BBB@XNSE INR below 100",now=NOW)
        hits=self.t.due_alerts(1,NOW)
        self.assertEqual(len(hits),1)
        telegram=Telegram(True)
        monitor_once(self.store,News([]),telegram,self.t,[1],NOW,True)
        self.assertEqual(len(self.t.due_alerts(1,NOW)),1)
        telegram=Telegram()
        monitor_once(self.store,News([]),telegram,self.t,[1],NOW,True)
        self.assertEqual(len(telegram.sent),1)
        self.assertEqual(self.t.due_alerts(1,NOW),[])
        self.assertIn("triggered",self.call("alerts",""))
    def test_alert_unavailable_status(self):
        self.call("alert","UNKNOWN@XNSE INR above 100")
        self.assertEqual(self.t.due_alerts(1,NOW),[])
        self.assertIn("Unavailable: Unknown listing",self.call("alerts",""))
    def test_followups_history_and_cap(self):
        self.call("follow","central bank")
        previous=article("Central bank signals policy rate change",28)
        self.t.archive(1,[previous],NOW)
        items=[article("Central bank signals policy rate change ahead",1)]+[article(f"Central bank decision {i}",i+2) for i in range(5)]
        selected=self.t.follow_candidates(1,items,NOW)
        self.assertEqual(len(selected),3)
        self.assertIn("Possibly related earlier headline",self.t.follow_text(1,selected,NOW))
        t=Telegram(True);monitor_once(self.store,News(items),t,self.t,[1],NOW)
        self.assertEqual(len(self.t.follow_candidates(1,items,NOW)),3)
        t=Telegram();monitor_once(self.store,News(items),t,self.t,[1],NOW)
        self.assertEqual(len(t.sent),1)
        self.assertEqual(self.t.follow_candidates(1,items,NOW),[])
        self.assertEqual(self.t.follows(2),[])
        self.assertTrue(self.store.seen(1,NOW))
    def test_pause_suppresses_monitor(self):
        self.call("follow","central bank")
        self.store.pause(1,True)
        t=Telegram()
        monitor_once(self.store,News([article("Central bank meets")]),t,self.t,[1],NOW)
        self.assertEqual(t.sent,[])
    def test_journal_and_intro(self):
        self.call("journal","real BBB@XNSE Test investment thesis")
        self.assertIn("Test investment thesis",self.call("journals","real"))
        self.assertNotIn("Test investment thesis",self.call("journals","real",chat=2))
        self.assertIn("You don't need a portfolio",handle(self.store,News([]),1,"/start",NOW))
    def test_telegram_mutation_not_replayed_after_send_failure(self):
        update={"update_id":100,"message":{"chat":{"id":1,"type":"private"},"text":"/buy real BBB@XNSE 1 50 INR 1 0"}}
        with self.assertRaises(RuntimeError):
            process_update(self.store,News([]),Telegram(True),[1],update,NOW,tracker=self.t)
        self.assertEqual(len(self.t.rows(1,"real")),1)
        process_update(self.store,News([]),Telegram(),[1],update,NOW,tracker=self.t)
        self.assertEqual(len(self.t.rows(1,"real")),1)
        self.assertEqual(self.store.offset(),101)
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"db"
            st=Store(p);st.register(1);t=Tracker(st.db,ResearchFixture())
            t.handle(1,"fund","paper 200",NOW);t.follow(1,"rates")
            st.db.close()
            st=Store(p);t=Tracker(st.db,ResearchFixture())
            self.assertEqual(t.ledger(1,"paper").cash,Decimal(200))
            self.assertEqual(t.follows(1),["rates"])
            st.db.close()

if __name__=="__main__": unittest.main()
