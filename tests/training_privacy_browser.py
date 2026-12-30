"""Actual Training Centre page and navigation with synthetic projected evidence."""
from pathlib import Path
import copy,os,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from desk_market_projection import public_snapshot

ROOT=Path(__file__).resolve().parents[1]
PX=98765.4321
case={"confirmed_at":1800000000,"mode":"early","tf":5,"side":"BUY","entry":PX,"sl":PX,"tp2":PX,"outcome":{"status":"SL"}}
co={"scope":"Recorded sample","groups":{"baseline":{"resolved":1,"total_R":-1}},"cases":[],
    "roles":{},"scan_audit":{"scans_recorded":4,"timing_rejections":1,"recent":[{"at":1800000000,"session":"LONDON","detected":[{"strat":"A","side":"BUY","entry":PX}],"rejected":[{"strategy":"A","side":"BUY","reason":str(PX)}]}]}}
raw={"readiness":{"ready":True,"checks":[{"name":"Market","detail":"Open","ok":True}]},
     "reports":[{"day":"2026-12-29","state":"partial","coverage":{"received_minutes":10,"expected_minutes":20},"cohort":co,"research":{"groups":{"sample":{"resolved":1}},"examples":[case]},
                 "technical_replay":{"scope":"Technical","armed":[],"checkpoints":1,"cases":1,"errors":[],"roles":{},"metrics":{"resolved":1},"examples":[]},
                 "debrief":[str(PX)]}],"current_cohort":co,"briefings":[],"attempts":[]}
source=(ROOT/"training_center.html").read_text()
with sync_playwright() as p:
    opts={"headless":True,"args":["--no-sandbox","--disable-dev-shm-usage"]}
    if os.getenv("HAZVIEW_CHROMIUM"):opts["executable_path"]=os.environ["HAZVIEW_CHROMIUM"]
    browser=p.chromium.launch(**opts)
    for width,owner in [(390,False),(1280,True)]:
        page=browser.new_page(viewport={"width":width,"height":844})
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        data=copy.deepcopy(raw) if owner else public_snapshot(copy.deepcopy(raw))
        def route(r):
            if r.request.url=="http://hazway.test/training":r.fulfill(status=200,content_type="text/html",body=source)
            elif r.request.url=="http://hazway.test/api/training/centre":r.fulfill(json=data)
            else:r.fulfill(status=200,body="")
        page.route("**/*",route)
        page.goto("http://hazway.test/training")
        page.locator("#status").wait_for()
        page.wait_for_function("document.querySelector('#status').textContent.includes('Updated')")
        page.locator("#day").select_option("2026-12-29")
        for tab,heading in [("Briefing","Trading readiness · live"),("Simulation","Full-session paper research"),("Performance","Recorded candidate performance"),("Review","Team debrief"),("Strategy lab","Strategy laboratory · sweep reversal")]:
            page.get_by_role("button",name=tab,exact=True).click()
            assert heading in page.locator("#content").inner_text(),tab
            if not owner:assert str(PX) not in page.locator("#content").inner_text(),tab
        assert (str(PX) in page.locator("#content").inner_text())==owner
        if not owner:assert "private" in page.locator("#content").inner_text()
        assert not errors,errors
        print(f"Training actual five-tab synthetic UI {width}px, owner={owner}, passed")
        page.close()
    browser.close()
