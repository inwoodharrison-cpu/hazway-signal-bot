"""Coach launcher and lot calculator in real Chromium. Prices and FX mocked; no orders."""
import os, time
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load, click_menu

def run(browser,w,h):
    page=browser.new_page(viewport={"width":w,"height":h},is_mobile=w<600,has_touch=w<600)
    age=[60];orders=[]
    def configure(p):
        p.on("request",lambda req:orders.append(req.url) if req.method=="POST" and "/api/" in req.url else None)
        p.route("**/quant/quotes",lambda r:r.fulfill(json={"GBPUSD":{"price":1.25,"prev":1.24,"time":time.time()-age[0]}}))
    errors=load(page,configure)
    if w<600:click_menu(page,"Trading coach")
    else:page.evaluate("Coach.open()")
    expect(page.locator(".cc-tool-card")).to_have_count(6)
    page.screenshot(path=f"/tmp/coach-home-{w}.png")
    assert page.locator("#dlg").bounding_box()["width"]<=w
    page.locator("[data-cc-tab=lots]").click()
    expect(page.locator("#lotResult")).to_contain_text("Enter account equity")
    expect(page.locator("#coach")).to_contain_text("All cash and profit shown in pounds")
    expect(page.locator("[data-lot=accountCcy]")).to_have_count(0)
    def fill(n,x):page.locator('[data-lot="'+n+'"]').fill(str(x))
    fill("equity",50);fill("riskPct",1);fill("distance",100)
    page.locator("#lotUseFx").click()
    expect(page.locator("#lotFxNote")).to_contain_text("indicative, not broker FX")
    expect(page.locator("#lotResult")).to_contain_text("0.00 lots")
    expect(page.locator("#lotResult")).to_contain_text("Below the broker minimum")
    expect(page.locator("#lotResult")).to_contain_text("£8.24")
    fill("equity",1000)
    expect(page.locator("#lotResult")).to_contain_text("0.01 lots")
    expect(page.locator("#lotResult")).to_contain_text("£8.24")
    page.locator("[data-pip='.01']").click();fill("distance",1000)
    expect(page.locator("#lotResult")).to_contain_text("0.01 lots")
    page.locator("[data-lot=stopMode]").select_option("prices");fill("entry",2750);fill("stop",2740)
    expect(page.locator("#lotResult")).to_contain_text("0.01 lots")
    page.locator("#lotSpecs summary").click();page.locator("[data-lot=method]").select_option("tick")
    fill("tickSize",.01);fill("tickLoss",.8)
    expect(page.locator("#lotResult")).to_contain_text("0.01 lots")
    fill("min",.02);expect(page.locator("#lotResult")).to_contain_text("Below the broker minimum")
    page.locator("[data-lot=method]").select_option("contract");fill("min",.01)
    age[0]=4000;page.locator("#lotUseFx").click()
    expect(page.locator("#lotFxNote")).to_contain_text("No recent GBP/USD")
    fill("fx",.8)
    expect(page.locator("#lotResult")).to_contain_text("0.01 lots")
    page.screenshot(path=f"/tmp/coach-lots-{w}.png")
    page.locator("[data-cc-tab=home]").click()
    expect(page.locator(".cc-tool-card")).to_have_count(6)
    page.locator("[data-cc-tab=plan]").click()
    page.locator("[name=entry]").fill("2750");page.locator("[name=stop]").fill("2740");page.locator("[name=target]").fill("2770")
    page.locator("#ccPlanLots").click()
    expect(page.locator("[data-lot=entry]")).to_have_value("2750")
    expect(page.locator("[data-lot=stop]")).to_have_value("2740")
    page.locator("#coachClose").click()
    assert page.evaluate("TVBasicPriority('open lot size calculator') && TVBasic('open lot size calculator',false)")
    expect(page.locator("#lotResult")).to_be_visible()
    assert not errors,errors
    assert not orders,orders
    page.close();print(f"PASS {w}×{h}: six-tool home, risk calculator, min-lot warning, FX freshness, tick values, plan transfer, local voice navigation",flush=True)

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get("HAZVIEW_CHROMIUM") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        for w,h in [(320,640),(390,844),(1280,800)]:run(b,w,h)
        b.close()
