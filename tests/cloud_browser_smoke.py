"""Hosted dashboard UI smoke using only synthetic local records."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]

def main():
    temp=tempfile.TemporaryDirectory()
    key,cert=Path(temp.name)/"key.pem",Path(temp.name)/"cert.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    child=subprocess.Popen(["node",str(ROOT/"cloudflare/browser_fixture.mjs")],stdout=subprocess.PIPE,text=True,env={**os.environ,"FIXTURE_KEY":str(key),"FIXTURE_CERT":str(cert)})
    try:
        cfg=json.loads(child.stdout.readline())
        with sync_playwright() as p:
            opts={"args":["--no-sandbox"]}
            if os.getenv("CHROMIUM_PATH"):opts["executable_path"]=os.environ["CHROMIUM_PATH"]
            browser=p.chromium.launch(**opts)
            page=browser.new_page(viewport={"width":390,"height":844},reduced_motion="reduce",ignore_https_errors=True)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(cfg["origin"]+"/app")
            page.locator("#code").fill(cfg["code"])
            page.get_by_role("button",name="Connect securely").click()
            page.locator("#workspace").wait_for(state="visible")
            expect(page.locator("#report")).to_contain_text("Market: global")
            page.locator("#command").fill("/buy paper AAPL@XNGS 1 100 USD 80 0")
            page.locator("#confirm").check()
            page.get_by_role("button",name="Run command").click()
            expect(page.locator("#result")).to_contain_text("Recorded in paper book")
            page.get_by_role("button",name="Practice holdings",exact=True).click()
            expect(page.locator("#report")).to_contain_text("AAPL@XNGS")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("button",name="Sign out").click()
            page.locator("#login").wait_for(state="visible")
            assert not errors,errors
            browser.close()
    finally:
        child.terminate()
        child.wait(timeout=5)
        temp.cleanup()

if __name__=="__main__":main()
