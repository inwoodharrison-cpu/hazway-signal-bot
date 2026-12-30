"""Actual OS page with synthetic read-only API fixture, no external providers."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/"os.html").read_text()
state={"signals":[
    {"id":1,"side":"BUY","status":"MANUAL","auto_name":"Gold manual","auto_r":0.6,"symbol":"XAUUSD"},
    {"id":2,"side":"SELL","status":"EOD","auto_name":"Gold timeout","auto_r":-0.2,"symbol":"XAUUSD"},
    {"id":3,"side":"BUY","status":"OPEN","auto_name":"Unmarked position","live_r":None,"symbol":"XAUUSD"},
    {"id":4,"side":"SELL","status":"TP2","auto_name":"Unresolved legacy","auto_r":None,"symbol":"XAUUSD"}],
    "paper":{"balance":10065,"pnl":65,"open_realized_gbp":25,"closed_balance":10040,
             "today":40,"week":40,"max_dd_pct":0.2,"by_id":{"1":60,"2":-20},
             "scope":"Synthetic modeled Auto ledger; closed-only metrics."},
    "record":{"calls":4,"closed":2,"open":1,"win_rate":0.5}}
lab={"lab":{},"cloud":None,"rows":[],"lineup":{},"by_session":{},"sessions":[],
     "rules":{"risk_pct":[0.5,1],"max_stop_pips":100,"max_stop_pips_1h":100,
              "signal_publication":"Strategy Direct; score advisory",
              "stop_policy_scope":"Independent Gold 60–100 pip cap; standard or as-tested planner",
              "tp":"Auto Gold 25% at 1R/2R/3R/4R; Signal Bot separate",
              "max_calls_day":None,"pause_hours":2,"pause_after_stops":3,
              "news_before_min":30,"news_after_min":15,"entry_zone_pct":0.25}}
with sync_playwright() as p:
    opts={"headless":True,"args":["--no-sandbox","--disable-dev-shm-usage"]}
    if os.getenv("HAZVIEW_CHROMIUM"): opts["executable_path"]=os.environ["HAZVIEW_CHROMIUM"]
    b=p.chromium.launch(**opts)
    for width,height in [(390,844),(1280,800)]:
        page=b.new_page(viewport={"width":width,"height":height})
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        def route(r):
            path=r.request.url
            if path=="http://hazway.test/os":r.fulfill(status=200,content_type="text/html",body=source)
            elif path=="http://hazway.test/api/state":r.fulfill(json=state)
            elif path=="http://hazway.test/api/lab":r.fulfill(json=lab)
            elif path.startswith("http://hazway.test/api/walkforward"):r.fulfill(json={})
            else:r.fulfill(status=200,body="",content_type="text/javascript")
        page.route("**/*",route)
        page.goto("http://hazway.test/os")
        page.locator("#tape tr").nth(4).wait_for(state="attached")
        page.locator('#nav button[data-i="3"]').click()
        tape=page.locator("#tape").inner_text()
        assert "£60.00" in tape and "−£20.00" in tape,tape
        assert "Unmarked position" in tape and "0.0R" not in tape,tape
        assert "£10,065.00" in page.locator("#paper").inner_text()
        assert "£25.00" in page.locator("#paper").inner_text()
        assert "Strategy Direct; score advisory" in page.locator("#ctl").inner_text()
        assert "1R/2R/3R/4R" in page.locator("#ctl").inner_text()
        assert "Independent Gold 60–100 pip cap" in page.locator("#ctl").inner_text()
        page.locator('#nav button[data-i="5"]').click()
        closed=page.locator("#closed").inner_text()
        assert "Gold manual" in closed and "Gold timeout" in closed,closed
        assert "Unresolved legacy" not in closed and "Unmarked position" not in closed,closed
        assert not errors,errors
        page.close()
        print(f"OS paper ledger and unresolved display at {width}px passed")
    b.close()
