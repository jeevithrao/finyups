"""Optional authenticated connection from scheduled news to private D1 profiles."""
import json
import socket
import ssl
import os
import shutil
import subprocess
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
        self.opener = opener
    @classmethod
    def from_env(cls, env):
        origin = env.get("FINYUPS_WORKER_URL", "").strip()
        secret = env.get("FINYUPS_BRIDGE_SECRET", "").strip()
        if not origin and not secret:
            return None
        return cls(origin, secret)
    @staticmethod
    def http_error(status, route, marker=None):
        hint = {401:"Check bridge authentication.",403:"No FinYups auth marker received. Check deployed Worker version or Cloudflare edge policy.",404:"Check Worker URL and deployed version.",429:"Cloudflare quota or rate limit.",503:"Check Cloudflare D1 binding, allowlist and Worker logs."}.get(status,"Check Worker health and deployment.")
        if status == 403 and marker == "missing-header":
            hint = "FinYups Worker did not receive its authentication header."
        elif status == 403 and marker == "rejected":
            hint = "FinYups Worker received a header but rejected it. Verify the deployed BRIEFING_BRIDGE_SECRET."
        return BridgeError(f"Cloud bridge HTTP {status} on {route}. {hint}")

    def curl_request(self, route, data=None):
        # -q disables user curl config. Secrets and JSON travel through stdin,
        # not process arguments or logs. No redirect following or TLS bypass.
        binary = shutil.which("curl.exe" if os.name == "nt" else "curl")
        if not binary:
            raise BridgeError("curl is required for the Cloudflare bridge.")
        config_lines = [
            "header = "+json.dumps("X-FinYups-Bridge-Secret: "+self.secret),
            "header = "+json.dumps("Content-Type: application/json"),
        ]
        if data is not None:
            config_lines.append("data-binary = "+json.dumps(json.dumps(data, ensure_ascii=True)))
        try:
            result = subprocess.run(
                [binary,"-q","--config","-","--silent","--show-error","--proto","=https",
                 "--max-redirs","0","--connect-timeout","8","--max-time","20",
                 "--max-filesize","262144","--write-out","\n%{http_code}\n",
                 self.origin+route],
                input=("\n".join(config_lines)+"\n").encode("ascii"),
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25,check=False)
        except subprocess.TimeoutExpired:
            raise BridgeError(f"Cloud bridge request timed out on {route}.") from None
        except OSError:
            raise BridgeError("Could not run curl for the Cloudflare bridge.") from None
        if result.returncode:
            label={6:"DNS resolution failure",7:"connection failure",28:"request timeout",35:"TLS handshake failure",60:"TLS certificate verification failure",63:"response exceeded size cap"}.get(result.returncode,"transport failure")
            raise BridgeError(f"Cloud bridge {label} (curl {result.returncode}) on {route}.")
        try:
            payload, status_text, _ = result.stdout.rsplit(b"\n",2)
            status=int(status_text)
        except (ValueError,AttributeError):
            raise BridgeError(f"Cloud bridge invalid curl response on {route}.") from None
        if not 200<=status<300:
            # Do not log any response bodies. Fixed marker can be inferred
            # only from the exact application-generated rejection text.
            marker="rejected" if payload.strip()==b"FinYups bridge authentication rejected" else None
            raise self.http_error(status,route,marker)
        if len(payload)>262144:
            raise BridgeError(f"Cloud bridge response too large on {route}.")
        try:
            return json.loads(payload) if data is None or route in ("/bridge/v1/notify","/bridge/v1/evaluate","/bridge/v1/read","/bridge/v1/renew","/bridge/v1/alerts","/bridge/v1/filingclaim","/bridge/v1/filingfinish","/bridge/v1/marks") else None
        except (ValueError,UnicodeError):
            raise BridgeError(f"Cloud bridge invalid response on {route}.") from None

    def request(self, route, data=None):
        if route not in ("/bridge/v1/settings","/bridge/v1/briefing","/bridge/v1/notify","/bridge/v1/evaluate","/bridge/v1/read","/bridge/v1/renew","/bridge/v1/alerts","/bridge/v1/filingclaim","/bridge/v1/filingfinish","/bridge/v1/marks"):
            raise BridgeError("Unknown bridge route.")
        if self.opener is None:
            return self.curl_request(route,data)
        try:
            req = urllib.request.Request(self.origin+route, data=None if data is None else json.dumps(data).encode(),
                 headers={"X-FinYups-Bridge-Secret": self.secret, "Content-Type": "application/json"})
            with self.opener.open(req, timeout=15) as res:
                payload = res.read(262145)
                if len(payload)>262144: raise ValueError("Response too large")
                return json.loads(payload) if data is None or route in ("/bridge/v1/notify","/bridge/v1/evaluate","/bridge/v1/read","/bridge/v1/renew","/bridge/v1/alerts","/bridge/v1/filingclaim","/bridge/v1/filingfinish","/bridge/v1/marks") else None
        except urllib.error.HTTPError as exc:
            marker = exc.headers.get("X-FinYups-Bridge-Result") if exc.headers else None
            raise self.http_error(exc.code,route,marker) from None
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
        settings = {x: {"market":None,"paused":False,"watches":[],"holdings":[],"portfolio_focus":True,"income_focus":True,"follows":{},"seen":[]} for x in chats}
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
        for row in data.get("preferences",[]):
            chat = int(row["chat"])
            if chat not in settings or row["portfolio_focus"] not in (0,1) or row["income_focus"] not in (0,1):
                raise BridgeConfigError("Invalid cloud briefing preference.")
            settings[chat].update(portfolio_focus=bool(row["portfolio_focus"]),income_focus=bool(row["income_focus"]))
        for row in data.get("holdings",[]):
            chat, listing = int(row["chat"]), row["listing"]
            if (chat not in settings or not settings[chat]["portfolio_focus"] or not isinstance(listing,str)
                    or not re.fullmatch(r"[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}", listing)
                    or len(settings[chat]["holdings"])>=20):
                raise BridgeConfigError("Invalid cloud holding focus.")
            settings[chat]["holdings"].append(listing)
        for row in data.get("follows",[]):
            chat,term=int(row["chat"]),row["term"]
            title=row.get("last_title")
            if chat not in settings or not isinstance(term,str) or not 1<=len(term)<=80 or len(settings[chat]["follows"])>=20 or (title is not None and (not isinstance(title,str) or len(title)>160)):
                raise BridgeConfigError("Invalid cloud followed topic.")
            settings[chat]["follows"][term]=title
        for row in data.get("seen",[]):
            chat,key=int(row["chat"]),row["article"]
            if chat not in settings or not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{64}",key) or len(settings[chat]["seen"])>=20:
                raise BridgeConfigError("Invalid cloud news history.")
            settings[chat]["seen"].append(key)
        return settings
    def snapshot(self, chat, text):
        self.request("/bridge/v1/briefing", {"chat":str(chat),"body":text[:3700]})
    def read_cloud(self, chat, section):
        if section not in ("real","paper","income","paperincome","forecasts","brief","settings"):
            raise BridgeError("Invalid cloud snapshot section.")
        result=self.request("/bridge/v1/read", {"chat":str(chat),"section":section})
        if (not isinstance(result,dict) or result.get("section")!=section or not isinstance(result.get("text"),str)
                or len(result["text"])>4500 or not isinstance(result.get("asof"),str) or len(result["asof"])>40):
            raise BridgeError("Invalid cloud snapshot response.")
        return {"section":section,"text":result["text"],"asof":result["asof"]}
    def evaluate(self, chat):
        result = self.request("/bridge/v1/evaluate", {"chat":str(chat)})
        if result in ({"state":"none"},{"state":"scored"},{"state":"pending"},{"state":"paused"}):
            return result["state"]
        raise BridgeError("Cloud forecast evaluation result unconfirmed.")
    def maintenance(self, chat, task):
        states={"renew":{"none","renewed","pending","paused"},"alerts":{"none","checked","pending","matched","sent","paused"},"marks":{"none","checked","paused"}}
        if task not in states: raise BridgeError("Unknown maintenance task.")
        result=self.request("/bridge/v1/"+task, {"chat":str(chat)})
        if isinstance(result,dict) and result.get("state") in states[task]:return result["state"]
        raise BridgeError("Cloud maintenance result unconfirmed.")
    def claim_filing(self, chat):
        result=self.request("/bridge/v1/filingclaim",{"chat":str(chat)})
        if result=={"state":"paused"} or result=={"request":None}:return None
        row=result.get("request") if isinstance(result,dict) else None
        if not isinstance(row,dict) or not re.fullmatch(r"[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}",row.get("listing","")) or not re.fullmatch(r"[A-Za-z0-9.-]{1,30}",row.get("ticker","")) or row.get("venue") not in ("Nasdaq","NYSE") or not isinstance(row.get("claimed_at"),str) or len(row["claimed_at"])>40:
            raise BridgeError("Invalid filing request.")
        return row
    def finish_filing(self,chat,row,state,text):
        result=self.request("/bridge/v1/filingfinish",{"chat":str(chat),"listing":row["listing"],"claimed_at":row["claimed_at"],"state":state,"text":text[:3500]})
        if result!={"state":"saved"}:raise BridgeError("Filing report could not be saved.")
    def notify(self, chat, text, keys=None, topics=None):
        data={"chat":str(chat),"body":text[:3700]}
        if keys is not None:data.update(keys=keys,topics=topics or [])
        result=self.request("/bridge/v1/notify",data)
        if result=={"delivered":True,"paused":False}: return True
        if result=={"delivered":False,"paused":True}: return False
        raise BridgeError("Cloud notification result unconfirmed; check Telegram before retrying.")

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
