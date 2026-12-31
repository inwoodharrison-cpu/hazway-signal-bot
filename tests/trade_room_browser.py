"""Browser regression using deterministic fixture data; never published."""
import json,os,re,sys,threading,time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright,expect
from workspace_manifest import catalogue
ROOT=Path(__file__).resolve().parents[1]
NOW=int(time.time())
# This is a deterministic browser fixture, never served by production.
FIXTURE={"version":"trade-room-v1","as_of":NOW,"mode":"paper research only","quote":{"state":"streaming","price":3500.0,"at":NOW-1,"source":"test feed"},
    "sessions":[],"market_open":True,"scanner_context":{"status":"fresh","scan_at":NOW,"signal_coverage":{"state":"unarmed","session":"NEW YORK","sampled_at":NOW,"armed":0,"detected":0},"auto":True,"paused":False,"gold_mode":True,"news_ok":True,"candidates":[{"side":"BUY","setup":"zone retest","origin":"scanner","pass":False,"reason":"Waiting for confirmation"}]},"analysis":{"amd":{"phase":"accumulation"},"liquidity":[],"targets":{"observed_above":[],"observed_below":[],"projected":[]}},
    "poi":{"next":"Observe","zones":[{"kind":"M5 supply/demand","side":"demand","top":3501,"bottom":3499,"at_zone":True,"color":"orange"}]},
    "technicals":[{"tf":60,"state":"observed","trend":"UP","as_of":NOW-60}],"fib":[],"previous_levels":[],"verdict":"mixed","charts":{str(t):[{"time":NOW-t*60*i,"open":3500,"high":3501,"low":3499,"close":3500} for i in range(40,0,-1)] for t in (1,5,15,30,60,120,240,1440)},
    "fundamentals":{"available":0,"possible":6,"score":None,"bias":"insufficient data","factors":[{"label":n,"value":None,"score":None,"source":"test fixture"} for n in ("Dollar index","Silver","US nominal 10Y","10Y real yield","Effective Fed funds rate","GLD holdings")]},
    "news":{"events":[],"primary_fresh":False,"official_sources":{}}}
FIXTURE["poi"]["state"]="observed"
# Browser fixture mirrors the separately unit-tested shared-plan contract.
# No quant dependencies needed on the browser-only runner.
FIXTURE["shared_plan"]={"version":"shared-trade-plan-v1","as_of":NOW,"state":"observed","snapshot_id":"fixture","verdict":"mixed","fundamental_bias":"insufficient data","amd":FIXTURE["analysis"]["amd"],"scanner_context":FIXTURE["scanner_context"],"poi":{**FIXTURE["poi"]["zones"][0],"provenance":"canonical scanner zone","alignment":"mixed"},"research_poi":None,"targets":[],"draws":[],"coach":"Wait for a completed M1 reclaim; no trade inferred."}
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/live-stream') and 'view=home' in self.path and "test-owner=1" in self.headers.get("Cookie",""):
            self.send_response(200);self.send_header("Content-Type","text/event-stream");self.end_headers()
            try:
                for n in range(3):
                    self.wfile.write(("data: "+json.dumps({"source":"OANDA","sym":"XAUUSD","price":3500.1+.1*n,"timestamp":time.time()})+"\n\n").encode());self.wfile.flush();time.sleep(.18)
                time.sleep(3)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        if self.path.startswith('/api/live-stream'):
            body=b': test stream\n\n';ty='text/event-stream'
        elif self.path.startswith('/api/desk/shared-plan'):
            if "test-owner=1" not in self.headers.get("Cookie",""):
                self.send_response(401);self.end_headers();return
            body=json.dumps({**FIXTURE["shared_plan"],"as_of":time.time()}).encode();ty="application/json"
        elif self.path.startswith('/api/desk/readiness'):
            body=json.dumps({"ready":True,"quant_readiness":{"version":"quant-readiness-v1","live_ready":False,"checks":[{"name":"Broker specifications verified","ok":False}]}}).encode();ty="application/json"
        elif self.path.startswith('/api/desk/tracking'):
            body=json.dumps({"prospective_target_study":{"state":"recorded","candidates":12,"entered":4,"pending":2},"tp1_audit":{"target_pips":200,"band_100_130":{"hits":1,"resolved_tp1":1,"pending":1,"unverified":0},"all_planned":{"hits":2,"resolved_tp1":3,"pending":1,"unverified":2},"exact_200":{"hits":1,"resolved_tp1":2,"pending":1,"unverified":0},"strategies":[]}}).encode();ty="application/json"
        elif self.path.startswith('/api/desk/trade-room'):
            body=json.dumps({**FIXTURE,"as_of":time.time(),"quote":{**FIXTURE["quote"],"at":time.time()-1}}).encode();ty="application/json"
        elif urlsplit(self.path).path in ("/quant/coach-core.js","/quant/coach-lots.js","/quant/preview-chart.js","/quant/chart.js","/quant/engine.js"):
            body=(ROOT/urlsplit(self.path).path.lstrip("/")).read_bytes();ty="application/javascript"
        elif self.path.startswith('/api/workspace/modules'):
            body=json.dumps(catalogue()).encode();ty="application/json"
        elif self.path.startswith('/api/scanner/chart'):
            if "test-owner=1" not in self.headers.get("Cookie",""):
                self.send_response(401);self.end_headers();return
            if "sym=XAUUSD" in self.path:
                bars=[[b["time"],b["open"],b["high"],b["low"],b["close"]] for b in FIXTURE["charts"]["15"]]
                body=json.dumps({"sym":"XAUUSD","tf":15,"bars":bars,"digits":2,"name":"Gold","live":True}).encode();ty="application/json"
                self.send_response(200);self.send_header("Content-Type",ty);self.end_headers();self.wfile.write(body);return
            bars=[[b["time"],b["open"]/3000,b["high"]/3000,b["low"]/3000,b["close"]/3000] for b in FIXTURE["charts"]["15"]]
            body=json.dumps({"sym":"EURUSD","tf":15,"bars":bars,"digits":5,"name":"Euro / dollar","live":True,"trades":[],"levels":[{"price":1.1667,"name":"Fixture level"}],"zones":[{"kind":"demand","from":bars[-10][0],"top":1.167,"bottom":1.166,"tf":60,"fresh":True}],"vwap":[]}).encode();ty="application/json"
        elif self.path.startswith('/api/scanner/state'):
            body=json.dumps({"ready":False,"private":"test-owner=1" in self.headers.get("Cookie",""),"gold_mode":False,"rules":{},"auto":False,"markets":[{"s":"EURUSD","raw":55}]}).encode();ty="application/json"
        elif urlsplit(self.path).path in ("/quant","/command","/os","/city","/gold","/training"):
            # Fixture program document only: real route and shell navigation tested,
            # no simulated market data added to production.
            path=urlsplit(self.path).path
            body=('<!doctype html><html><head><title>Test '+path+'</title></head><body><h1 id="fixtureProgram">'+path+'</h1><a href="/os" id="goOS" target="_blank">Open OS</a></body></html>').encode();ty="text/html"
        elif self.path.startswith("/scanner-file/"):
            name=urlsplit(self.path).path.split("/")[-1]
            q=ROOT/"static"/name
            if not q.is_file():
                self.send_response(404);self.end_headers();return
            body=q.read_bytes();ty="application/javascript" if name.endswith(".js") else "text/css" if name.endswith(".css") else "font/woff2"
        elif urlsplit(self.path).path in ("/scanner","/"):
            body=(ROOT/"scanner.html").read_bytes();ty="text/html"
        elif urlsplit(self.path).path=="/trade-room":
            body=(ROOT/"trade_room.html").read_bytes();ty="text/html"
        else:
            self.send_response(404);self.end_headers();return
        self.send_response(200);self.send_header("Content-Type",ty);self.end_headers();self.wfile.write(body)
    def log_message(self,*a): pass
