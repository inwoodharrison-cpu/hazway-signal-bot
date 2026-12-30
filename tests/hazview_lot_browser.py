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
    # Fixed-volume plan is local, verified, explicit and not an order.
    if not page.locator("#lotSpecs").evaluate("e=>e.open"):page.locator("#lotSpecs summary").click()
    page.locator("#lotFixed summary").click()
    page.locator("#lotFixedSize").fill(".01")
    expect(page.locator("#lotFixedSave")).to_be_disabled()
    page.locator("[data-lot=verified]").check()
    expect(page.locator("#lotFixedResult")).to_contain_text("1R = £8.24")
    expect(page.locator("#lotFixedResult")).to_contain_text("£82.40")
    page.locator("#lotFixedSave").click()
    expect(page.locator("#lotFixedStatus")).to_contain_text("Saved locally for XAUUSD")
    fill("equity",500)
    expect(page.locator("#lotFixedResult")).to_contain_text("equity has fallen")
    expect(page.locator("#lotFixedResult")).to_contain_text("previously selected risk budget")
    expect(page.locator("#lotFixedSave")).to_be_disabled()
    expect(page.locator("#lotFixedSize")).to_have_value(".01")
    fill("equity",1000)
    assert page.locator("#lotFixedResult").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    page.screenshot(path=f"/tmp/coach-lots-{w}.png")
    page.locator("[data-cc-tab=home]").click()
    expect(page.locator(".cc-tool-card")).to_have_count(6)
    page.locator("[data-cc-tab=plan]").click()
    page.locator("[name=entry]").fill("2750");page.locator("[name=stop]").fill("2740");page.locator("[name=target]").fill("2770")
    page.locator("#ccPlanLots").click()
    expect(page.locator("[data-lot=entry]")).to_have_value("2750")
    expect(page.locator("[data-lot=stop]")).to_have_value("2740")
    expect(page.locator("#lotFixedSize")).to_have_value("0.01")
    expect(page.locator("#lotFixedDays")).to_have_value("7")
    page.locator("#coachClose").click()
    assert page.evaluate("TVBasicPriority('open lot size calculator') && TVBasic('open lot size calculator',false)")
    expect(page.locator("#lotResult")).to_be_visible()
    assert not errors,errors
    assert not orders,orders
    page.close();print(f"PASS {w}×{h}: six-tool home, risk calculator, min-lot warning, FX freshness, tick values, plan transfer, local voice navigation",flush=True)

def run_market_isolation(browser):
    """Plan transfers must not inherit another instrument's broker specs."""
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    errors=load(page)
    def change_market(sym):
        page.evaluate("s=>setSym(s)",sym)
        page.wait_for_function("s=>cell().sym===s && cell().chart.d?.complete?.some(Boolean)",arg=sym)
    def plan(sym,entry,stop):
        page.evaluate("Coach.open('plan')")
        page.locator("#ccUseClose").click()
        expect(page.locator("#coach input[disabled]")).to_have_value(__import__('re').compile(sym))
        page.locator("[name=entry]").fill(str(entry));page.locator("[name=stop]").fill(str(stop))
        page.locator("[name=spread]").fill(".02")
        page.locator("#ccPlanLots").click()
    def fill(k,value):page.locator('[data-lot="'+k+'"]').fill(str(value))
    def specs():
        if not page.locator("#lotSpecs").evaluate("e=>e.open"):page.locator("#lotSpecs summary").click()
    def blank_specs():
        specs()
        for k in ("contract","min","step","max"):expect(page.locator('[data-lot="'+k+'"]')).to_have_value("")
        expect(page.locator("[data-lot=profitCcy]")).to_have_value("OTHER")
        expect(page.locator("#lotUseFx")).to_have_count(0)
    change_market("USDJPY")
    page.evaluate("Coach.open('lots')")
    expect(page.locator("[data-lot=symbol]")).to_have_value("USDJPY")
    blank_specs()
    # Regression: prior custom preset used to enter gold's default branch.
    plan("USDJPY",150,149.5);blank_specs()
    plan("USDJPY",150,149.5);blank_specs()
    page.locator("[data-lot=profitCcy]").select_option("JPY")
    fill("fx",.005);fill("equity",1000);fill("riskPct",1);specs()
    for k,value in [("contract",100000),("min",.01),("step",.01),("max",1),("slippage",.01),("commission",2)]:fill(k,value)
    page.locator("[data-lot=verified]").check()
    expect(page.locator("#lotResult")).to_contain_text("0.03 lots")
    plan("USDJPY",150,149.5);specs()
    for k,value in [("contract","100000"),("min","0.01"),("step","0.01"),("max","1"),("fx","0.005"),("slippage","0.01"),("commission","2")]:expect(page.locator('[data-lot="'+k+'"]')).to_have_value(value)
    expect(page.locator("[data-lot=profitCcy]")).to_have_value("JPY")
    expect(page.locator("[data-lot=verified]")).to_be_checked()
    expect(page.locator("#lotResult")).to_contain_text("0.03 lots")
    # Direct symbol edits also invalidate the previous instrument's assumptions.
    fill("symbol","USDCHF")
    expect(page.locator("#lotResult")).to_contain_text("Confirm the custom symbol")
    page.locator("[data-lot=symbol]").blur()
    blank_specs()
    expect(page.locator("[data-lot=verified]")).not_to_be_checked()
    change_market("EURUSD")
    plan("EURUSD",1.1,1.09);blank_specs()
    change_market("XAUUSD")
    plan("XAUUSD",2750,2740);specs()
    expect(page.locator("[data-lot=preset]")).to_have_value("gold")
    expect(page.locator("[data-lot=contract]")).to_have_value("100")
    expect(page.locator("[data-lot=min]")).to_have_value(".01")
    expect(page.locator("[data-lot=step]")).to_have_value(".01")
    expect(page.locator("[data-lot=max]")).to_have_value("")
    expect(page.locator("[data-lot=slippage]")).to_have_value("0")
    expect(page.locator("[data-lot=commission]")).to_have_value("0")
    assert not errors,errors
    page.close()
    print("PASS market isolation: repeat USDJPY plan keeps blank/custom specs; manual symbol and EURUSD reset; XAUUSD uses only gold example",flush=True)

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get("HAZVIEW_CHROMIUM") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        for w,h in [(320,640),(390,844),(1280,800)]:run(b,w,h)
        run_market_isolation(b)
        b.close()

    # New integrated trade-room UI regression runs in the same CI browser job.
    import subprocess, sys
    from pathlib import Path
    subprocess.run([sys.executable,str(Path(__file__).with_name("trade_room_browser.py"))],check=True)

    subprocess.run([sys.executable,str(Path(__file__).with_name("group_board_browser.py"))],check=True)
