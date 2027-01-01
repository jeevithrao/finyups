"""Optional authenticated connection from scheduled news to private D1 profiles."""
import json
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
                 headers={"Authorization": "Bearer "+self.secret, "Content-Type": "application/json"})
            with self.opener.open(req, timeout=15) as res:
                payload = res.read(65537)
                if len(payload)>65536: raise ValueError("Response too large")
                return json.loads(payload) if data is None else None
        except Exception:
            raise RuntimeError("Cloud bridge unavailable.") from None
    def profiles(self, chats):
        data = self.request("/internal/settings")
        if set(data["chats"]) != {str(x) for x in chats}:
            raise ValueError("Cloud and GitHub allowlists differ.")
        settings = {x: {"market":None,"paused":False,"watches":[]} for x in chats}
        for row in data["profiles"]:
            chat = int(row["chat"])
            if chat not in settings or row["market"] not in [None,*MARKETS] or row["paused"] not in (0,1):
                raise ValueError("Invalid cloud profile.")
            settings[chat].update(market=row["market"], paused=bool(row["paused"]))
        for row in data["watches"]:
            chat, term = int(row["chat"]), row["term"]
            if chat not in settings or not isinstance(term,str) or not 1<=len(term)<=80 or len(settings[chat]["watches"])>=30:
                raise ValueError("Invalid cloud watchlist.")
            settings[chat]["watches"].append(term)
        return settings
    def snapshot(self, chat, text):
        self.request("/internal/briefing", {"chat":str(chat),"body":text[:3700]})
