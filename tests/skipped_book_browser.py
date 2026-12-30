"""Synthetic desktop/mobile browser checks of real taken/skipped source view."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
def total(n,done,won,lost,r):return dict(setups=n,finished=done,won=won,lost=lost,r=r)
auto={"taken":total(1,1,1,0,1.2),"skipped":total(2,1,0,1,-.5),
      "rows":[dict(time=1800000000,side="BUY",market="XAUUSD",strategy="Auto proof",status="TARGET",r=1.2,taken=True,**{"from":"paper"})],
      "prices_private":True}
gold={"taken":total(1,0,0,0,None),"skipped":total(2,0,0,0,None),
      "rows":[dict(time=1800000060,side="SELL",strategy="Gold proof",status="watching",r=None,taken=False)],
      "note":"Modeled candidate only; no fills.","coverage":{"current":3,"legacy":31,"publication_status":{"published":1,"pending":2},"outcome_status":{"watching":3}},
      "legacy":{"taken":total(8,8,0,8,-8.3),"skipped":total(23,22,4,18,-12.3),"scope":"old assumed entry"},"prices_private":True}
def run(browser,width):
    page=browser.new_page(viewport={"width":width,"height":780})
    errors=[];requests=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def route(r):
        u=r.request.url
        if "/api/skipped?book=" in u:
            selected=u.rsplit("=",1)[1];requests.append(selected)
            return r.fulfill(json=gold if selected=="gold" else auto)
        if u.startswith("http://hazway-test.invalid/skipped"):
            return r.fulfill(content_type="text/html",body=(ROOT/"skipped.html").read_text())
        r.abort()
    page.route("**/*",route)
    page.goto("http://hazway-test.invalid/skipped?book=gold")
    expect(page.locator("#gold")).to_have_attribute("aria-pressed","true")
    expect(page.locator("#rows")).to_contain_text("Gold proof")
    expect(page.locator("#rows")).not_to_contain_text("Auto proof")
    expect(page.locator("#t")).to_have_text("—")
    expect(page.locator("#evidence")).to_contain_text("Modeled candidate")
    expect(page.locator("#evidence")).to_contain_text("31 legacy records")
    expect(page.locator("#evidence")).to_contain_text("Legacy assumed-entry research")
    expect(page.locator("#evidence")).to_contain_text("-12.3R")
    page.locator("#auto").click()
    expect(page.locator("#rows")).to_contain_text("Auto proof")
    expect(page.locator("#rows")).not_to_contain_text("Gold proof")
    expect(page.locator("#t")).to_have_text("+1.2R")
    expect(page.locator("#desc")).to_contain_text("not combined account P&L")
    assert requests==["gold","auto"] and not errors,(requests,errors)
    page.close();print("PASS",width,"separate Gold and Auto evidence")

if __name__=="__main__":
    with sync_playwright() as p:
        exe=os.environ.get("HAZVIEW_CHROMIUM")
        b=p.chromium.launch(**({"executable_path":exe} if exe else {}),args=["--no-sandbox"])
        for width in (390,1280):run(b,width)
        b.close()
