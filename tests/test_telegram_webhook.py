import io
import json
import socket
import unittest
import urllib.error
from unittest.mock import Mock, MagicMock, patch
from telegram_webhook import WebhookTelegram, WebhookError, safe_description, verified_worker_ip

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

    def test_pin_checks_tls_and_health(self):
        addresses=[(socket.AF_INET,socket.SOCK_STREAM,6,"",("1.1.1.1",443))]
        with patch("telegram_webhook.socket.getaddrinfo",return_value=addresses), patch("telegram_webhook.socket.create_connection") as connection, patch("telegram_webhook.ssl.create_default_context") as context, patch("telegram_webhook.http.client.HTTPResponse") as response:
            connection.return_value=MagicMock()
            context.return_value.wrap_socket.return_value=MagicMock()
            response.return_value.status=200
            response.return_value.read.return_value=b"FinYups cloud beta"
            self.assertEqual(verified_worker_ip("https://a.b.workers.dev"),"1.1.1.1")
            self.assertEqual(context.return_value.wrap_socket.call_args.kwargs["server_hostname"],"a.b.workers.dev")
            response.return_value.read.return_value=b"wrong"
            with self.assertRaises(WebhookError):
                verified_worker_ip("https://a.b.workers.dev")
    def test_pin_rejects_private_address(self):
        addresses=[(socket.AF_INET,socket.SOCK_STREAM,6,"",("127.0.0.1",443))]
        with patch("telegram_webhook.socket.getaddrinfo",return_value=addresses), patch("telegram_webhook.socket.create_connection") as connection:
            with self.assertRaises(WebhookError): verified_worker_ip("https://a.b.workers.dev")
            connection.assert_not_called()
