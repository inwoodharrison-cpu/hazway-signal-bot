"""Verify group-board display and filtering using deterministic research fixtures only."""
import json,os,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
NOW=time.time()
GROUP={"channel":"test-source","since":NOW-86400,"calls":3,"closed":2,"wins":1,"losses":1,"break_even":0,"win_rate":50,"net_r":.5,"avg_r":.25,"profit_factor":1.5,"max_dd_r":1,"edited":1,"deleted":0,"ranked":False,"coverage":66.7,"outcomes":{"TP1":1,"SL":1,"awaiting replay":1},"legacy_closed":2,"legacy_net_r":1.5,"last_checked":NOW,"last_success":NOW,"feed_status":"fresh","trades":[{"link":"https://t.me/test_source/123","time":NOW-180,"side":"BUY","entry":3500,"sl":3490,"tp1":3515,"status":"TP1","r":1.5,"edited":True,"deleted":False,"first_seen":NOW-120,"legacy_status":"TP1","legacy_r":1.5,"evaluated_at":NOW-50}]}
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path)
        if path.path=="/groups":body=(ROOT/"groups.html").read_bytes();ct="text/html"
        elif path.path=="/api/groups":
            days=int(parse_qs(path.query).get("days",["0"])[0])
            body=json.dumps({"groups":[GROUP],"method":"capture-time-v2","min_ranked":30,"days":days,"generated_at":NOW,"price_source":"Fixture data; OANDA BID production replay"}).encode();ct="application/json"
        else:
            self.send_response(404);self.end_headers();return
        self.send_response(200);self.send_header("Content-Type",ct);self.end_headers();self.wfile.write(body)
    def log_message(self,*a):pass
srv=ThreadingHTTPServer(("127.0.0.1",0),H);threading.Thread(target=srv.serve_forever,daemon=True).start()
try:
    with sync_playwright() as p:
        br=p.chromium.launch(headless=True,executable_path=os.getenv("HAZVIEW_CHROMIUM") or None,args=["--no-sandbox"])
        for w in (320,1366):
            pg=br.new_page(viewport={"width":w,"height":800});errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{srv.server_port}/groups")
            pg.wait_for_function("document.querySelector('#closed').textContent==='2'")
            assert pg.locator("#ranked").inner_text()=="0"
            pg.get_by_text("@test-source",exact=False).first.click()
            assert pg.get_by_text("Legacy replay:",exact=False).is_visible()
            assert pg.get_by_text("Original public post ↗",exact=True).is_visible()
            pg.locator("#filter").select_option("ranked")
            assert pg.get_by_text("No groups match this filter.",exact=False).is_visible()
            pg.locator("#filter").select_option("all")
            pg.locator("#search").fill("missing")
            assert pg.get_by_text("No groups match this filter.",exact=False).is_visible()
            pg.locator("#search").fill("")
            pg.locator("#days").select_option("7")
            pg.wait_for_function("document.querySelector('#status').textContent.includes('Updated')")
            assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            print(f"Group board {w}px: actual filter, legacy separation, original link, sample gate passed")
            pg.close()
        br.close()
finally:srv.shutdown()
