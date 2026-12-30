"""Real Chromium smoke test of HazView using synthetic, isolated market data.

Run with Playwright installed and its Chromium browser available:
  python tests/hazview_mobile_browser.py
Optional HAZVIEW_CHROMIUM points to an existing Chromium executable.
No production network requests or broker orders are made.
"""
import math
import mimetypes
import os
from pathlib import Path
import re
import time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://hazview-test.invalid"
NOW = int(time.time())

def prices(res, end=NOW):
    t = end // (res * 60) * (res * 60)
    return "time,open,high,low,close,volume\n" + "\n".join(
        f"{t-(599-i)*res*60},{2700+math.sin(i/12)*8:.2f},"
        f"{2702+math.sin(i/12)*8:.2f},{2698+math.sin(i/12)*8:.2f},"
        f"{2701+math.sin(i/12)*8:.2f},100" for i in range(600)
    )

def fixture(route):
    return fixture_for_host(route,"hazview-test.invalid")

def fixture_for_host(route,allowed_host):
    url = urlparse(route.request.url)
    if url.netloc != allowed_host:
        return route.abort()
    path = url.path
    if path.startswith("/quant/data/") and path.endswith(".csv"):
        res=int(re.search(r"(\d+)\.csv$", path)[1])
        closed=(NOW//(res*60)-1)*res*60
        return route.fulfill(content_type="text/csv", body=prices(res), headers={"X-Completed-Through":str(closed)})
    if path in ("/quant/live", "/quant/ticks"):
        return route.fulfill(json={"rows": []})
    if path == "/quant/history-index":
        return route.fulfill(json={"chunks": []})
    if path == "/api/live-stream":
        return route.fulfill(content_type="text/event-stream", body="")
    if path == "/api/chart-markers":
        return route.fulfill(json={"scanner_zones":[{"key":"exact","color":"orange","side":1,"top":2701,"bottom":2699,"born":NOW-900}],"zones_as_of":NOW,"zones_checked_at":NOW,"markers":[{"id":"fixture:1","kind":"research","side":"SELL","opened":NOW-60,"entry":2700,"stop":2706,"target":2690,"setup":"Test next candle","status":"OPEN","count":1},{"id":"fixture:watch","kind":"zone_watch","side":"BUY","opened":NOW-60,"entry":2699,"zone":2700,"zone_far":2698,"zone_color":"orange","setup":"Live zone touch","status":"WATCH","count":1},{"id":"fixture:entry","kind":"zone_entry","side":"BUY","opened":NOW-10,"entry":2701,"zone":2700,"zone_far":2698,"zone_color":"orange","confirmation_at":NOW-16,"latency_s":6,"setup":"sdp_live_orange_m1_reclaim","status":"OPEN","count":1}]})
    if path == "/api/chart-trades":
        return route.fulfill(json={"trades": []})
    if path.startswith("/api/") or path == "/quant/quotes":
        return route.fulfill(json={})
    target = ROOT / path.lstrip("/")
    if target.is_dir():
        target /= "index.html"
    if target.is_file() and target.resolve().is_relative_to(ROOT / "quant"):
        if target.name=="index.html":
            html=target.read_text().replace('data-build="dev" title="Build dev">V1.dev</span>', 'data-build="abcdef0" title="Build abcdef0">V1.223</span>')
            return route.fulfill(content_type="text/html",body=html)
        return route.fulfill(content_type=mimetypes.guess_type(target)[0] or "application/octet-stream", body=target.read_bytes())
    route.fulfill(status=404, body="not found")

def load(page, configure=None):
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" and "Failed to load resource" not in msg.text and "EventSource" not in msg.text else None)
    page.route("**/*", fixture)
    if configure:
        configure(page)
    page.goto(ORIGIN + "/quant/", wait_until="domcontentloaded")
    page.wait_for_function("cell()?.chart?.d?.t?.length > 0 && cell()?.chart?.sc && cell()?.scripts?.length > 0")
    page.wait_for_function("cell().chart.scripts.some(s => s.res)")
    return errors

def click_menu(page, name, group=None):
    page.locator("#dotBtn").click()
    if group:
        page.locator("#pop").get_by_role("button", name=group + " ›", exact=True).click()
        expect(page.locator("#pop")).to_be_visible()
    page.locator("#pop").get_by_role("button", name=name, exact=True).click()

def responsive_fit(browser):
    # Reuse each page through orientation and window changes to catch stale dimensions.
    for touch,sizes in [(True,[(320,568),(568,320),(375,667),(667,375),(390,844),(844,390),(430,932),(932,430),(768,1024)]),
                        (False,[(861,650),(1024,768),(1081,720),(1152,720),(1280,720),(1366,768),(1440,900),(1920,1080)])]:
        page=browser.new_page(viewport=dict(zip(("width","height"),sizes[0])),is_mobile=touch,has_touch=touch)
        errors=load(page)
        page.evaluate("document.fonts.ready.then(()=>true)")
        issues=[]
        for w,h in sizes:
            page.set_viewport_size({"width":w,"height":h})
            page.wait_for_timeout(250)
            result=page.evaluate("""() => {
                const out=[], chart=document.querySelector('#cells').getBoundingClientRect();
                if(chart.height<innerHeight*(innerHeight<=500?.46:.52)||chart.width<innerWidth*.46)out.push(['chart',chart.width,chart.height]);
                for(const b of document.querySelectorAll('#top button:not(#tfs button),#mob button,#foot button,#foot #lstat')){
                  const r=b.getBoundingClientRect();
                  if(!r.width||!r.height||getComputedStyle(b).visibility==='hidden')continue;
                  if(r.left<-.5||r.right>innerWidth+.5||r.bottom>innerHeight+.5||r.top<-.5)out.push([b.id||b.textContent,r.left,r.right,r.bottom]);
                  if(b.closest('#mob')&&(r.width<44||r.height<44||b.scrollWidth>b.clientWidth+1))out.push(['tab',b.textContent,r.width,b.scrollWidth]);
                }
                return out;
            }""")
            if result: issues.append((w,h,result))
        # Exercise the actual plot path with a known price on a fixed candle.
        page.evaluate("""() => {
            const c=cell(), ch=c.chart, d=ch.d;
            const i=ch.n-12, t=d.t[i], value=d.c[i];
            const plot={style:'line',color:'#2962ff',width:1,data:[value,value]};
            const r={key:c.sym+':'+c.tf+':old',T:[t,d.t[i+1]],from:0,plots:[plot]};
            const check=()=>{
                ch.draw();
                const aligned=displayStudy(r,c,d);
                if(aligned?.from!==i)throw Error('Wrong time anchor');
                const ctx=ch.x, old=ctx.moveTo;
                let point;
                try{
                    ctx.moveTo=(x,y)=>{point??=[x,y]};
                    ch.plots({res:aligned},i,i+1,p=>ch.y(p));
                } finally {ctx.moveTo=old}
                if(!point || Math.abs(point[0]-ch.xOf(ch.idx(t)))>.51 || Math.abs(point[1]-ch.y(value))>.01)
                    throw Error('Plot drift');
            };
            check();ch.off-=5;check();ch.zoom(1.4,ch.xOf(i));check();
            if(displayStudy(r,c,{t:[t,t+1,d.t[i+1]]}))throw Error('Unaligned plot accepted');
            const ha=ch.heikin(), prior=d.c.at(-1);
            d.c[d.c.length-1]=prior+1;
            const next=ch.heikin();
            if(next!==ha || Math.abs(next.c.at(-1)-(d.o.at(-1)+d.h.at(-1)+d.l.at(-1)+prior+1)/4)>1e-6)
                throw Error('Heikin tail did not refresh');
            d.c[d.c.length-1]=prior;ch.ha=null;
        }""")
        print("FIT REPORT",issues,flush=True)
        assert not issues and not errors,(issues,errors)
        page.close()

def mobile(browser, width):
    page = browser.new_page(viewport={"width":width,"height":844}, is_mobile=True, has_touch=True, device_scale_factor=2)
    errors = load(page)
    for selector in ("#symBtn", "#penBtn", "#indBtn", "#dotBtn", "#moreTf", "#mobileRange", "#goDate"):
        button = page.locator(selector)
        expect(button).to_be_visible()
        box = button.bounding_box()
        assert box["height"] >= 44 and box["x"] >= 0 and box["x"] + box["width"] <= width + .5, (selector, box)
    badge=page.locator("#buildVersion")
    expect(badge).to_be_visible()
    expect(badge).to_have_text("V1.223")
    bb=badge.bounding_box()
    assert bb["x"]>=0 and bb["x"]+bb["width"]<=width+.5,bb
    for nav_button in page.locator("#mob button").all():
        bounds=nav_button.bounding_box()
        assert bounds["width"]>=44 and bounds["x"]+bounds["width"]<=bb["x"]+.5, bounds
    click_menu(page, "Text chat")
    expect(page.locator("#chat")).to_be_visible()
    expect(page.locator("#call")).to_be_hidden()
    expect(badge).to_be_visible()
    page.locator("#mob [data-v=chart]").click()
    expect(badge).to_be_visible()
    # First tap really opens the initially hidden Watchlist, and selecting a market returns to the chart.
    page.locator("#hvMarkets").click()
    page.locator("#hvFind").fill("gold")
    expect(page.locator("#hvList button:visible")).to_have_count(1)
    page.locator("#hvList button:visible").click()
    page.locator("#hvHistory").click()
    expect(page.locator("#dlg")).to_contain_text("Positions & trade log")
    page.locator("#tvx").click()
    page.locator("#hvSettings").click()
    expect(page.locator("#dlg")).to_be_visible()
    page.keyboard.press("Escape")
    click_menu(page, "Light mode")
    expect(page.locator("html")).to_have_attribute("data-theme","light")
    click_menu(page, "Dark mode")
    expect(page.locator("html")).to_have_attribute("data-theme","dark")
    click_menu(page, "Watchlist", "Workspace")
    expect(page.locator("#wl")).to_be_visible()
    page.locator("#wl tr[data-s=XAUUSD]").click()
    expect(page.locator("#wl")).to_be_hidden()
    # Draw works even if the user was previously in Tests.
    click_menu(page,"Tests")
    page.locator("#penBtn").click()
    expect(page.locator("#tools")).to_be_visible()
    page.locator("#tools [data-g=Lines]").click()
    page.locator("#pop").get_by_role("button", name="Horizontal line", exact=True).click()
    chart = page.locator("#cells canvas").first
    chart.tap(position={"x":100,"y":180})
    page.wait_for_function("Draw.count('XAUUSD') === 1")
    page.locator("#tools [data-t=undo]").click()
    page.wait_for_function("Draw.count('XAUUSD') === 0")
    page.locator("#tools [data-t=redo]").click()
    page.wait_for_function("Draw.count('XAUUSD') === 1")
    page.locator("#tools [data-t=undo]").click()
    page.locator("#penBtn").click()
    expect(page.locator("#tools")).to_be_hidden()
    # Indicator changes the actual chart state, not just the dialog.
    page.locator("#indBtn").click()
    page.locator("#iq").fill("RSI")
    page.locator("#il [data-i=b-rsi]").click()
    page.wait_for_function("cell().chart.scripts.some(s=>s.name.match(/relative strength index/i)&&s.res)")
    rsi = page.locator(".sc").filter(has_text=re.compile("relative strength index", re.I)).first
    expect(rsi).to_be_visible()
    rsi.get_by_role("button", name="Hide", exact=False).click()
    page.wait_for_function("cell().chart.scripts.some(s=>s.name.match(/relative strength index/i)&&s.hide)")
    rsi.get_by_role("button", name="Show", exact=False).click()
    page.wait_for_function("cell().chart.scripts.some(s=>s.name.match(/relative strength index/i)&&!s.hide)")
    rsi.get_by_role("button", name="Remove", exact=False).click()
    page.wait_for_function("!cell().chart.scripts.some(s=>s.name.match(/relative strength index/i))")
    # Recorded and imported signals are visible on the actual chart, independently of paper P&L.
    click_menu(page,"Gold call markers")
    expect(page.locator("#markerRows")).not_to_contain_text("RESEARCH SELL")
    expect(page.locator("#markerRows")).to_contain_text("WATCH BUY")
    expect(page.locator("#markerRows")).to_contain_text("LIVE TEST BUY")
    expect(page.locator("#markerRows")).to_contain_text("Detected 6s after close")
    expect(page.locator("#exactZoneStatus")).to_contain_text("1 directional scanner levels")
    page.wait_for_function("cell().chart.scannerZones.some(z=>z.key==='exact'&&z.top===2701&&z.bottom===2699)")
    page.locator("#markExactZones").click()
    page.wait_for_function("cell().chart.scannerZones.length===0")
    page.locator("#markExactZones").click()
    page.wait_for_function("cell().chart.scannerZones.length===1")
    page.locator("#markZones").click()
    page.wait_for_function("!cell().chart.callMarkers.some(m=>m.kind==='zone_entry'||m.kind==='zone_watch')")
    page.locator("#markZones").click()
    page.wait_for_function("cell().chart.callMarkers.some(m=>m.kind==='zone_entry')")
    page.wait_for_function("!cell().chart.callMarkers.some(m=>m.kind==='research')")
    page.locator("#markResearch").click()
    page.wait_for_function("cell().chart.callMarkers.some(m=>m.kind==='research'&&m.side==='SELL')")
    page.locator("#markResearch").click()
    page.wait_for_function("!cell().chart.callMarkers.some(m=>m.kind==='research')")
    page.locator("#markerImport").set_input_files({"name":"replay.json","mimeType":"application/json","buffer":__import__("json").dumps({"schema":"hazway-research-replay-v1","symbol":"XAUUSD","trades":[{"id":"test","sym":"XAUUSD","side":"BUY","opened":NOW-900,"entry":2700,"sl":2695,"tp1":2710,"setup":"Test replay","result_r":2}]}).encode()})
    expect(page.locator("#markerRows")).to_contain_text("REPLAY BUY")
    page.wait_for_function("cell().chart.callMarkers.some(m=>m.kind==='research_replay')")
    page.locator("#markClear").click()
    page.wait_for_function("!cell().chart.callMarkers.some(m=>m.kind==='research_replay')")
    page.locator("#tvx").click()
    # Every submenu can open and return without disappearing mid-click.
    for group in ("Chart", "Analysis", "History & replay", "Workspace"):
        page.locator("#dotBtn").click()
        page.locator("#pop").get_by_role("button",name=group+" ›",exact=True).click()
        page.locator("#pop").get_by_role("button",name="‹ Back",exact=True).click()
        expect(page.locator("#pop").get_by_role("button",name="Chart ›",exact=True)).to_be_visible()
        page.locator("#dotBtn").click()
        page.locator("#top #symBtn").click()
        page.keyboard.press("Escape")
    click_menu(page,"Chart type","Chart")
    expect(page.locator("#dlg")).to_contain_text("Chart type")
    page.locator("#dlg [data-ty=line]").click()
    page.wait_for_function("cell().chart.type==='line'")
    page.locator("#dlg #tvx").click()
    page.wait_for_function("cell().chart.type==='candles'")
    click_menu(page,"Chart type","Chart")
    page.locator("#dlg [data-ty=line]").click()
    page.locator("#dlg #setSave").click()
    page.wait_for_function("cell().chart.type==='line' && JSON.parse(localStorage.hzTv).types.main==='line'")
    click_menu(page,"Chart type","Chart")
    page.locator("#dlg [data-ty=candles]").click()
    page.locator("#dlg #setSave").click()
    page.wait_for_function("cell().chart.type==='candles'")
    assert page.evaluate("TV.P.volume") is False  # Simple view is the default, so volume starts hidden
    click_menu(page,"Show volume","Analysis")
    assert page.evaluate("TV.P.volume") is True
    click_menu(page,"Hide volume","Analysis")
    assert page.evaluate("TV.P.volume") is False
    click_menu(page,"Show volume","Analysis")
    click_menu(page,"Volume profile: visible range","Analysis")
    assert page.evaluate("TV.P.vp") == "visible"
    click_menu(page,"Turn profile off","Analysis")
    assert page.evaluate("TV.P.vp") == ""
    click_menu(page,"Bot trades")
    expect(page.locator("#dlg")).to_contain_text("paper trades")
    page.keyboard.press("Escape")
    click_menu(page,"Replay","History & replay")
    page.wait_for_function("Rep.on && document.querySelector('.rep')")
    prev = page.evaluate("Rep.t")
    page.locator(".rep [data-a=rstep]").click()
    page.wait_for_function("(prev) => Rep.t>prev",arg=prev)
    page.locator(".rep [data-a=rend]").click()
    page.wait_for_function("!Rep.on")
    click_menu(page,"Show Pine editor and tester","History & replay")
    expect(page.locator("#tray")).to_be_visible()
    click_menu(page,"Hide Pine editor and tester","History & replay")
    expect(page.locator("#cells")).to_be_visible()
    click_menu(page,"Alerts")
    page.locator("#v1").fill("2800")
    page.locator("#aa").click()
    click_menu(page,"Alerts")
    expect(page.locator("#dlg")).to_contain_text("2800")
    page.locator("#dlg [data-d]").click()
    expect(page.locator("#dlg")).to_contain_text("No alerts yet")
    page.keyboard.press("Escape")
    page.locator("#moreTf").click()
    page.locator("#tfMenu [data-tf='5m']").click()
    page.wait_for_function("cell().tf===5")
    page.wait_for_function("cell().chart.scripts.some(s=>s.name==='Hazway SDP Plus'&&s.res?.meta?.title==='Hazway SDP Plus'&&s.res?.key?.includes(':5:'))",timeout=12000)
    page.locator("#tfs [data-id='15']").click()
    page.wait_for_function("cell().tf===15 && cell().chart.tf===15")
    page.wait_for_timeout(400)
    page.locator("#mobileRange").click()
    page.locator("#pop").get_by_role("button",name="1D",exact=True).click()
    page.wait_for_function("cell().tf===1 && cell().chart.tf===1")
    page.wait_for_function("cell().chart.scripts.some(s=>s.name==='Hazway SDP Plus'&&s.res?.meta?.title==='Hazway SDP Plus'&&s.res?.key?.includes(':1:'))",timeout=12000)
    page.wait_for_timeout(400)
    page.locator("#tfs [data-id='15']").click()
    page.wait_for_function("cell().tf===15 && cell().chart.tf===15")
    page.wait_for_timeout(400)
    old_off = page.evaluate("cell().chart.off")
    page.locator("#goDate").click()
    page.locator("#gd").fill(time.strftime("%Y-%m-%d",time.gmtime(NOW-4*86400)))
    page.locator("#gdgo").click()
    expect(page.locator("#dlg")).to_be_hidden()
    page.wait_for_timeout(400)
    page.wait_for_function("(old) => cell().chart.off !== old", arg=old_off, timeout=6000)
    # Apply a synthetic tick through the same chart update path, preserving the candle high and close.
    page.evaluate("async () => {const d=cell().chart.d; const target=d.c.at(-1)+0.25; await TV.onTick('XAUUSD',target,d.t.at(-1)+1); if(d.c.at(-1)!==target) throw new Error('tick did not change candle')}")
    assert not errors, errors
    page.close()
    print(f"PASS mobile {width}px: controls, drawings, indicators, nested menus, alerts, timeframe, range, go to date, tick update")

def gap_recovery(browser):
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    last = (NOW // 900 - 4) * 900
    requested = []
    ready = False
    def configure(page):
        def older(route):
            res = int(re.search(r"(\d+)\.csv$", route.request.url)[1])
            route.fulfill(content_type="text/csv", body=prices(res, last))
        def live(route):
            if not ready:
                return route.fulfill(json={"rows":[]})
            if "res=15&" in route.request.url:
                requested.append(route.request.url)
                return route.fulfill(json={"rows":[[last+900,2700,2703,2699,2702,100],[last+1800,2702,2704,2701,2703,100],[last+2700,2703,2705,2702,2704,100]]})
            route.fulfill(json={"rows":[]})
        page.route("**/quant/data/*.csv", older)
        page.route("**/quant/live?*", live)
    errors=load(page, configure)
    assert page.evaluate("cell().chart.d.t.at(-1)")==last
    page.evaluate("async (t)=>TV.onTick('XAUUSD',2704,t)",last+2700)
    page.wait_for_function("(t)=>cell().chart.d.t.includes(t+2700)",arg=last)
    ready=True
    page.wait_for_function("(t)=>[900,1800,2700].every(n=>cell().chart.d.t.includes(t+n))",arg=last,timeout=15000)
    assert any(f"since={last}" in url for url in requested), requested
    assert not errors, errors
    page.close()
    print("PASS missed candles restored even after a newer streamed tick")

if __name__ == "__main__":
    with sync_playwright() as pw:
        exe = os.environ.get("HAZVIEW_CHROMIUM")
        browser = pw.chromium.launch(**({"executable_path":exe} if exe else {}), args=["--no-sandbox"])
        for width in (390, 320):
            mobile(browser, width)
        responsive_fit(browser)
        gap_recovery(browser)
        desktop=browser.new_page(viewport={"width":1440,"height":900})
        errors=load(desktop)
        expect(desktop.locator("#dotBtn")).to_be_visible()
        desktop.locator("#dotBtn").click()
        expect(desktop.locator("#pop")).to_contain_text("Chart settings")
        assert not errors, errors
        browser.close()
        print("PASS desktop menu")
