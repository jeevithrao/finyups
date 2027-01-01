import datetime as dt
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from finyups import Article
from scheduled_brief import briefing, deliver, label_for, settings

NOW = dt.datetime(2027, 1, 3, 19, 0, tzinfo=ZoneInfo("Asia/Kolkata"))

class FakeNews:
    sources = [{"name": "Fixture"}, {"name": "Second"}]
    def __init__(self, failed=()):
        self.failed = list(failed)
    def collect(self):
        return [Article("India company results", "https://example.org/1", "Fixture", "india",
                        NOW.astimezone(dt.timezone.utc)-dt.timedelta(hours=1), 2),
                Article("Older bond news", "https://example.org/2", "Fixture", "global",
                        NOW.astimezone(dt.timezone.utc)-dt.timedelta(days=4), 2)], self.failed

class FakeTelegram:
    def __init__(self, invalid=None, fail=None):
        self.invalid = invalid
        self.fail = fail
        self.calls = []
        self.sent = []
    def call(self, method, **params):
        self.calls.append((method, params))
        return {"type": "group" if params["chat_id"] == self.invalid else "private"}
    def send(self, chat, text):
        if chat == self.fail:
            raise RuntimeError("sensitive upstream error")
        self.sent.append((chat, text))

class ScheduledTests(unittest.TestCase):
    def test_exact_schedule_mapping(self):
        for cron, label in (("30 2 * * *", "morning"), ("30 12 * * *", "evening"), ("30 13 * * 0", "weekly")):
            self.assertEqual(label_for("schedule", cron), label)
        self.assertEqual(label_for("workflow_dispatch"), "manual")
        with self.assertRaises(ValueError):
            label_for("push", "30 2 * * *")

    def test_config(self):
        self.assertEqual(settings({"TELEGRAM_BOT_TOKEN": "123:fixture", "TELEGRAM_CHAT_IDS": "5,7"}),
                         ("123:fixture", {5, 7}, "global"))
        for values in ({}, {"TELEGRAM_BOT_TOKEN": "bad", "TELEGRAM_CHAT_IDS": "5"},
                       {"TELEGRAM_BOT_TOKEN": "123:fixture", "TELEGRAM_CHAT_IDS": "-5"}):
            with self.assertRaises(ValueError):
                settings(values)

    def test_general_and_weekly_freshness(self):
        text, ok, total = briefing(FakeNews(["Second"]), "india", "morning", NOW)
        self.assertIn("no portfolio required", text)
        self.assertIn("India company results", text)
        self.assertNotIn("Older bond news", text)
        self.assertEqual((ok,total), (1,2))
        weekly, _, _ = briefing(FakeNews(), "global", "weekly", NOW)
        self.assertIn("Older bond news", weekly)

    def test_private_recipients_only_and_no_polling(self):
        bot = FakeTelegram()
        with patch("builtins.print"):
            self.assertEqual(deliver(FakeNews(), bot, {7,5}, "global", "manual", NOW), 0)
        self.assertEqual([call[0] for call in bot.calls], ["getChat", "getChat"])
        self.assertEqual([item[0] for item in bot.sent], [5,7])
        bad = FakeTelegram(invalid=7)
        with self.assertRaises(RuntimeError):
            deliver(FakeNews(), bad, {5,7}, "global", "manual", NOW)
        self.assertEqual(bad.sent, [])

    def test_partial_delivery_failure(self):
        bot = FakeTelegram(fail=5)
        with patch("builtins.print") as output:
            self.assertEqual(deliver(FakeNews(), bot, {5,7}, "global", "manual", NOW), 1)
        self.assertEqual([item[0] for item in bot.sent], [7])
        self.assertNotIn("sensitive", str(output.call_args))

    def test_all_feeds_failed_reported(self):
        class Offline(FakeNews):
            def collect(self):
                return [], ["Fixture", "Second"]
        bot = FakeTelegram()
        with patch("builtins.print"):
            self.assertEqual(deliver(Offline(), bot, {5}, "global", "morning", NOW), 1)
        self.assertIn("Feeds responding: 0/2", bot.sent[0][1])
        self.assertIn("No verified", bot.sent[0][1])

    def test_portfolio_and_income_focus_preserve_general_news(self):
        class Personal(FakeNews):
            def collect(self):
                base=NOW.astimezone(dt.timezone.utc)-dt.timedelta(hours=1)
                return [Article(title,"https://example.org/"+str(i),"Fixture","global",base,2)
                        for i,title in enumerate(["AAPL announces results","cat food company report","Bond yields change","General markets update","Inflation report"])],[]
        text,_,_=briefing(Personal(),"global","morning",NOW,holdings=["AAPL@XNGS","CAT@XNGS"],income_focus=True)
        self.assertIn("Holding ticker match: AAPL@XNGS",text)
        self.assertNotIn("Holding ticker match: CAT@XNGS",text)
        self.assertIn("Income topic",text)
        self.assertIn("General markets update",text)
        text,_,_=briefing(Personal(),"global","morning",NOW)
        self.assertIn("no portfolio required",text)
        self.assertNotIn("Holding ticker match",text)

    def test_followed_news_and_seen_exclusion(self):
        news=FakeNews()
        article=news.collect()[0][0]
        msg,_,_,keys,topics=briefing(news,"india","morning",NOW,follows={"company":"Earlier company headline"},detail=True)
        self.assertIn("Followed topic: company",msg)
        self.assertIn("Earlier matched headline: Earlier company headline",msg)
        self.assertEqual(keys,[article.key])
        self.assertEqual(topics[0]["term"],"company")
        text,_,_,keys,_=briefing(news,"india","morning",NOW,seen=[article.key],detail=True)
        self.assertNotIn(article.title,text)
        self.assertEqual(keys,[])
