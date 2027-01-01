import io
import json
import socket
import unittest
import urllib.error
from unittest.mock import Mock
from telegram_webhook import WebhookTelegram, WebhookError, safe_description

class WebhookTests(unittest.TestCase):
    def test_http_error_reports_sanitized_description(self):
        token="123:fakeToken"
        secret="a"*40
        opener=Mock()
        payload={"ok":False,"error_code":400,"description":"Bad Request: bad webhook: Failed to resolve host "+token+" "+secret+" https://secret.invalid/path"}
        opener.open.side_effect=urllib.error.HTTPError("https://api.telegram.org/bot"+token,400,"Bad Request",{},io.BytesIO(json.dumps(payload).encode()))
        with self.assertRaises(WebhookError) as err:
            WebhookTelegram(token,opener).call("setWebhook",secret_token=secret)
        message=str(err.exception)
        self.assertIn("400",message)
        self.assertIn("Failed to resolve host",message)
        self.assertNotIn(token,message)
        self.assertNotIn(secret,message)
        self.assertNotIn("secret.invalid",message)
    def test_dns_failure(self):
        opener=Mock()
        opener.open.side_effect=urllib.error.URLError(socket.gaierror("private request"))
        with self.assertRaisesRegex(WebhookError,"DNS resolution failure"):
            WebhookTelegram("123:fixture",opener).call("getWebhookInfo")
    def test_safe_success(self):
        opener=Mock()
        opener.open.return_value.__enter__=Mock(return_value=io.BytesIO(b'{"ok":true,"result":{"url":""}}'))
        opener.open.return_value.__exit__=Mock(return_value=False)
        self.assertEqual(WebhookTelegram("123:fixture",opener).call("getWebhookInfo"),{"url":""})
    def test_controls_and_token_stripped(self):
        self.assertEqual(safe_description("test\n123:secret"),"test [redacted]")
