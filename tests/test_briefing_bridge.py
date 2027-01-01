import unittest
from unittest.mock import patch, Mock
import urllib.error
import socket
from briefing_bridge import Bridge, worker_origin, BridgeError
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
        with patch.object(bridge,"request",return_value=payload), patch.object(bridge,"notify",return_value=True) as notify:
            self.assertTrue(bridge.profiles({5,7})[5]["paused"])
            with self.assertRaises(ValueError): bridge.profiles({5})
            bot=FakeTelegram()
            with patch("builtins.print"):
                self.assertEqual(deliver(FakeNews(),bot,{5,7},"global","manual",NOW,bridge),0)
            self.assertEqual(bot.sent,[])
            self.assertEqual(notify.call_count,1)
            self.assertEqual(notify.call_args.args[0],7)

    def test_diagnostics_no_secret_leak(self):
        opener=Mock()
        bridge=Bridge("https://a.b.workers.dev","a"*40,opener)
        opener.open.side_effect=urllib.error.HTTPError("https://private.invalid",403,"secret hidden",{},None)
        with self.assertRaisesRegex(BridgeError,"HTTP 403") as err:
            bridge.profiles({5})
        self.assertNotIn("private.invalid",str(err.exception))
        opener.open.side_effect=urllib.error.URLError(socket.gaierror("private DNS"))
        with self.assertRaisesRegex(BridgeError,"DNS resolution failure"):
            bridge.profiles({5})

    def test_marked_worker_vs_edge_rejection(self):
        opener=Mock()
        bridge=Bridge("https://a.b.workers.dev","a"*40,opener)
        for marker, message in [("missing-header","did not receive"),("rejected","received a header"),(None,"No FinYups auth marker")]:
            headers={"X-FinYups-Bridge-Result":marker} if marker else {}
            opener.open.side_effect=urllib.error.HTTPError("https://private.invalid",403,"irrelevant",headers,None)
            with self.assertRaisesRegex(BridgeError,message):
                bridge.profiles({5})

    def test_curl_transport_uses_stdin_not_args(self):
        from subprocess import CompletedProcess
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        with patch("briefing_bridge.shutil.which",return_value="/bin/curl"), patch("briefing_bridge.subprocess.run") as run:
            run.return_value=CompletedProcess([],0,b'{"chats":["5"],"profiles":[],"watches":[]}\n200\n',b'')
            self.assertIn(5,bridge.profiles({5}))
            self.assertNotIn("a"*40,str(run.call_args.args))
            self.assertIn(b"X-FinYups-Bridge-Secret: "+b"a"*40,run.call_args.kwargs["input"])
            self.assertNotIn("--insecure",run.call_args.args[0])
            run.return_value=CompletedProcess([],0,b'OK\n200\n',b'')
            bridge.snapshot(5,'quoted "message"\nline')
            self.assertIn(b"data-binary",run.call_args.kwargs["input"])
            run.return_value=CompletedProcess([],0,b'FinYups bridge authentication rejected\n403\n',b'')
            with self.assertRaisesRegex(BridgeError,"received a header"):bridge.profiles({5})
            run.return_value=CompletedProcess([],6,b'',b'stderr sensitive')
            with self.assertRaisesRegex(BridgeError,"DNS resolution failure"):bridge.profiles({5})

    def test_notification_result_requires_confirmation(self):
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        for result, expected in [({"delivered":True,"paused":False},True),({"delivered":False,"paused":True},False)]:
            with patch.object(bridge,"request",return_value=result):
                self.assertEqual(bridge.notify(5,"message"),expected)
        with patch.object(bridge,"request",return_value={}):
            with self.assertRaises(BridgeError):bridge.notify(5,"message")

    def test_forecast_evaluation_independent_of_delivery(self):
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        payload={"chats":["5","7"],"profiles":[{"chat":"5","market":"india","paused":1}],"watches":[]}
        with patch.object(bridge,"request",return_value=payload), patch.object(bridge,"notify",return_value=True) as notify, patch.object(bridge,"evaluate",side_effect=BridgeError("unavailable")) as evaluate:
            with patch("builtins.print"):
                self.assertEqual(deliver(FakeNews(),FakeTelegram(),{5,7},"global","manual",NOW,bridge,evaluate=True),0)
            notify.assert_called_once()
            evaluate.assert_called_once_with(7)

    def test_forecast_result_verified(self):
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        with patch.object(bridge,"request",return_value={"state":"scored"}) as request:
            self.assertEqual(bridge.evaluate(5),"scored")
            request.assert_called_once_with("/bridge/v1/evaluate",{"chat":"5"})
        with patch.object(bridge,"request",return_value={"state":"unknown"}):
            with self.assertRaises(BridgeError):bridge.evaluate(5)

    def test_private_holding_preferences_and_cloud_snapshot(self):
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        payload={"chats":["5"],"profiles":[],"watches":[],"preferences":[{"chat":"5","portfolio_focus":1,"income_focus":0}],"holdings":[{"chat":"5","listing":"AAPL@XNGS"}]}
        with patch.object(bridge,"request",return_value=payload):
            prefs=bridge.profiles({5})[5]
            self.assertEqual(prefs["holdings"],["AAPL@XNGS"])
            self.assertFalse(prefs["income_focus"])
            payload["holdings"][0]["chat"]="7"
            with self.assertRaises(ValueError):bridge.profiles({5})
        snapshot={"section":"real","text":"Private report","asof":"2027-01-01T00:00:00Z"}
        with patch.object(bridge,"request",return_value=snapshot) as request:
            self.assertEqual(bridge.read_cloud(5,"real"),snapshot)
            request.assert_called_once_with("/bridge/v1/read",{"chat":"5","section":"real"})
            with self.assertRaises(BridgeError):bridge.read_cloud(5,"buy")

    def test_advanced_maintenance_and_verified_filing_claim(self):
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        row={"listing":"AAPL@XNGS","ticker":"AAPL","venue":"Nasdaq","claimed_at":"2027-01-01T00:00:00Z"}
        with patch.object(bridge,"request",return_value={"request":row}):
            self.assertEqual(bridge.claim_filing(5),row)
        with patch.object(bridge,"request",return_value={"state":"renewed"}):
            self.assertEqual(bridge.maintenance(5,"renew"),"renewed")
            with self.assertRaises(BridgeError):bridge.maintenance(5,"alerts")
        with patch.object(bridge,"request",return_value={"state":"saved"}) as request:
            bridge.finish_filing(5,row,"ready","Report")
            self.assertEqual(request.call_args.args[1]["claimed_at"],row["claimed_at"])
    def test_seen_payload_only_with_optional_metadata(self):
        bridge=Bridge("https://a.b.workers.dev","a"*40)
        with patch.object(bridge,"request",return_value={"delivered":True,"paused":False}) as request:
            bridge.notify(5,"message",["a"*64],[{"term":"apple","title":"Apple news"}])
            self.assertEqual(request.call_args.args[1]["keys"],["a"*64])
