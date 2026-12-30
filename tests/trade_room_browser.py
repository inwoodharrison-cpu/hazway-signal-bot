"""Browser regression using deterministic fixture data; never published."""
import json,os,sys,threading,time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
NOW=int(time.time())
# This is a deterministic browser fixture, never served by production.
FIXTURE={"version":"trade-room-v1","as_of":NOW,"mode":"paper research only","quote":{"state":"streaming","price":3500.0,"at":NOW-1,"source":"test feed"},
    "sessions":[],"market_open":True,"analysis":{"amd":{"phase":"accumulation"},"liquidity":[],"targets":{"observed_above":[],"observed_below":[],"projected":[]}},
    "poi":{"next":"Observe","zones":[{"kind":"M5 supply/demand","side":"demand","top":3501,"bottom":3499,"at_zone":True,"color":"orange"}]},
    "technicals":[],"fib":[],"previous_levels":[],"verdict":"mixed","charts":{str(t):[{"time":NOW-t*60*i,"open":3500,"high":3501,"low":3499,"close":3500} for i in range(40,0,-1)] for t in (1,5,15,30,60,120,240,1440)},
    "fundamentals":{"available":0,"possible":6,"score":None,"bias":"insufficient data","factors":[{"label":n,"value":None,"score":None,"source":"test fixture"} for n in ("Dollar index","Silver","US nominal 10Y","10Y real yield","Effective Fed funds rate","GLD holdings")]},
    "news":{"events":[],"primary_fresh":False,"official_sources":{}}}
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/live-stream'):
            body=b': test stream\n\n';ty='text/event-stream'
        elif self.path.startswith('/api/desk/trade-room'):
            body=json.dumps({**FIXTURE,"as_of":time.time(),"quote":{**FIXTURE["quote"],"at":time.time()-1}}).encode();ty="application/json"
        elif self.path in ("/quant/coach-core.js","/quant/coach-lots.js"):
            body=(ROOT/self.path.lstrip("/")).read_bytes();ty="application/javascript"
        elif self.path=="/trade-room":
            body=(ROOT/"trade_room.html").read_bytes();ty="text/html"
        else:
            self.send_response(404);self.end_headers();return
        self.send_response(200);self.send_header("Content-Type",ty);self.end_headers();self.wfile.write(body)
    def log_message(self,*a): pass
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
            page.get_by_role("button",name="15m",exact=True).click()
            page.wait_for_function("document.querySelector('#chart-status').textContent.includes('15m')")
            page.get_by_role("button",name="Analysis",exact=True).click()
            page.get_by_text("C · Key liquidity zones",exact=True).click()
            assert page.locator("#zones").is_visible() and "M5 supply/demand · demand" in page.locator("#zones").inner_text()
            assert page.locator("#analysis-chart").is_visible()
            assert page.locator("#poi-title").inner_text().startswith("Demand")
            check_width()
            page.get_by_role("button",name="News",exact=True).click()
            page.get_by_label("Dollar index scenario").select_option("1")
            assert "+1 / 6" in page.locator("#manual-score").inner_text()
            page.get_by_role("button",name="Restore automatic inputs ↻").click()
            assert "— / 6" in page.locator("#manual-score").inner_text()
            check_width()
            page.get_by_role("button",name="Lots",exact=True).click()
            assert page.get_by_role("link",name="Open lot-size calculator ↗").get_attribute("href")=="/quant#lots"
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
            assert page.locator(".nav").evaluate("el=>Math.abs(el.getBoundingClientRect().bottom-innerHeight)<2")
            check_width()
            page.get_by_role("button",name="Analysis",exact=True).click()
            page.get_by_role("button",name="Pause",exact=True).click()
            assert "Paused" in page.locator("#notice").inner_text()
            page.get_by_role("button",name="Resume",exact=True).click()
            page.get_by_role("button",name="Desk",exact=True).click()
            page.wait_for_function("document.querySelector('#price').textContent === '$3500.00'")
            assert not errors,errors
            print(f"Trade room {width}px: tabs, chart, scenario lab, lot link, pause/resume passed")
            page.close()
        browser.close()
finally:
    http.shutdown()
