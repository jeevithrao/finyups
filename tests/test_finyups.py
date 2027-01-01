import datetime as dt
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo
from finyups import Article, Store, due_slots, parse_feed, rank, render, handle, make_brief, headline_context

UTC=dt.timezone.utc
NOW=dt.datetime(2027,1,1,12,tzinfo=UTC)
def article(title, market="global", age=1):
    return Article(title,"https://example.org/"+str(age),"Fixture",market,NOW-dt.timedelta(hours=age),2)

class FakeNews:
    sources=[{"name":"Fixture"}]
    def collect(self):
        return [article("Global bond rates"), article("India earnings","india",2)], []

class Tests(unittest.TestCase):
    def test_rss_and_atom(self):
        src={"name":"Fixture","market":"india","weight":2}
        rss=b'<rss><channel><item><title>Rates &amp; bonds</title><link>https://example.org/a</link><pubDate>Fri, 01 Jan 2027 10:00:00 GMT</pubDate></item><item><title>Undated</title></item></channel></rss>'
        self.assertEqual(parse_feed(rss,src)[0].title,"Rates & bonds")
        self.assertEqual(len(parse_feed(rss,src)),1)
        atom=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Rates</title><link href="https://example.org/b"/><updated>2027-01-01T10:00:00Z</updated></entry></feed>'
        self.assertEqual(parse_feed(atom,src)[0].url,"https://example.org/b")
    def test_rank_fresh_deduplicated(self):
        a=article("Global bond rates")
        self.assertEqual(rank([a,a,article("Old",age=500)],NOW),[a])
        self.assertEqual(rank([a],NOW,seen={a.key}),[])
        self.assertEqual(rank([a],NOW,query="missing"),[])
    def test_headline_context(self):
        a=article("Central bank interest rate decision","india")
        ctx=headline_context(a,"india",["central bank","unrelated"])
        self.assertEqual(ctx["category"],"Monetary policy")
        self.assertIn("Selected market",ctx["relevance"])
        self.assertIn("central bank",ctx["relevance"])
        self.assertNotIn("unrelated",ctx["relevance"])
    def test_market_focus(self):
        items=[article("Company results","us"),article("India results","india")]
        self.assertEqual(rank(items,NOW,"india")[0].market,"india")
    def test_no_portfolio_general(self):
        store=Store(":memory:")
        store.register(1)
        text, selected=make_brief(store,FakeNews(),1,NOW)
        self.assertIn("no portfolio required",text)
        self.assertEqual(len(selected),2)
    def test_watchlist_does_not_remove_general_news(self):
        store=Store(":memory:")
        store.register(1)
        handle(store,FakeNews(),1,"/watch India",NOW)
        text, selected=make_brief(store,FakeNews(),1,NOW)
        self.assertIn("watchlist focus",text)
        self.assertEqual(len(selected),2)
    def test_persistent_settings_and_delivery(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db.sqlite"
            st=Store(path); st.register(7); st.set_market(7,"us"); st.watch(7,"Treasury"); st.pause(7,True)
            a=article("Treasury bond"); st.record(7,"2027-01-01:morning",[a],NOW)
            st.db.close()
            st=Store(path)
            self.assertEqual(st.user(7)["market"],"us")
            self.assertTrue(st.user(7)["paused"])
            self.assertEqual(st.watches(7),["treasury"])
            self.assertTrue(st.delivered(7,"2027-01-01:morning"))
            self.assertIn(a.key,st.seen(7,NOW))
            st.db.close()
    def test_schedules_including_sunday(self):
        tz=ZoneInfo("Asia/Kolkata")
        self.assertEqual(list(due_slots(dt.datetime(2027,1,1,8,30,tzinfo=tz)))[0][1],"morning")
        self.assertEqual(list(due_slots(dt.datetime(2027,1,1,12,0,tzinfo=tz))),[])
        self.assertEqual({label for _,label in due_slots(dt.datetime(2027,1,3,19,10,tzinfo=tz))},{"evening","weekly"})
    def test_failure_is_visible(self):
        msg=render([],["Fixture"],NOW,"global","manual",1)
        self.assertIn("0/1",msg)
        self.assertIn("No verified",msg)

if __name__=="__main__":
    unittest.main()
