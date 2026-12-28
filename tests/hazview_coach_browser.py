"""Real Chromium integration test, synthetic confirmed candles and read-only scanner fixture."""
import json, os, re
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load, click_menu

def run(browser,w,h):
    page=browser.new_page(viewport={"width":w,"height":h},is_mobile=w<600,has_touch=w<600,accept_downloads=True)
    posts=[]
    def configure(p):
        p.on("request",lambda req:posts.append(req.url) if req.method=="POST" and "/api/" in req.url else None)
        p.route("**/api/chart-trades?*", lambda r:r.fulfill(json={"positions_private":False,"trades":[{"id":"closed-demo","status":"TARGET","side":"SELL","setup":"Fixture zone","entry":2700,"sl":2706,"tp1":2688,"auto_r":2,"opened":1700000000,"closed_at":1700000900},{"id":"open-demo","status":"OPEN","side":"BUY","auto_r":1,"opened":1700001000}],"book":{"closed":1,"wins":1,"total_r":2},"broker":{"state":"private"}}))
    errs=load(page,configure)
    if w<600:click_menu(page,"Trading coach")
    else:page.evaluate("Coach.open()")
    expect(page.locator("#coach")).to_be_visible()
    expect(page.locator(".cc-tool-card")).to_have_count(6)
    page.locator("[data-cc-tab=plan]").click()
    assert page.locator("#dlg").bounding_box()["width"]<=w
    page.locator("#coach [name=entry]").fill("2700")
    page.locator("#coach [name=stop]").fill("2694")
    page.locator("#coach [name=target]").fill("2712")
    page.locator("#coach [name=spread]").fill("0.3")
    expect(page.locator("#ccMath")).to_contain_text("1.86R")
    page.locator("#coach [name=reason]").fill("Wait for a confirmed reaction beyond the zone.")
    page.locator("#coach [name=check][value=trigger]").check()
    page.locator("#ccSavePlan").click()
    expect(page.locator("#coach")).to_contain_text("Recorded before outcome: 1/8")
    page.locator("#coach [name=reviewR]").fill("-1")
    page.locator("#coach [name=actualEntry]").fill("2701")
    page.locator("#coach [name=actualExit]").fill("2694")
    page.locator("#coach [name=followed]").select_option("no")
    page.locator("#coach [name=mistake][value=early]").check()
    page.locator("#coach [name=reviewNote]").fill("Do not enter before confirmation.")
    page.locator("#ccSaveReview").click()
    expect(page.locator("#ccMsg")).to_have_text("Review saved.")
    page.locator("#ccPlotPlan").click()
    expect(page.locator("#dlg")).not_to_be_visible()
    assert page.evaluate("Draw.everything()[cell().sym].some(d=>d.by==='coach'&&d.pts[0].p===2700&&d.pts[1].p===2694&&d.pts[2].p===2712)")
    assert page.evaluate("TVBasicPriority('open trading coach') && TVBasic('open trading coach',false)")
    expect(page.locator("#coach")).to_be_visible()
    page.locator("[data-cc-tab=review]").click()
    expect(page.locator("#coach")).to_contain_text("Entered before confirmation")
    expect(page.locator("#coach")).to_contain_text("-1.00R")
    expect(page.locator("#coach")).to_contain_text("+0.17R of planned risk across 1 manual fills")
    page.locator("#coachNav").select_option("practice")
    page.locator("#ccNewDrill").click()
    expect(page.locator(".cc-candles")).to_have_attribute("aria-label","Historical practice chart: 36 revealed candles, future candles hidden")
    price=float(re.search(r"Last decision close ([0-9.]+)",page.locator(".cc-caption").inner_text()).group(1))
    page.locator("[name=drillStop]").fill(str(price-100))
    page.locator("[name=drillTarget]").fill(str(price+100))
    page.locator("[name=drillReason]").fill("Practise a confirmed close and fixed invalidation.")
    page.locator("#ccLock").click()
    expect(page.locator(".cc-candles")).to_have_attribute("aria-label","Historical practice chart: 36 revealed candles, future candles hidden")
    for i in range(1,13):
        page.locator("#ccNext").click()
        expect(page.locator(".cc-candles")).to_have_attribute("aria-label",f"Historical practice chart: {36+i} revealed candles, future candles hidden")
    expect(page.locator(".cc-outcome")).to_contain_text("Time limit")
    page.locator("#ccReviewDrill").click()
    expect(page.locator("#coach")).to_contain_text("Blind drills")
    page.locator("#ccImport").click()
    expect(page.locator("#ccMsgTop")).to_contain_text("Imported 1 recorded paper trades")
    expect(page.locator(".cc-entry")).to_have_count(1)
    page.locator("#ccImport").click()
    expect(page.locator("#ccMsgTop")).to_contain_text("No new closed paper trades")
    with page.expect_download() as download:page.locator("#ccExport").click()
    assert download.value.suggested_filename=="hazview-trading-journal.json"
    data=json.loads(Path(download.value.path()).read_text())
    assert len(data["entries"])==3 and {x["source"] for x in data["entries"]}=={"manual","drill","scanner"}
    page.locator("#ccRestoreFile").set_input_files(download.value.path())
    expect(page.locator("#ccMsgTop")).to_contain_text("Restored 0 new records")
    page.locator("#coachNav").select_option("lessons")
    page.locator("[data-answer='1']").click()
    expect(page.locator(".cc-outcome")).to_contain_text("Correct")
    expect(page.locator("#coach")).to_contain_text("1/8 concepts")
    page.screenshot(path=f"/tmp/coach-learn-{w}.png")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("cell()?.chart?.d?.complete?.some(Boolean)")
    page.evaluate("Coach.open('review')")
    expect(page.locator("#coach")).to_contain_text("-1.00R")
    page.locator("#ccReviewSource").select_option("drill")
    expect(page.locator("#coach")).to_contain_text("Closed outcomes")
    assert len(page.evaluate("JSON.parse(localStorage.hazviewCoachV1).entries"))==3
    assert not posts,posts
    assert not errs,errs
    page.close()
    print(f"PASS Coach {w}×{h}: plan, draw, review, 12-bar blind practice, exact import, dedup, export/restore, quiz, persistence, no order POST",flush=True)

if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("HAZVIEW_CHROMIUM") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        for w,h in [(320,640),(390,844),(1280,800)]:run(browser,w,h)
        browser.close()
