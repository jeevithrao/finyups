import unittest
from unittest.mock import patch
from briefing_bridge import Bridge, worker_origin
from test_scheduled_brief import FakeNews, FakeTelegram, NOW
from scheduled_brief import deliver

class BridgeTests(unittest.TestCase):
    def test_secure_origin_and_opt_in(self):
        self.assertIsNone(Bridge.from_env({}))
        self.assertEqual(worker_origin("https://finyups.account.workers.dev/"),"https://finyups.account.workers.dev")
        for u in ("http://finyups.account.workers.dev","https://evil.com","https://finyups.account.workers.dev/path","https://a.b.workers.dev@evil.com"):
            with self.assertRaises(ValueError): worker_origin(u)
        with self.assertRaises(ValueError): Bridge.from_env({"FINYUPS_WORKER_URL":"https://a.b.workers.dev"})
    def test_allowlist_and_pause(self):
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        payload={"chats":["5","7"],"profiles":[{"chat":"5","market":"india","paused":1}],"watches":[{"chat":"7","term":"bond"}]}
        with patch.object(bridge,"request",return_value=payload):
            self.assertTrue(bridge.profiles({5,7})[5]["paused"])
            with self.assertRaises(ValueError): bridge.profiles({5})
            bot=FakeTelegram()
            with patch("builtins.print"):
                self.assertEqual(deliver(FakeNews(),bot,{5,7},"global","manual",NOW,bridge),0)
            self.assertEqual([x[0] for x in bot.sent],[7])
