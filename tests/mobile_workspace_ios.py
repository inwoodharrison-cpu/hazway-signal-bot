"""iPhone-like WebKit touch and viewport acceptance; actual clients, synthetic fixtures."""
import re, threading, sys
from pathlib import Path
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0,str(Path(__file__).resolve().parent))
from trade_room_browser import Handler
from hazview_mobile_browser import fixture_for_host

def main():
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    host=urlsplit(base).netloc
    try:
        with sync_playwright() as p:
            browser=p.webkit.launch(headless=True)
            for w,h in ((320,568),(390,844),(430,932),(844,390),(932,430)):
                context=browser.new_context(viewport={"width":w,"height":h}, is_mobile=True,
                    has_touch=True, device_scale_factor=3, user_agent=p.devices["iPhone 13"]["user_agent"])
                page=context.new_page()
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.route("**/*",lambda r:r.continue_() if urlsplit(r.request.url).netloc==host else r.abort())
                page.route(re.compile(r"^"+re.escape(base)+r"/quant(?:[/?]|$)"),lambda r:fixture_for_host(r,host))
                page.route("**/api/chart-*",lambda r:fixture_for_host(r,host))
                page.goto(base+"/scanner#live")
                try:page.wait_for_function("D!==null",timeout=15000)
                except Exception as exc:raise AssertionError((w,h,"Scanner client did not initialize",errors,page.locator("body").inner_text()[:500])) from exc
                assert page.evaluate("Math.abs(innerWidth-"+str(w)+")<=1"),(w,h)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(w,h)
                assert page.locator("#tabs button:visible").count()==6
                assert all(r["w"]>=44 and r["h"]>=44 for r in page.locator("#tabs button:visible").evaluate_all("els=>els.map(e=>({w:e.getBoundingClientRect().width,h:e.getBoundingClientRect().height}))"))
                page.get_by_role("tab",name="HazView chart").tap()
                page.locator("#workspaceOwner").wait_for(state="visible")
                # Owner cookie is isolated test-only.
                context.add_cookies([{"name":"test-owner","value":"1","url":base}])
                page.reload()
                page.wait_for_function("D?.private===true")
                frame=page.frame_locator("#workspaceFrame")
                frame.locator("#cells .cell").wait_for(state="visible",timeout=20000)
                page.wait_for_function("""() => {
                  const f=document.querySelector('#workspaceFrame')?.getBoundingClientRect(), n=document.querySelector('#tabs')?.getBoundingClientRect();
                  return f && n && f.height>200 && f.bottom<=n.top+3;
                }""",timeout=8000)
                expect(page.locator("#quickPrograms")).to_be_hidden()
                measured=frame.locator("#cells").bounding_box()["height"];assert measured>100,(w,h,measured,page.locator("#workspaceFrame").bounding_box(),page.locator("#tabs").bounding_box())
                page.get_by_role("tab",name="Trade Room").tap()
                room=page.frame_locator("#tradeRoomFrame")
                room.locator("#chart[data-chart-engine=hazview] canvas").first.wait_for(state="visible",timeout=12000)
                expect(room.locator("#chart canvas").first).to_have_css("touch-action","pan-y")
                # Both chart and rating timeframe groups are visible on the unified desk.
                expect(room.locator("#analysis")).to_be_visible()
                expect(room.locator("#news")).to_be_visible()
                expect(room.locator("#lots")).to_be_visible()
                room.locator("#tf").get_by_role("button",name="15m",exact=True).tap()
                expect(room.locator("#chart-status")).to_contain_text("15m")
                page.wait_for_function("document.querySelector('#tradeRoomFrame').getBoundingClientRect().bottom<=document.querySelector('#tabs').getBoundingClientRect().top+3")
                page.get_by_role("tab",name="All tools").tap()
                page.locator(".ws-card").first.wait_for(state="visible")
                assert page.locator(".ws-card").count()==27
                assert not errors,errors
                print(f"WebKit iPhone-like {w}x{h}: six large touch tabs; chart and room fit above bottom tabs; owner gate and all 27 tools")
                context.close()
            browser.close()
    finally:server.shutdown()
if __name__=="__main__":main()
