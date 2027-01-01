"""Optional local Chromium/Playwright browser smoke test (fixtures, no credentials)."""
import os
import sys
import tempfile
import threading
from pathlib import Path
from http.server import HTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dashboard import Dashboard, handler_for
from test_dashboard import ResearchFixture, News, NOW
from playwright.sync_api import sync_playwright, expect

def main():
    with tempfile.TemporaryDirectory() as tmp:
        app=Dashboard(str(Path(tmp)/"db.sqlite"),research=ResearchFixture(),news=News(),clock=lambda:NOW)
        server=HTTPServer(("127.0.0.1",0),handler_for(app))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        screenshots=os.getenv("FINYUPS_SCREENSHOTS")
        try:
            with sync_playwright() as p:
                options={"args":["--no-sandbox"]}
                if os.getenv("CHROMIUM_PATH"): options["executable_path"]=os.environ["CHROMIUM_PATH"]
                browser=p.chromium.launch(**options)
                page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1,reduced_motion="no-preference")
                errors=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.get_by_text("Global market news",exact=True).wait_for()
                assert page.locator("#home-budget").inner_text().startswith("₹")
                expect(page.locator("html")).to_have_attribute("data-theme","dark")
                expect(page.locator("html")).to_have_attribute("data-motion","on")
                page.mouse.move(1150,250)
                page.wait_for_function("parseFloat(document.documentElement.style.getPropertyValue('--pointer-x')) > 75")
                if screenshots:
                    Path(screenshots).mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(Path(screenshots)/"overview.png"),full_page=True,animations="disabled")
                page.locator("#motion-toggle").click()
                expect(page.locator("html")).to_have_attribute("data-motion","off")
                page.locator("#theme-toggle").click()
                expect(page.locator("html")).to_have_attribute("data-theme","light")
                if screenshots:page.screenshot(path=str(Path(screenshots)/"daylight.png"),full_page=True)
                page.locator("#theme-toggle").click()
                page.emulate_media(reduced_motion="reduce")
                expect(page.locator("#motion-toggle")).to_be_disabled()
                page.emulate_media(reduced_motion="no-preference")
                page.locator("nav [data-page=guide]").click();page.get_by_role("heading",name="Getting started",exact=True).wait_for()
                page.locator("nav [data-page=research]").click()
                page.locator("#search-form input").fill("Fixture")
                page.locator("#search-form button").click()
                page.get_by_text("Fixture A",exact=True).wait_for()
                page.locator("#search-results button").first.click()
                expect(page.locator("#research-report")).to_contain_text("Historical price returns (dividends excluded)",timeout=10000)
                page.locator("#demo-research").click()
                assert "Synthetic" in page.locator("#research-caption").inner_text()
                if screenshots: page.screenshot(path=str(Path(screenshots)/"research.png"),full_page=True)
                page.locator("#value-form input[name=cash]").fill("10")
                page.locator("#value-form input[name=growth]").fill("0")
                page.locator("#value-form input[name=discount]").fill("10")
                page.locator("#value-form input[name=terminal]").fill("0")
                page.locator("#value-form button[type=submit]").click()
                expect(page.locator("#value-output")).to_contain_text("100.00",timeout=10000)
                page.locator("nav [data-page=forecast]").click()
                page.locator("#forecast-form input[name=ref]").fill("AAA@XNGS")
                page.locator("#forecast-form button[type=submit]").click()
                expect(page.locator("#forecast-result")).to_contain_text("Recorded #",timeout=10000)
                expect(page.locator("#forecast-table")).to_contain_text("pending",timeout=10000)
                page.locator("#forecast-table").get_by_role("button",name="Auto-renew",exact=True).click()
                expect(page.locator("#forecast-table")).to_contain_text("Stop renewal",timeout=10000)
                page.locator("#forecast-table").get_by_role("button",name="Stop renewal",exact=True).click()
                expect(page.locator("#forecast-table")).to_contain_text("Auto-renew",timeout=10000)
                page.locator("#forecast-evaluate").click()
                expect(page.locator("#forecast-status")).to_contain_text("Checked 0",timeout=10000)
                page.locator("nav [data-page=compare]").click()
                page.locator("#compare-form input[name=first]").fill("AAA@XNGS");page.locator("#compare-form input[name=second]").fill("BBB@XNSE")
                page.locator("#compare-form button").click()
                page.locator("#compare-table").get_by_text("AAA@XNGS",exact=True).wait_for()
                page.locator("nav [data-page=income]").click()
                expect(page.locator("#income-monthly")).to_contain_text("₹",timeout=10000)
                assert "₹" in page.locator("#income-capital").inner_text()
                if screenshots: page.screenshot(path=str(Path(screenshots)/"income.png"),full_page=True)
                page.locator("nav [data-page=portfolio]").click()
                page.locator("[data-book=paper]").click()
                page.locator("#trade-action").select_option("fund");page.locator("#trade-form input[name=amount]").fill("1000")
                page.locator("#trade-form button[type=submit]").click()
                expect(page.locator("#trade-output")).to_contain_text("Recorded paper fund",timeout=10000)
                page.locator("#trade-action").select_option("buy")
                page.locator("#trade-form input[name=ref]").fill("BBB@XNSE")
                page.locator("#trade-form input[name=quantity]").fill("2")
                page.locator("#trade-form input[name=price]").fill("100")
                page.locator("#trade-form input[name=fees]").fill("5")
                page.locator("#trade-form button[type=submit]").click()
                page.locator("#holdings-table").get_by_text("BBB@XNSE",exact=True).wait_for()
                if screenshots:
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=str(Path(screenshots)/"portfolio.png"),full_page=True)
                page.locator("nav [data-page=news]").click()
                page.locator("#follow-form input").fill("global market")
                page.locator("#follow-form button").click()
                page.locator("#follow-list").get_by_text("global market",exact=True).wait_for()
                page.locator("nav [data-page=settings]").click()
                page.locator("#budget-form input").fill("750")
                page.locator("#budget-form button").click()
                expect(page.locator("#settings-output")).to_contain_text("750",timeout=10000)
                page.locator("nav [data-page=overview]").click()
                assert "750" in page.locator("#home-budget").inner_text()
                page.set_viewport_size({"width":390,"height":844})
                page.wait_for_timeout(300)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+1"),"Mobile overflows horizontally"
                if screenshots:
                    expect(page.locator("#toast")).to_be_hidden(timeout=7000)
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=str(Path(screenshots)/"mobile.png"),full_page=True)
                assert not errors,errors
                browser.close()
                print("Browser smoke passed: onboarding, research, compare, income, portfolio, follow, settings, mobile layout.")
        finally:
            server.shutdown();thread.join();server.server_close()
if __name__=="__main__":main()
