"""Optional authenticated connection from scheduled news to private D1 profiles."""
import json
import socket
import ssl
import re
import urllib.error
import urllib.parse
import urllib.request

from finyups import MARKETS

def worker_origin(value):
    url = urllib.parse.urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.netloc != url.hostname
            or not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev", url.hostname)
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("Use the exact deployed HTTPS workers.dev origin.")
    return f"https://{url.hostname}"

class BridgeError(RuntimeError):
    """Safe predefined diagnostics for CI and local checks."""

class BridgeConfigError(ValueError):
    """Safe predefined bridge configuration error."""

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Bridge:
    def __init__(self, origin, secret, opener=None):
        self.origin = worker_origin(origin)
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", secret):
            raise ValueError("Invalid bridge secret.")
        self.secret = secret
        self.opener = opener or urllib.request.build_opener(NoRedirect())
    @classmethod
    def from_env(cls, env):
        origin = env.get("FINYUPS_WORKER_URL", "").strip()
        secret = env.get("FINYUPS_BRIDGE_SECRET", "").strip()
        if not origin and not secret:
            return None
        return cls(origin, secret)
    def request(self, route, data=None):
        try:
            req = urllib.request.Request(self.origin+route, data=None if data is None else json.dumps(data).encode(),
                 headers={"X-FinYups-Bridge-Secret": self.secret, "Content-Type": "application/json"})
            with self.opener.open(req, timeout=15) as res:
                payload = res.read(65537)
                if len(payload)>65536: raise ValueError("Response too large")
                return json.loads(payload) if data is None else None
        except urllib.error.HTTPError as exc:
            status = exc.code
            hint = {401:"Check bridge authentication.",403:"Check FINYUPS_BRIDGE_SECRET in GitHub matches BRIEFING_BRIDGE_SECRET in Cloudflare.",404:"Check Worker URL and deployed version.",429:"Cloudflare quota or rate limit.",503:"Check Cloudflare D1 binding, allowlist and Worker logs."}.get(status,"Check Worker health and deployment.")
            if status == 403:
                marker = exc.headers.get("X-FinYups-Bridge-Result") if exc.headers else None
                if marker == "missing-header":
                    hint = "FinYups Worker did not receive its authentication header."
                elif marker == "rejected":
                    hint = "FinYups Worker received a header but rejected it. Verify the deployed BRIEFING_BRIDGE_SECRET."
                else:
                    hint = "No FinYups auth marker received. Check deployed Worker version or Cloudflare edge policy."
            raise BridgeError(f"Cloud bridge HTTP {status} on {route}. {hint}") from None
        except urllib.error.URLError as exc:
            reason = exc.reason
            category = ("DNS resolution failure" if isinstance(reason,socket.gaierror)
                        else "TLS failure" if isinstance(reason,ssl.SSLError)
                        else "request timeout" if isinstance(reason,TimeoutError)
                        else "network connection failure")
            raise BridgeError(f"Cloud bridge {category} on {route}.") from None
        except TimeoutError:
            raise BridgeError(f"Cloud bridge request timed out on {route}.") from None
        except Exception:
            raise BridgeError(f"Cloud bridge invalid response on {route}.") from None
    def profiles(self, chats):
        data = self.request("/bridge/v1/settings")
        if set(data["chats"]) != {str(x) for x in chats}:
            raise BridgeConfigError("Cloud and GitHub Telegram allowlists differ. Check TELEGRAM_CHAT_IDS on both services.")
        settings = {x: {"market":None,"paused":False,"watches":[]} for x in chats}
        for row in data["profiles"]:
            chat = int(row["chat"])
            if chat not in settings or row["market"] not in [None,*MARKETS] or row["paused"] not in (0,1):
                raise BridgeConfigError("Invalid cloud profile.")
            settings[chat].update(market=row["market"], paused=bool(row["paused"]))
        for row in data["watches"]:
            chat, term = int(row["chat"]), row["term"]
            if chat not in settings or not isinstance(term,str) or not 1<=len(term)<=80 or len(settings[chat]["watches"])>=30:
                raise BridgeConfigError("Invalid cloud watchlist.")
            settings[chat]["watches"].append(term)
        return settings
    def snapshot(self, chat, text):
        self.request("/bridge/v1/briefing", {"chat":str(chat),"body":text[:3700]})

def main():
    import getpass
    import os
    from setup_finyups import config, ROOT, chat_ids
    try:
        values = config(ROOT/".env")
        chats = chat_ids(values["TELEGRAM_CHAT_IDS"])
        origin = input("Cloudflare Worker HTTPS origin: ").strip()
        secret = os.getenv("FINYUPS_BRIDGE_SECRET","").strip() or getpass.getpass("Cloudflare BRIEFING_BRIDGE_SECRET (not the webhook secret): ").strip()
        bridge = Bridge(origin,secret)
        prefs = bridge.profiles(chats)
        print(f"PASS: bridge authenticated and {len(prefs)} private chat profile(s) matched. No messages sent.")
        return 0
    except (BridgeError,BridgeConfigError) as exc:
        print(str(exc))
    except Exception:
        print("Bridge check failed: verify URL, local allowlist and bridge secret format.")
    return 1

if __name__=="__main__":
    raise SystemExit(main())
