"""Configure or remove the Cloudflare webhook locally without exposing secrets."""
import argparse
import getpass
import re
from finyups import Telegram
from briefing_bridge import worker_origin
from setup_finyups import config, ROOT, validate

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["install","status","remove"])
    args=p.parse_args()
    try:
        values=config(ROOT/".env")
        validate(values,worker=True)
        bot=Telegram(values["TELEGRAM_BOT_TOKEN"])
        active=bool(bot.call("getWebhookInfo").get("url"))
        if args.mode=="status":
            print("Webhook installed." if active else "No webhook installed.")
            return 0
        if args.mode=="remove":
            if input("Remove webhook and allow local polling again? Type YES: ")!="YES":return 1
            bot.call("deleteWebhook",drop_pending_updates=False)
            print("Webhook removed; pending Telegram updates preserved.")
            return 0
        origin=worker_origin(input("Cloudflare HTTPS workers.dev origin: ").strip())
        secret=getpass.getpass("Telegram webhook secret (not your bot token): ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}",secret):raise ValueError("Invalid secret.")
        if input(("A webhook is already configured. Replace it? " if active else "Stop local polling first. Install webhook? ")+"Type YES: ")!="YES":return 1
        bot.call("setWebhook",url=origin+"/telegram",secret_token=secret,allowed_updates=["message"],max_connections=1,drop_pending_updates=False)
        print("Webhook installed. Send /start in Telegram and verify the response.")
        return 0
    except Exception as exc:
        print(f"Webhook setup failed ({type(exc).__name__}). Check the local configuration, Worker origin and Telegram access.")
        return 1

if __name__=="__main__":
    raise SystemExit(main())
