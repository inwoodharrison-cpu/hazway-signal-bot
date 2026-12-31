"""Actual desktop/mobile call controls, with synthetic speech recognition only."""
import os, threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
from trade_room_browser import Handler

MOCK="""window.__micStarts=0;window.__micStops=0;window.__mic=null;
class TestSR {
 start(){window.__micStarts++;window.__mic=this;}
 abort(){window.__micStops++;if(window.__mic===this)window.__mic=null;}
}
window.SpeechRecognition=TestSR;window.webkitSpeechRecognition=TestSR;
window.__say=t=>{const r=window.__mic;if(!r)throw Error('No active mic');r.onresult({resultIndex:0,results:[{0:{transcript:t},length:1,isFinal:true}]})};"""

def run():
    http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{http.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM_EXECUTABLE") or None,args=["--no-sandbox"])
            for width,height in ((320,640),(390,844),(1366,844)):
                page=browser.new_page(viewport={"width":width,"height":height})
                errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
                page.add_init_script(MOCK)
                page.goto(base+"/trade-room")
                expect(page.locator("#price")).to_have_text("$3500.00")
                assert page.evaluate("__micStarts") == 0
                page.locator("#hTalk").click()
                expect(page.locator("#talk")).to_be_visible()
                expect(page.locator("#tkS")).to_have_text("Listening")
                expect(page.locator("#tkA")).to_contain_text("No wake word needed")
                assert page.evaluate("__micStarts")==1
                page.locator("#tkMute").click()
                page.evaluate("__say('show news')")
                expect(page.locator("#tkA")).to_have_text("Showing the news and calendar.")
                expect(page.locator("[data-tab=news]")).to_have_attribute("aria-selected","true")
                page.wait_for_timeout(400)
                page.evaluate("__say('hang up')")
                expect(page.locator("#talk")).to_be_hidden()
                assert page.evaluate("__mic===null")
                page.locator("#hTalk").click()
                page.evaluate("__mic.onerror({error:'not-allowed'})")
                expect(page.locator("#talk")).to_be_visible()
                expect(page.locator("#tkS")).to_have_text("Microphone unavailable")
                expect(page.locator("#tkA")).to_contain_text("Allow microphone access")
                assert page.evaluate("__mic===null")
                page.locator("#tkEnd").click()
                expect(page.locator("#talk")).to_be_hidden()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                page.goto(base+"/scanner#live")
                page.wait_for_function("D!==null")
                page.context.add_cookies([{"name":"test-owner","value":"1","url":base}])
                page.reload();page.wait_for_function("D?.private===true")
                page.evaluate("D.ready=true;document.querySelector('#app').hidden=false;viewV()")
                expect(page.locator("#homeCallJarvis")).to_be_visible()
                assert page.evaluate("__micStarts")==0
                page.locator("#homeCallJarvis").click()
                expect(page.locator("#talk")).to_be_visible()
                expect(page.locator("#tkA")).to_contain_text("No wake word needed")
                page.locator("#tkEnd").click()
                expect(page.locator("#talk")).to_be_hidden()
                page.get_by_role("tab",name="Trade Room").click()
                expect(page.locator("#roomCallJarvis")).to_be_visible()
                page.locator("#roomCallJarvis").click()
                expect(page.locator("#talk")).to_be_visible()
                page.locator("#tkEnd").click()
                expect(page.locator("#talk")).to_be_hidden()
                assert not errors,errors
                page.close()
                print(f"Direct calls {width}px: one tap, no wake word, actual local navigation, hang up, denied mic, shared scanner route")
            browser.close()
    finally:http.shutdown()

if __name__=="__main__":run()