def run():
    http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            path=os.getenv("CHROMIUM_EXECUTABLE") or os.getenv("HAZVIEW_CHROMIUM")
            browser=p.chromium.launch(headless=True,executable_path=path or None,args=["--no-sandbox"])
            for width in (320,390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
                page.goto(f"http://127.0.0.1:{http.server_port}/trade-room")
                page.wait_for_function("document.querySelector('#price').textContent === '$3500.00'")
                def check_width():
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
                check_width()
                page.wait_for_selector('#chart[data-chart-engine=hazview] canvas')
                page.wait_for_function("document.querySelector('#chart-status').textContent.includes('HazView · Closed')")
                assert page.locator("#chart canvas").count()==2
                page.wait_for_function("""()=>{const c=document.querySelector('#chart canvas'),a=c?.getContext('2d').getImageData(0,0,c.width,c.height).data;if(!a)return false;for(let i=0;i<a.length;i+=4)if(a[i]===41&&a[i+1]===98&&a[i+2]===255)return true;return false}""")

                assert page.locator("#scanner-evidence").get_by_text("Waiting for confirmation",exact=True).is_visible()
                assert page.locator("#scanner-evidence").get_by_text("No armed strategies",exact=True).is_visible()
                assert page.evaluate("getComputedStyle(document.body).backgroundColor")=="rgb(8, 18, 24)"
                body_gradient=page.evaluate("getComputedStyle(document.body).backgroundImage")
                assert "rgb(12, 41, 65)" in body_gradient and "38%" in body_gradient and "84%" in body_gradient
                glow_gradient=page.locator("#desk .card.glow").evaluate("el=>getComputedStyle(el).backgroundImage")
                assert "125deg" in glow_gradient and "rgb(18, 54, 81)" in glow_gradient
                glow_shadow=page.locator("#desk .card.glow").evaluate("el=>getComputedStyle(el).boxShadow")
                assert "inset" in glow_shadow and "0.1" in glow_shadow,glow_shadow
                assert page.evaluate("document.documentElement.dataset.terminalAccent")== "ice"
                page.evaluate("document.fonts.ready")
                assert page.evaluate("getComputedStyle(document.body).fontFamily.startsWith('system-ui')")
                assert "linear-gradient" in page.locator("#desk .card.glow").evaluate("el=>getComputedStyle(el).backgroundImage")
                assert page.locator("#desk .card.glow").evaluate("el=>parseFloat(getComputedStyle(el).borderRadius)")>=17
                assert "rgba" in page.locator("#desk .card.glow").evaluate("el=>getComputedStyle(el).boxShadow")
                assert page.locator(".nav button[aria-selected=true]").first.evaluate("el=>getComputedStyle(el).boxShadow")!="none"
                assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--neon').trim()")=="#00f0ff"
                for accent,neon in (("ice","#00f0ff"),("ember","#ffad71"),("blue","#6cb4ff"),("violet","#c399ff"),("crimson","#ff8ca4"),("emerald","#43e5bc")):
                    page.locator("#terminalTheme").select_option(accent)
                    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--neon').trim()")==neon
                    expect(page.locator("body")).to_have_css("background-color","rgb(8, 18, 24)")
                    assert "radial-gradient" in page.evaluate("getComputedStyle(document.body).backgroundImage")
                    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--panel').trim()")=="#0f1c26"
                page.locator("#terminalTheme").select_option("ice")
                if width==390 and os.getenv("HAZWAY_STYLE_SCREENSHOTS"):
                    out=Path(os.environ["HAZWAY_STYLE_SCREENSHOTS"]);out.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(out/"mobile-desk-fixture.png"))
                page.locator("#workspace-toggle").click()
                assert page.locator("#workspace-tools").is_visible()
                for dest in ["live","auto","results","lab","bots","markets","settings"]:
                    assert page.locator(f'#workspace-tools a[href="/scanner#{dest}"]').count()==1
                page.get_by_role("button",name="Close workspace tools").click()
                assert not page.locator("#workspace-tools").is_visible()
                page.locator("#tf").get_by_role("button",name="15m",exact=True).click()
                page.wait_for_function("document.querySelector('#chart-status').textContent.includes('15m')")
                page.get_by_role("button",name="Analysis",exact=True).click()
                assert page.locator("#desk").is_visible() and page.locator("#analysis").is_visible() and page.locator("#news").is_visible() and page.locator("#lots").is_visible()
                assert page.locator("#zones").is_visible()
                if width==390 and os.getenv("HAZWAY_STYLE_SCREENSHOTS"):
                    page.locator(".coach").scroll_into_view_if_needed()
                    page.screenshot(path=str(out/"mobile-analysis-fixture.png"))
                page.get_by_text("C · Key liquidity zones",exact=True).click()
                assert page.locator("#zones").is_hidden()
                page.get_by_text("C · Key liquidity zones",exact=True).click()
                assert page.locator("#zones").is_visible() and "M5 supply/demand · demand" in page.locator("#zones").inner_text()
                assert page.locator("#analysis-chart").is_visible()
                page.wait_for_selector('#analysis-chart[data-chart-engine=hazview] canvas')
                page.wait_for_function("document.querySelector('#analysis-chart-status').textContent.includes('HazView')")

                assert page.locator("#poi-title").inner_text().startswith("Demand")
                check_width()
                page.get_by_role("button",name="News",exact=True).click()
                page.get_by_label("Dollar index scenario").select_option("1")
                assert "+1 / 6" in page.locator("#manual-score").inner_text()
                page.get_by_role("button",name="Restore automatic inputs ↻").click()
                assert "— / 6" in page.locator("#manual-score").inner_text()
                check_width()
                page.get_by_role("button",name="Lots",exact=True).click()
                assert page.get_by_role("link",name="Open lot-size calculator ↗").get_attribute("href")=="/scanner#workspace-lots"
                page.locator("#change-plan").click()
                for k,v in {"equity":"1000","risk":"1","distance":"10","fx":".8","spread":".3"}.items():page.locator("#lot-"+k).fill(v)
                assert page.locator("#lot-size").inner_text()=="— lots"
                page.locator("#lot-confirm").check()
                assert page.locator("#lot-size").inner_text()=="0.01 lots"
                assert "+£8.24" in page.locator("#lot-profit1").inner_text()
                assert "+£82.40" in page.locator("#lot-profit10").inner_text()
                assert page.locator("#lot-forecast tr").count()==10
                page.locator("#lot-save").click()
                assert "Saved 0.01 lots" in page.locator("#lot-saved").inner_text()
                assert "10R goal £1,082.40" in page.locator("#lot-saved").inner_text()
                assert "Max stop 10.00" in page.locator("#lot-saved").inner_text()
                assert page.locator(".nav").evaluate("el=>Math.abs(el.getBoundingClientRect().bottom-innerHeight)<2")
                check_width()
                page.get_by_role("button",name="Analysis",exact=True).click()
                page.get_by_role("button",name="Pause",exact=True).click()
                assert "Paused" in page.locator("#notice").inner_text()
                expect(page.locator("#rating-verdict")).to_have_text("Paused")
                expect(page.locator("#rating-source")).to_contain_text("Paused")
                assert page.locator('[data-panel-freshness][data-state=paused]').count()>=15
                page.get_by_role("button",name="Resume",exact=True).click()
                expect(page.locator("#rating-verdict")).to_have_text("Bullish")
                expect(page.locator("#rating-source")).to_contain_text("confirmed close")
                if width==390:
                    route_pattern="**/api/desk/trade-room"
                    page.route(route_pattern,lambda route:route.fulfill(json={**FIXTURE,"as_of":time.time()-90}))
                    page.locator("#refresh").click()
                    expect(page.locator("#rating-verdict")).to_contain_text("Stale")
                    expect(page.locator("#notice")).to_contain_text("stale")
                    page.unroute(route_pattern)
                    page.route(route_pattern,lambda route:route.fulfill(json={**FIXTURE,"as_of":time.time(),"technicals":[{"tf":60,"state":"observed","trend":"DOWN","as_of":time.time()-1}],"quote":{**FIXTURE["quote"],"at":time.time()-1}}))
                    page.locator("#refresh").click()
                    expect(page.locator("#rating-verdict")).to_have_text("Bearish")
                    page.unroute(route_pattern)
                page.get_by_role("button",name="Desk",exact=True).click()
                page.wait_for_function("document.querySelector('#price').textContent === '$3500.00'")
                assert not errors,errors
                print(f"Trade room {width}px: one-page anchors, chart, scenario lab, lot link, pause/resume passed")
                page.close()
            # Owner-only single-page context; synthetic readiness is isolated
            # to this fixture. It still exercises the actual JS, endpoint and controls.
            for width in (320,390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                base=f"http://127.0.0.1:{http.server_port}"
                page.goto(base+"/scanner#live")
                page.wait_for_function("D && D.private===false")
                assert page.locator("#sharedPlan").is_hidden()
                assert page.locator("#homeChart canvas").count()==0
                page.evaluate("""()=>{D.ready=true;D.count={scored:17,total:20};D.ts=Date.now()/1000;D.risk={open:2};updateScanPulse()}""")
                expect(page.locator("#pulseScanned")).to_have_text("17/20")
                expect(page.locator("#pulsePaper")).to_have_text("2")
                assert page.locator("#homeTickPrice").inner_text()=="—"
                page.context.add_cookies([{"name":"test-owner","value":"1","url":base}])
                page.reload();page.wait_for_function("D && D.private===true")
                page.evaluate("""async()=>{D.ready=true;document.querySelector('#app').hidden=false;viewV();await Promise.all([sharedPlanRefresh(),homeRefresh()])}""")
                assert page.locator("#sharedPlan").is_visible()
                assert "demand 3,499.00 – 3,501.00" in page.locator("#sharedPlanGrid").inner_text()
                assert "No armed strategies" in page.locator("#sharedPlanGrid").inner_text()
                assert page.locator("#sharedPlan").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                assert page.locator("#overview #quickPrograms").is_visible()
                assert page.locator("#homeChart[data-chart-engine=hazview] canvas").count()==2
                assert "15m scanner candles" in page.locator("#homeChartStatus").inner_text()
                expect(page.locator("#homeTickPrice")).to_have_text("3,500.30",timeout=5000)
                expect(page.locator("#homeTickStatus")).to_contain_text("Live midpoint")
                assert page.locator("#homeTickPath").get_attribute("d")
                assert page.locator("#terminalTheme").is_visible()
                assert page.locator('#tabs button[data-tab="live"]').evaluate("el=>getComputedStyle(el).boxShadow")!="none"
                assert "Planned 100–130-pip TP1" in page.locator("#homeEvidenceRows > div").first.inner_text()
                assert "1 / 1 hit (100%)" in page.locator("#homeEvidenceRows > div").first.inner_text()
                assert "12 observed · 4 modeled entries · 2 pending" in page.locator("#homeTargetStudy").inner_text()
                assert "Real money: NOT CLEARED" in page.locator("#homeQuantReadiness").inner_text()
                assert "Broker specifications verified" in page.locator("#homeQuantReadiness").inner_text()
                assert "2 / 3 hit (67%)" in page.locator("#homeEvidenceRows").inner_text()
                assert "1 / 2 hit (50%)" in page.locator("#homeEvidenceRows").inner_text()
                assert page.locator("#overview iframe").count()==0
                assert page.locator("#overviewSummary .ovKpis").is_visible()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),width
                page.evaluate("D.private=false;sharedPlanRefresh();homeRefresh()")
                assert page.locator("#sharedPlan").is_hidden()
                assert page.locator("#sharedPlanGrid").inner_text()==""
                assert page.locator("#homeChart canvas").count()==0
                assert page.locator("#homeTickPrice").inner_text()=="—"
                assert page.locator("#homeTickPath").get_attribute("d")==""
                assert page.locator("#homeEvidenceRows").inner_text()==""
                assert page.locator("#homeEvidence").is_hidden()
                # Actual Strategies card, separate from validated/armed rows.
                reg={"count":5,"candidates":[{"id":f"{i:020x}","name":f"Fixture watch {i}","rules":"fixture only","tf":5,"last_check":{"at":time.time(),"detected":False},"watch_eligible":True,"review":"awaiting owner review","profile":{"known":13,"entered":16,"tp1_lower_bound":.375,"stressed_R_known":1.887},"forward":{"state":"recorded","target_pips":130,"observed":4,"entered":3,"resolved":2,"tp1_hits":1,"stressed_R":-.25,"resolved_utc_days":1}} for i in range(5)],"watch_receipt":{"available":5,"checkpoint":time.time(),"due":5,"checked":5,"errors":0}}
                page.evaluate("(g)=>{D.ready=true;D.candidate_registry=g;show('lab')}",reg)
                expect(page.locator("#labGoldWatch tbody tr")).to_have_count(5)
                expect(page.locator("#labGoldWatch .candidate-watch")).to_have_count(5)
                assert "13/16" in page.locator("#labGoldWatch").inner_text()
                assert "Forward 130p: 2/3 resolved · TP1 1/3 · -0.25R stressed" in page.locator("#labGoldWatch").inner_text()
                expect(page.locator("#labGoldWatch button[data-candidate-review]")).to_have_count(0)
                page.evaluate("D.private=true;labV()")
                expect(page.locator("#labGoldWatch button[data-candidate-review]")).to_have_count(5)
                seen=[]
                def review_route(r):
                    seen.append(r.request.post_data_json)
                    reg["candidates"][0]["review"]="approved for paper forward review"
                    r.fulfill(json={"ok":True,"activation":False})
                page.route("**/api/desk/candidates/review",review_route)
                page.route("**/api/desk/candidates",lambda r:r.fulfill(json=reg))
                page.once("dialog",lambda d:d.accept())
                page.locator("#labGoldWatch button[data-candidate-review]").first.click()
                expect(page.locator("#labGoldWatch button[data-candidate-review]")).to_have_count(4)
                assert seen==[{"id":"0"*20,"confirm":"paper-forward-review"}]
                page.evaluate("D.candidate_registry.watch_receipt.checkpoint-=300;labV()")
                expect(page.locator("#labGoldWatch .candidate-watch")).to_have_count(0)
                assert "awaiting fresh scan" in page.locator("#labGoldWatch").inner_text()
                # Harrison's actual Auto > Gold list, not just Lab.
                page.evaluate("""()=>{D.candidate_registry.watch_receipt.checkpoint=Date.now()/1000;D.candidate_registry.last_due_receipt={checkpoint:Date.now()/1000,checked:5,due:5,errors:0,detections:0};for(const c of D.candidate_registry.candidates)c.last_check={at:Date.now()/1000,detected:false};D.gold={core:[],daily:{open:[],rules:0,n:0},needs:[]};document.querySelector('#autoV').innerHTML=goldBox();document.querySelector('#lab').hidden=true;document.querySelector('#auto').hidden=false;}""")
                expect(page.locator("#autoV [data-auto-gold-candidate]")).to_have_count(5)
                assert "5/5 checks" in page.locator("#autoV .autoGoldWatch").inner_text()
                assert "Forward 130p: 2/3 resolved" in page.locator("#autoV .autoGoldWatch").inner_text()
                assert "No setup" in page.locator("#autoV .autoGoldWatch").inner_text()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),width
                page.close()
            # Owner's actual app UI, simulated browser permission/subscription and server receipt.
            page=browser.new_page(viewport={"width":390,"height":844})
            page.context.add_cookies([{"name":"test-owner","value":"1","url":base}])
            page.add_init_script("""window.__scope=null;window.__permission=0;let subscription=null;const reg={scope:location.origin+'/',pushManager:{getSubscription:async()=>subscription,subscribe:async opts=>{if(!opts.userVisibleOnly)throw Error('Subscription must be visible');subscription={toJSON:()=>({endpoint:'fixture',keys:{}}),unsubscribe:async()=>{subscription=null;return true}};return subscription}}};Object.defineProperty(navigator,'serviceWorker',{value:{register:async(url,opts)=>{window.__scope=[url,opts.scope];return reg},ready:Promise.resolve(reg),getRegistration:async()=>reg}});Object.defineProperty(window,'Notification',{value:{permission:'default',requestPermission:async()=>{window.__permission++;Notification.permission='granted';return 'granted'}}});window.PushManager=function(){};""")
            dev="a"*64; received=[];status={"registered":False,"last_test":None}
            def phone_route(r):
                path=urlsplit(r.request.url).path
                if path.endswith("/key"):r.fulfill(json={"public_key":"AQID"});return
                if path.endswith("/subscribe"):status["registered"]=True;received.append("subscribe");r.fulfill(json={"device":dev});return
                if path.endswith("/test"):received.append("test");status["last_test"]={"event":"test:fixture","state":"device receipt"};r.fulfill(json={"event":"test:fixture","results":["push service accepted"]});return
                if path.endswith("/unsubscribe"):received.append("unsubscribe");status["registered"]=False;r.fulfill(json={"ok":True});return
                if path.endswith("/device-status"):r.fulfill(json=status);return
                r.fulfill(status=404)
            page.route("**/notifications/**",phone_route)
            page.goto(base+"/scanner#settings")
            page.wait_for_function("D&&D.private===true")
            page.evaluate("D.ready=true;document.querySelector('#app').hidden=false;show('settings')")
            expect(page.locator("#pushSettings")).to_be_visible()
            expect(page.locator("#phonePushEnable")).to_be_enabled()
            page.locator("#phonePushEnable").click()
            expect(page.locator("#phonePushStatus")).to_contain_text("Enabled.")
            assert page.evaluate("window.__scope")==["/hazway-sw.js","/"]
            assert page.evaluate("window.__permission")==1
            page.locator("#phonePushTest").click()
            expect(page.locator("#phonePushStatus")).to_have_text("Test displayed on this device.")
            page.locator("#phonePushDisable").click()
            expect(page.locator("#phonePushStatus")).to_have_text("Notifications disabled for this device.")
            assert received==["subscribe","test","unsubscribe"]
            page.evaluate("D.private=false;setV()")
            expect(page.locator("#pushSettings")).to_be_hidden()
            page.close()
            # Native Scanner navigation: a real isolated room, no duplicate scanner pages/data.
            for width in (390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                page.goto(f"http://127.0.0.1:{http.server_port}/scanner#trade-room")
                expect(page.locator("body")).to_have_css("background-color","rgb(8, 18, 24)")
                assert "rgb(12, 41, 65)" in page.evaluate("getComputedStyle(document.body).backgroundImage")
                page.wait_for_selector("#tradeRoomFrame",state="visible")
                frame=page.frame_locator("#tradeRoomFrame")
                frame.locator("#price").wait_for(state="visible")
                page.wait_for_function("document.querySelector('#tradeRoomFrame').contentDocument.querySelector('#price').textContent === '$3500.00'")
                assert frame.locator("header").is_hidden()
                frame.get_by_role("button",name="Analysis",exact=True).click()
                assert frame.locator("#analysis-chart").is_visible()
                assert page.get_by_role("tab",name="Trade Room").get_attribute("aria-selected")=="true"
                for label,iname in [("Live","live"),("Auto trader","auto"),("Results","results"),("Strategy lab","lab"),("Bots","bots"),("Markets","markets")]:
                    assert page.locator(f'#tabs button[data-tab="{iname}"]').get_attribute("aria-controls")==iname
                page.get_by_role("tab",name="Live",exact=True).click()
                assert page.locator("#tradeRoomFrame").is_hidden()
                assert page.get_by_role("tab",name="Live",exact=True).get_attribute("aria-selected")=="true"
                page.get_by_role("tab",name="Trade Room").click()
                assert frame.locator("#analysis-chart").is_visible()
                frame.get_by_role("link",name="XAUUSD ↗").click()
                page.wait_for_function("location.hash==='#workspace-chart'")
                page.wait_for_selector("#workspaceOwner",state="visible")
                page.get_by_role("tab",name="Trade Room").click()
                assert frame.locator("#analysis-chart").is_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
                print(f"Scanner workspace {width}px: same-origin embedded analysis; native tabs preserved; room state survives tab switches")
                page.close()
            for width in (320,390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                page.goto(f"http://127.0.0.1:{http.server_port}/scanner#workspace")
                page.wait_for_selector(".ws-card")
                for label in ("Hazway H · Brain","Strategy OS","Core · Command Centre","Gold Trade Room","HazView charts","Hazway City"):
                    assert page.locator("#workspaceMenu").get_by_role("link",name=label,exact=False).is_visible(),label
                assert page.locator(".ws-card").count()==27
                page.get_by_role("searchbox",name="Find a Hazway program").fill("order flow")
                assert page.locator(".ws-card").count()==1
                assert page.locator("#workspaceMenu").get_by_role("link",name="Order flow",exact=False).is_visible()
                page.get_by_role("searchbox",name="Find a Hazway program").fill("zznoresults")
                assert page.locator(".ws-card").count()==0
                assert page.get_by_text("No matching program. Try a different search.").is_visible()
                page.get_by_role("searchbox",name="Find a Hazway program").fill("")
                assert page.locator(".ws-card").count()==27
                # Owner-only chart stays locked when the scanner session is not private.
                page.get_by_role("link",name="HazView charts",exact=False).click()
                page.wait_for_selector("#workspaceOwner",state="visible")
                assert page.locator("#workspaceFrame").is_hidden()
                page.get_by_role("tab",name="All tools").click() if width<=900 else page.locator("#workspaceAll").click()
                page.get_by_role("link",name="Core · Command Centre",exact=False).click()
                frame=page.frame_locator("#workspaceFrame")
                frame.locator("#fixtureProgram").wait_for()
                assert frame.locator("#fixtureProgram").inner_text()=="/command"
                url_before=page.url
                page.locator("#workspaceFull").click()
                assert page.locator("#workspace").evaluate("e=>e.classList.contains('workspace-focused')")
                assert page.url==url_before
                page.locator("#workspaceFull").click()
                assert not page.locator("#workspace").evaluate("e=>e.classList.contains('workspace-focused')")
                assert page.url.endswith("#workspace-command")
                frame.locator("html.hazway-shell").wait_for()
                frame.locator("#goOS").click()
                page.wait_for_function("location.hash==='#workspace-os'")
                assert len(page.context.pages)==1
                frame.locator("#fixtureProgram").wait_for()
                assert frame.locator("#fixtureProgram").inner_text()=="/os"
                page.go_back();page.wait_for_function("location.hash==='#workspace-command'")
                frame.locator("#fixtureProgram").wait_for()
                assert frame.locator("#fixtureProgram").inner_text()=="/command"
                page.go_forward();page.wait_for_function("location.hash==='#workspace-os'")
                frame.locator("#fixtureProgram").wait_for()
                assert frame.locator("#fixtureProgram").inner_text()=="/os"
                page.get_by_role("tab",name="Live",exact=True).click()
                assert page.locator("#workspace").is_hidden()
                page.locator("#tabs button[data-tab=workspace]").click() if width<=900 else page.locator("#cCharts").click()
                page.wait_for_selector(".ws-card",state="visible")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
                # Sign-in in this isolated test is simulated by a fixture-only cookie.
                page.context.add_cookies([{"name":"test-owner","value":"1","url":f"http://127.0.0.1:{http.server_port}"}])
                page.reload()
                page.wait_for_function("D && D.private===true")
                page.get_by_role("link",name="Trading Coach",exact=False).click()
                frame=page.frame_locator("#workspaceFrame")
                frame.locator("#fixtureProgram").wait_for()
                assert frame.locator("#fixtureProgram").inner_text()=="/quant"
                assert page.locator("#workspaceFrame").evaluate("el=>el.contentWindow.location.pathname+el.contentWindow.location.search+el.contentWindow.location.hash")=="/quant?workspace=scanner#coach"
                frame.locator("html.hazway-shell").wait_for()
                frame.locator("html").evaluate("el=>window.parent.postMessage({type:'hazway-workspace-nav',target:'trade-room'},location.origin)")
                page.wait_for_function("location.hash==='#trade-room'")
                assert page.locator("#tradeRoomFrame").is_visible()
                print(f"Unified workspace {width}px: native tab preservation, all 27 modules, app switching, owner gate, shared chart route passed")
                page.close()
            # Compact phone tabs remain available even while chart tools are open.
            for width in (320,390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                mobile=width<=900
                page.goto(f"http://127.0.0.1:{http.server_port}/scanner#"+("live" if mobile else "trade-room"))
                nav=page.get_by_role("navigation",name="Quick program navigation")
                nav.locator("a").first.wait_for()
                visible=nav.locator("a:visible")
                assert visible.count()==(13 if mobile else 10)
                box=visible.evaluate_all("""els=>els.map(a=>{const r=a.getBoundingClientRect();return {label:a.textContent,left:r.left,right:r.right,top:r.top,bottom:r.bottom,height:r.height}})""")
                assert all(r["left"]>=-1 and r["right"]<=width+1 and r["top"]>=0 and r["bottom"]<844 and r["height"]>=39 for r in box),box
                if mobile:
                    assert page.locator("#tabs button:visible").count()==6
                    assert page.get_by_role("tab",name="HazView chart").is_visible()
                nav.get_by_role("link",name="Core",exact=True).click()
                page.wait_for_function("location.hash==='#workspace-command'")
                page.frame_locator("#workspaceFrame").locator("#fixtureProgram").wait_for()
                assert page.locator('#quickPrograms a[data-tab=workspace-command]').get_attribute("aria-current")=="page"
                if mobile:
                    assert nav.is_hidden()
                    page.get_by_role("tab",name="Live",exact=True).click()
                nav.get_by_role("link",name="Strategy OS",exact=True).click()
                page.wait_for_function("location.hash==='#workspace-os'")
                assert page.locator('#quickPrograms a[data-tab=workspace-os]').get_attribute("aria-current")=="page"
                if mobile:
                    page.get_by_role("tab",name="HazView chart").click()
                else:
                    nav.get_by_role("link",name="HazView",exact=True).click()
                page.wait_for_selector("#workspaceOwner",state="visible")
                assert page.locator("#workspaceFrame").is_hidden()
                if mobile:page.get_by_role("tab",name="Live",exact=True).click()
                nav.get_by_role("link",name="Brain",exact=True).click()
                page.wait_for_function("document.documentElement.dataset.look==='new'")
                assert page.evaluate("location.hash")=="#brain"
                assert page.locator('#quickPrograms a[data-tab=workspace-brain]').get_attribute("aria-current")=="page"
                page.get_by_role("tab",name="Trade Room",exact=True).click()
                assert nav.is_hidden() if mobile else nav.get_by_role("link",name="Replay",exact=True).is_visible()
                if mobile:
                    page.get_by_role("tab",name="All tools").click()
                else:
                    page.locator("#cCharts").click()
                page.wait_for_selector(".ws-card",state="visible")
                assert page.locator(".ws-card").count()==27
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
                page.close()
                print(f"Quick programs {width}px: mobile launcher and six primary tabs, desktop direct links, all 27 tools")
            # The actual native scanner market modal keeps its existing levels,
            # overlay controls and owner restriction while instantiating HazView.
            for width in (390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                base=f"http://127.0.0.1:{http.server_port}"
                page.context.add_cookies([{"name":"test-owner","value":"1","url":base}])
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base+"/scanner")
                page.wait_for_function("D?.private===true")
                page.evaluate("CH.open('EURUSD',15)")
                page.wait_for_selector('#cht[open] #chC[data-chart-engine=hazview] canvas',timeout=12000)
                page.wait_for_function("document.querySelector('#chN').textContent==='EURUSD' && document.querySelector('#chS').textContent.includes('Euro')")
                assert page.locator('#chC canvas').count()==2
                assert page.get_by_role("button",name="Zones",exact=True).is_visible()
                page.get_by_role("button",name="Zones",exact=True).click()
                assert page.get_by_role("button",name="Zones",exact=True).get_attribute("aria-pressed")=="false"
                assert not errors,errors
                page.close()
                print(f"Native Scanner modal {width}px: actual HazView engine, owner, preserved overlay controls")
            # Unlike the route/focus tests above, load the actual HazView client
            # inside the native Scanner shell. The existing deterministic market
            # fixture supplies only synthetic isolated candles. Never use an owner
            # credential or make provider, brokerage or trading requests.
            from hazview_mobile_browser import fixture_for_host as chart_fixture
            for width in (390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                host=f"127.0.0.1:{http.server_port}"
                base="http://"+host
                page.context.add_cookies([{"name":"test-owner","value":"1","url":base}])
                def isolated_chart(r):chart_fixture(r,host)
                page.route("**/*",lambda r:r.continue_() if urlsplit(r.request.url).netloc==host else r.abort())
                page.route(re.compile(r"^"+re.escape(base)+r"/quant(?:[/?]|$)"),isolated_chart)
                page.route("**/api/chart-*",isolated_chart)
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base+"/scanner#workspace-chart")
                page.wait_for_function("D && D.private===true")
                page.wait_for_selector("#workspaceFrame",state="visible")
                chart=page.frame_locator("#workspaceFrame")
                try:chart.locator("#cells .cell").wait_for(timeout=15000)
                except Exception as e:raise AssertionError((width,page.url,[f.url for f in page.frames],errors)) from e
                chart.locator("html").evaluate("""async el=>{
                  for(let i=0;i<200;i++){
                    if(el.ownerDocument.defaultView.eval("typeof cell==='function' && cell()?.chart?.scripts?.some(s=>s.res)"))break;
                    await new Promise(r=>setTimeout(r,50));
                  }
                  const w=el.ownerDocument.defaultView;
                  if(!w.eval("cell()?.chart?.scripts?.some(s=>s.res)"))throw Error("HazView boot unavailable");
                  w.eval("setTf(5)");
                }""")
                chart.locator("html").evaluate("""async el=>{
                  const w=el.ownerDocument.defaultView;
                  for(let i=0;i<200;i++){
                    if(w.eval("cell().tf===5 && JSON.parse(localStorage.hq||'{}').ui?.tf?.[0]===5"))return;
                    await new Promise(r=>setTimeout(r,20));
                  }
                  throw Error("Study navigation was not persisted");
                }""")
                page.locator("#workspaceSelect").select_option("os")
                chart.locator("#fixtureProgram").wait_for()
                assert chart.locator("#fixtureProgram").inner_text()=="/os"
                page.locator("#workspaceSelect").select_option("chart")
                chart.locator("#cells .cell").wait_for()
                chart.locator("html").evaluate("""async el=>{
                  const w=el.ownerDocument.defaultView;
                  for(let i=0;i<200;i++){
                    if(w.eval("typeof cell==='function' && cell()?.tf===5 && cell()?.chart?.d?.t?.length>0"))return;
                    await new Promise(r=>setTimeout(r,50));
                  }
                  throw Error("Saved five-minute chart did not restore");
                }""")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
                page.close()
                print(f"Actual HazView in Scanner {width}px: selected timeframe persists across workspace switch")
            # Exercise actual OS and Training pages, including selected tab survival,
            # shared neutral colours and original semantic market-bias accent.
            for width in (390,1366):
                page=browser.new_page(viewport={"width":width,"height":844})
                host=f"127.0.0.1:{http.server_port}";base="http://"+host
                def actual_modules(r):
                    u=urlsplit(r.request.url)
                    if u.netloc!=host:return r.abort()
                    files={"/os":"os.html","/training":"training_center.html","/static/hz.js":"static/hz.js","/static/hz.css":"static/hz.css"}
                    if u.path in files:
                        path=ROOT/files[u.path]
                        r.fulfill(body=path.read_bytes(),content_type="text/css" if path.suffix==".css" else "application/javascript" if path.suffix==".js" else "text/html")
                    elif u.path=="/api/pulse":r.fulfill(json={"bias":{"bias":"BULLISH","parts":[]},"market":{"open":True}})
                    elif u.path=="/api/training/centre":
                        r.fulfill(json={"readiness":{"ready":True,"checks":[]},"current_cohort":{"scope":"Fixture","groups":{},"roles":{},"cases":[]},"reports":[],"briefings":[],"attempts":[]})
                    elif u.path.startswith("/api/") and u.path!="/api/scanner/state" and u.path!="/api/workspace/modules":r.fulfill(status=503,body="Fixture unavailable")
                    else:r.continue_()
                page.route("**/*",actual_modules)
                page.goto(base+"/scanner#workspace-os")
                f=page.frame_locator("#workspaceFrame")
                f.locator("html.hazway-shell[data-program=os]").wait_for()
                expect(f.locator("body")).to_have_css("background-color","rgb(8, 18, 24)",timeout=4000)
                f.locator("#nav button[data-i='4']").click()
                assert f.locator("#s4").is_visible()
                page.locator("#workspaceSelect").select_option("training")
                f.locator("html.hazway-shell[data-program=training]").wait_for()
                f.locator("#status").wait_for()
                f.get_by_role("button",name="Performance",exact=True).click()
                assert f.get_by_role("button",name="Performance",exact=True).evaluate("el=>getComputedStyle(el).backgroundColor")=="rgb(0, 240, 255)"
                f.get_by_text("Recorded candidate performance",exact=True).wait_for(state="visible")
                page.locator("#workspaceSelect").select_option("os")
                f.locator("#s4").wait_for(state="visible")
                assert f.locator("#nav button[data-i='4']").evaluate("el=>el.classList.contains('on')")
                page.locator("#workspaceSelect").select_option("training")
                f.get_by_text("Recorded candidate performance",exact=True).wait_for(state="visible")
                assert f.get_by_role("button",name="Performance",exact=True).evaluate("el=>el.classList.contains('active')")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
                page.close()
                print(f"Actual OS and Training {width}px: same Scanner theme, real tabs and view persistence")
            browser.close()
    finally:
        http.shutdown()

if __name__=="__main__":run()
