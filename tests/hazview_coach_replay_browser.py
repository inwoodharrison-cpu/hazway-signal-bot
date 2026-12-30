"""Coach replay provenance: actual chart/coach UI; synthetic prices, no orders."""
import json, os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load

def run(b,width,height,mobile):
    page=b.new_page(viewport={"width":width,"height":height},is_mobile=mobile,has_touch=mobile,accept_downloads=True)
    posts=[]
    page.on("request",lambda req:posts.append(req.url) if req.method=="POST" and "/api/" in req.url else None)
    errors=load(page)
    page.evaluate("Coach.open('plan')")
    page.locator("[name=entry]").fill("2700")
    page.locator("[name=stop]").fill("2694")
    page.locator("[name=target]").fill("2712")
    page.locator("[name=spread]").fill(".3")
    page.locator("[name=reason]").fill("Manual idea before replay.")
    page.locator("#coachClose").click()
    page.evaluate("Rep.start()")
    page.wait_for_function("Rep.on && cell().chart.end!=null")
    page.evaluate("Coach.open('plan')")
    page.locator("#ccSavePlan").click()
    expect(page.locator("#ccMsg")).to_contain_text("Chart context changed")
    page.evaluate("cell().chart.end=null")
    page.locator("#ccUseClose").click()
    expect(page.locator("#coach")).to_contain_text("Chart replay plan")
    expected=page.evaluate("""() => {
      const c=cell(),d=c.chart.d,through=Rep.t+Rep.tf*60;
      const i=d.t.findLastIndex((t,i)=>t+c.tf*60<=through&&d.complete[i]===true);
      return {at:d.t[i],entry:d.c[i].toFixed(c.chart.dg)};
    }""")
    expect(page.locator("[name=entry]")).to_have_value(expected["entry"])
    expect(page.locator("[name=stop]")).to_have_value("")
    def fill_plan():
        p=float(page.locator("[name=entry]").input_value())
        page.locator("[name=stop]").fill(str(p-6))
        page.locator("[name=target]").fill(str(p+12))
        page.locator("[name=spread]").fill(".3")
        page.locator("[name=reason]").fill("Historical practice with a defined stop.")
    fill_plan()
    page.locator("#coachClose").click()
    page.evaluate("Rep.step(1)")
    page.wait_for_function("at=>Rep.t>at",arg=expected["at"])
    page.evaluate("Coach.open('plan')")
    page.locator("#ccSavePlan").click()
    expect(page.locator("#ccMsg")).to_contain_text("Chart context changed")
    page.locator("#ccUseClose").click()
    fill_plan()
    before=page.evaluate("Rep.t")
    page.locator("#ccSavePlan").click()
    expect(page.locator("#coach")).to_contain_text("Historical replay decision")
    expect(page.locator("#coach")).to_contain_text("Simulated closed result")
    expect(page.locator("#ccPlotPlan")).to_have_count(0)
    entry=page.evaluate("JSON.parse(localStorage.hazviewCoachV1).entries[0]")
    assert entry["source"]=="replay" and entry["decisionBarAt"]==before and entry["at"]>before,entry
    page.locator("[name=reviewR]").fill("2")
    page.locator("#ccSaveReview").click()
    expect(page.locator("#ccMsg")).to_have_text("Review saved.")
    page.locator("#coachNav").select_option("review")
    expect(page.locator("#ccReviewSource")).to_have_value("manual")
    expect(page.locator("#coach")).not_to_contain_text("+2.00R")
    page.locator("#ccReviewSource").select_option("replay")
    expect(page.locator("#coach")).to_contain_text("+2.00R")
    page.locator("#coachNav").select_option("journal")
    with page.expect_download() as download:page.locator("#ccExport").click()
    data=json.loads(Path(download.value.path()).read_text())
    assert data["entries"][0]["source"]=="replay"
    page.locator("#ccRestoreFile").set_input_files(download.value.path())
    expect(page.locator("#ccMsgTop")).to_contain_text("Restored 0 new records")
    page.locator("#coachClose").click()
    page.evaluate("Rep.stop()")
    page.wait_for_function("!Rep.on && cell().chart.end==null")
    page.evaluate("Coach.open('plan')")
    page.locator("#ccSavePlan").click()
    expect(page.locator("#ccMsg")).to_contain_text("Chart context changed")
    page.locator("#ccUseClose").click()
    expect(page.locator("#coach")).to_contain_text("Manual plan.")
    page.locator("#coachClose").click()
    page.evaluate("localStorage.removeItem('hazviewCoachV1')")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("cell()?.chart?.d?.complete?.some(Boolean)")
    page.evaluate("Coach.open('journal')")
    page.locator("#ccRestoreFile").set_input_files({"name":"replay-backup.json","mimeType":"application/json","buffer":json.dumps(data).encode()})
    expect(page.locator("#ccMsgTop")).to_contain_text("Restored 1 new records")
    restored=page.evaluate("JSON.parse(localStorage.hazviewCoachV1).entries[0]")
    assert restored["source"]=="replay" and restored["decisionBarAt"]==entry["decisionBarAt"]
    page.locator("#coachNav").select_option("review")
    page.locator("#ccReviewSource").select_option("replay")
    expect(page.locator("#coach")).to_contain_text("+2.00R")
    assert not posts,posts
    assert not errors,errors
    print(f"PASS {width}px: stale replay extent cannot use future, context refreshed, historical journal separate, backup, returning to live")
    page.close()

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get("HAZVIEW_CHROMIUM") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        run(b,390,844,True);run(b,1280,800,False);b.close()
