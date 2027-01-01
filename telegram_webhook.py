"""Configure or remove the Cloudflare webhook locally without exposing secrets."""
import argparse
import getpass
import http.client
import ipaddress
import json
import re
import socket
import ssl
import urllib.error
import urllib.request
import urllib.parse

from briefing_bridge import worker_origin
from setup_finyups import config, ROOT, validate

class WebhookError(Exception):
    """Only contains bounded, sanitized diagnostic text."""

def safe_description(value, *secrets):
    text = str(value or "")
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    # Do not expose token-shaped values, URLs, long opaque keys or control chars.
    text = re.sub(r"https?://\S+", "[URL]", text)
    text = re.sub(r"\b\d+:[A-Za-z0-9_-]+", "[redacted]", text)
    text = re.sub(r"[A-Za-z0-9_-]{32,}", "[redacted]", text)
    return re.sub(r"[\x00-\x1f\x7f]", " ", text)[:240]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class WebhookTelegram:
    """Dedicated setup client; no raw URL, headers, payload or traceback logging."""
    def __init__(self, token, opener=None):
        self.token = token
        self.opener = opener or urllib.request.build_opener(NoRedirect())

    def call(self, method, **params):
        if method not in ("getWebhookInfo", "setWebhook", "deleteWebhook"):
            raise WebhookError("Unsupported setup operation.")
        secret = params.get("secret_token", "")
        def rejected(payload, status=None):
            desc = safe_description(payload.get("description"), self.token, secret)
            code = payload.get("error_code", status)
            code = code if isinstance(code, int) else ""
            return WebhookError(f"Telegram {method} rejected (code {code}): {desc or 'No diagnostic description.'}")
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/{method}", data=json.dumps(params).encode(),
                  headers={"Content-Type":"application/json"})
            with self.opener.open(req, timeout=45) as res:
                payload = json.loads(res.read(16384))
            if not isinstance(payload, dict):
                raise WebhookError("Unexpected Telegram response.")
            if not payload.get("ok"):
                raise rejected(payload)
            return payload["result"]
        except urllib.error.HTTPError as err:
            try:
                payload = json.loads(err.read(16384))
                if isinstance(payload, dict):
                    raise rejected(payload, err.code)
            except WebhookError:
                raise
            except Exception:
                pass
            raise WebhookError(f"Telegram {method} HTTP error {err.code}.") from None
        except (TimeoutError, socket.timeout):
            raise WebhookError(f"Telegram {method} timed out. Check status before retrying.") from None
        except urllib.error.URLError as err:
            reason = err.reason
            label = ("TLS certificate/handshake failure" if isinstance(reason, ssl.SSLError)
                     else "timeout" if isinstance(reason, TimeoutError)
                     else "DNS resolution failure" if isinstance(reason, socket.gaierror)
                     else "network connection failure")
            raise WebhookError(f"Telegram {method}: {label}. Check status before retrying.") from None
        except WebhookError:
            raise
        except Exception:
            raise WebhookError(f"Telegram {method}: unexpected response or connection failure.") from None

def verified_worker_ip(origin):
    """Resolve a public IPv4 address, verify HTTPS/SNI and the exact Worker health response."""
    host = urllib.parse.urlsplit(worker_origin(origin)).hostname
    try:
        addresses = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        raise WebhookError("Your computer could not resolve the Worker hostname either. Wait for DNS or check the hostname.") from None
    context = ssl.create_default_context()
    for addr in sorted({entry[4][0] for entry in addresses}):
        if not ipaddress.IPv4Address(addr).is_global:
            continue
        try:
            with socket.create_connection((addr,443),timeout=8) as raw:
                with context.wrap_socket(raw,server_hostname=host) as secure:
                    secure.sendall(f"GET /health HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii"))
                    result = http.client.HTTPResponse(secure)
                    result.begin()
                    if result.status == 200 and result.read(128).strip() == b"FinYups cloud beta":
                        return addr
        except (OSError, http.client.HTTPException):
            continue
    raise WebhookError("No locally resolved public IPv4 address passed the HTTPS certificate and Worker health check.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["install","status","remove"])
    p.add_argument("--pin-dns",action="store_true",help="Temporary DNS fallback for install; verifies Worker HTTPS before pinning.")
    args=p.parse_args()
    if args.pin_dns and args.mode!="install":p.error("--pin-dns applies only to install")
    try:
        values=config(ROOT/".env")
        validate(values,worker=True)
        bot=WebhookTelegram(values["TELEGRAM_BOT_TOKEN"])
        info=bot.call("getWebhookInfo")
        active=bool(info.get("url"))
        if args.mode=="status":
            print("Webhook installed." if active else "No webhook installed.")
            pending=info.get("pending_update_count")
            if isinstance(pending,int):
                print(f"Pending Telegram updates: {pending}")
            if info.get("last_error_message"):
                print("Last delivery error:",safe_description(info["last_error_message"],bot.token))
            return 0
        if args.mode=="remove":
            if input("Remove webhook and allow local polling again? Type YES: ").strip().upper()!="YES":return 1
            bot.call("deleteWebhook",drop_pending_updates=False)
            print("Webhook removed; pending Telegram updates preserved.")
            return 0
        origin=worker_origin(input("Cloudflare HTTPS workers.dev origin: ").strip())
        secret=getpass.getpass("Telegram webhook secret (not your bot token): ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}",secret):raise ValueError("Invalid secret.")
        if input(("A webhook is already configured. Replace it? " if active else "Stop local polling first. Install webhook? ")+"Type YES: ").strip().upper()!="YES":
            print("Cancelled; webhook not changed.")
            return 1
        options = {}
        if args.pin_dns:
            address = verified_worker_ip(origin)
            print(f"Verified Worker HTTPS at {address}. This is a temporary fixed-address fallback.")
            options["ip_address"] = address
        bot.call("setWebhook",url=origin+"/telegram",secret_token=secret,allowed_updates=["message"],max_connections=1,drop_pending_updates=False,**options)
        print("Webhook installed. Send /start in Telegram and verify the response.")
        return 0
    except WebhookError as exc:
        print(str(exc))
        return 1
    except Exception as exc:
        print(f"Webhook setup failed ({type(exc).__name__}). Check the local configuration and Worker origin.")
        return 1

if __name__=="__main__":
    raise SystemExit(main())
