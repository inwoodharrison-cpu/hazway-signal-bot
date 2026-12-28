"""Read-only open-position browser regression, using isolated synthetic fixtures."""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load, NOW

paper={"id":6,"side":"SELL","setup":"Gold H4 pullback","status":"OPEN","opened":NOW-9*86400,"closed_at":None,"entry":2710.,"sl":2718.,"trail_stop":2716.,"tp1":None,"live_r":.48,"exit_plan":{"mode":"partials","partial":{"remaining":1,"realized_r":0,"targets":[{"price":2702.,"fraction":.4,"filled":False},{"price":2694.,"fraction":.4,"filled":False},{"price":2686.,"fraction":.2,"filled":False}]}}}
mt5={"id":"mt5:123","kind":"mt5","source":"MT5 LIVE","side":"BUY","setup":"MT5 Gold","status":"OPEN","opened":NOW-60,"entry":2699.,"sl":2693.,"tp1":2717.,"lots":.01,"profit":.42,"currency":"GBP"}
book={"per":100,"today_r":0,"total_r":0,"closed":0,"wins":0}

def run(browser):
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    data={"trades":[paper],"book":book,"broker":{"state":"disconnected","positions":[]}}
    def configure(pg):
        pg.route("**/api/chart-trades?*",lambda r:r.fulfill(json=data))
    errors=load(page,configure)
    page.wait_for_function("cell().chart.bot.some(t=>t.id===6)")
    assert page.evaluate("cell().chart.positionLevels(cell().chart.bot[0]).filter(q=>q.label.startsWith('TP')).map(q=>q.price)") == [2702,2694,2686]
    # a stop that has followed price says so, and shows where it started
    names=page.evaluate("cell().chart.positionLevels(cell().chart.bot[0]).map(q=>q.label+' '+q.price)")
    assert 'TRAIL SL 2716' in names and 'START SL 2718' in names and 'SL 2716' not in names, names
    expect(page.locator("#botPl")).to_have_count(0)
    page.locator("#hvHistory").click()
    expect(page.locator("#dlg")).to_contain_text("PAPER · SELL")
    expect(page.locator("#dlg")).to_contain_text("SL 2716.00")
    expect(page.locator("#dlg")).to_contain_text("TP1 2702.00")
    expect(page.locator("#dlg")).to_contain_text("TP3 2686.00")
    expect(page.locator("#dlg")).to_contain_text("MT5 positions unavailable")
    page.locator("#botTg").click()
    expect(page.locator("#botPl")).to_have_count(0)
    assert page.evaluate("cell().chart.bot.some(t=>t.id===6)")
    page.locator("#hvHistory").click()
    page.locator("#dlg [data-open='0']").click()
    page.wait_for_function("cell().chart.positionFocus===6 && cell().chart.y(2686)>0 && cell().chart.y(2716)<cell().chart.sc.h")
    data["broker"]={"state":"connected","demo":False,"positions":[mt5]}
    page.wait_for_function("cell().chart.bot.some(t=>t.id==='mt5:123')",timeout=15000)
    expect(page.locator("#botPl")).to_contain_text("MT5 LIVE BUY")
    expect(page.locator("#botPl")).to_contain_text("+£0.42")
    page.locator("#botPl").click()
    expect(page.locator("#dlg")).to_contain_text("PAPER · SELL")
    expect(page.locator("#dlg")).to_contain_text("MT5 LIVE · BUY")
    page.keyboard.press("Escape")
    data["broker"]={"state":"connected","demo":False,"positions":[{**mt5,"currency":"USD","profit":1,"profit_gbp":.8,"gbp_estimated":True,"gbp_expires_at":NOW+120}]}
    expect(page.locator("#botPl")).to_contain_text("≈+£0.80",timeout=15000)
    data["broker"]={"state":"connected","demo":False,"positions":[{**mt5,"currency":"USD","profit":1,"profit_gbp":None,"gbp_estimated":False}]}
    expect(page.locator("#botPl")).to_contain_text("GBP unavailable",timeout=15000)
    data["broker"]={"state":"disconnected","positions":[]}
    page.wait_for_function("!cell().chart.bot.some(t=>t.id==='mt5:123')",timeout=15000)
    expect(page.locator("#botPl")).to_have_count(0)
    assert not errors,errors
    print("PASS open paper position persists, partial lines/focus, private MT5 separate and disconnected removal")
    page.close()

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(b);b.close()
