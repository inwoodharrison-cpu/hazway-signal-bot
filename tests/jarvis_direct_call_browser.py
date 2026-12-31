"""Actual desktop/mobile call controls, with synthetic speech recognition only."""
import os, threading, json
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
                asked=[]
                def answer_route(route):
                    asked.append(route.request.post_data_json["question"])
                    route.fulfill(json={"ok":True,"answer":"Gold Signal Bot: 2 published paper calls; Gold Auto: 1 paper trade opened.","action":None})
                page.route("**/api/scanner/jarvis/ask",answer_route)
                page.goto(base+"/trade-room")
                expect(page.locator("#price")).to_have_text("$3500.00")
                assert page.evaluate("__micStarts") == 0
                page.locator("#hTalk").click()
                expect(page.locator("#talk")).to_be_visible()
                expect(page.locator("#tkS")).to_have_text("Listening")
                expect(page.locator("#tkA")).to_contain_text("No wake word needed")
                assert page.evaluate("__micStarts")==1
                expect(page.locator("#tkDetails")).to_be_hidden()
                assert page.locator("#talk").bounding_box()["height"]<=64
                assert page.locator("#talk .tkWave i").count()==5
                page.locator("#tkToggle").click()
                expect(page.locator("#tkDetails")).to_be_visible()
                page.locator("#tkMute").click()
                page.evaluate("__say('have we made any trades?')")
                expect(page.locator("#tkA")).to_contain_text("2 published paper calls")
                assert asked==["have we made any trades?"] or asked==["have we made any trades"]
                page.wait_for_timeout(400)
                page.evaluate("__say('show news')")
                expect(page.locator("#tkA")).to_have_text("Showing the news and calendar.")
                expect(page.locator("[data-tab=news]")).to_have_attribute("aria-selected","true")
                page.wait_for_timeout(400)
                page.evaluate("__say('show technical bias')")
                expect(page.locator("[data-tab=analysis]")).to_have_attribute("aria-selected","true")
                page.wait_for_timeout(400)
                page.evaluate("__say('hang up')")
                expect(page.locator("#talk")).to_be_hidden()
                assert page.evaluate("__mic===null")
                page.locator("#hTalk").click()
                page.evaluate("__mic.onerror({error:'not-allowed'})")
                expect(page.locator("#talk")).to_be_visible()
                expect(page.locator("#tkDetails")).to_be_visible()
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
                expect(page.locator("#tkDetails")).to_be_hidden()
                page.locator("#tkToggle").click()
                page.evaluate("__say('have we made any trades?')")
                expect(page.locator("#tkA")).to_contain_text("2 published paper calls")
                # The actual screen must show ledger rows, not only answer with a count.
                import time
                now=int(time.time())
                page.route("**/api/scanner/history?source=paper",lambda r:r.fulfill(json={"trades":[[now-600,now-300,"XAUUSD",1,"Fixture A",3500,3507,0.7,"TARGET",1],[now-400,now-100,"XAUUSD",-1,"Fixture B",3509,3507,0.2,"TARGET",1],[now-120,None,"XAUUSD",1,"Fixture C",3504,None,0,"OPEN",1],[now-500,now-200,"EURUSD",1,"Non-Gold fixture",1.1,1.11,0.1,"TARGET",1]],"unit":"R","currency":"GBP"}))
                page.wait_for_timeout(400)
                page.evaluate("__say('can you show me the trades we have made')")
                expect(page.locator("#jarvisTradeEvidence")).to_be_visible()
                expect(page.locator("#jarvisTradeEvidence .dayT tbody tr")).to_have_count(4)
                expect(page.locator("#jarvisTradeEvidence")).to_contain_text("Fixture A")
                expect(page.locator("#jarvisTradeEvidence")).to_contain_text("Fixture C")
                expect(page.locator("#tkA")).to_contain_text("3 closed and 1 open")
                page.wait_for_timeout(400)
                page.evaluate("""__say("show me today's Gold trades")""")
                expect(page.locator("#jarvisTradeEvidence .dayT tbody tr")).to_have_count(3)
                expect(page.locator("#jarvisTradeEvidence")).not_to_contain_text("Non-Gold fixture")
                expect(page.locator("#tkA")).to_contain_text("2 closed and 1 open")
                page.wait_for_timeout(400)
                page.evaluate("__say('show me closed paper trades')")
                expect(page.locator("#jarvisTradeEvidence .dayT tbody tr")).to_have_count(3)
                expect(page.locator("#jarvisTradeEvidence")).not_to_contain_text("Fixture C")
                expect(page.locator("#tkA")).to_contain_text("3 closed and 0 open")
                assert page.locator("header #hKill").count()==0
                assert page.locator("#deskStrip #hKill[data-kill]").count()==1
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
