"""Mobile call interruption and self-echo guard, with isolated speech I/O.
Physical handset speaker echo cancellation is not emulated by this test.
"""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load
from hazview_call_flow_browser import INIT

def run(browser):
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script(INIT.replace("setTimeout(()=>u.onend?.(),35)","window.__replyPlaying=true").replace("cancel(){}","cancel(){window.__replyPlaying=false}"))
    phrases=["why is gold volatile today?","draw a horizontal line at 2703","what does clearing a chart mean?","clear the chart","hang up"]
    heard=[]; asks=[]
    def configure(pg):
        def transcribe(r):
            text=phrases[len(heard)];heard.append(text);r.fulfill(json={"ok":True,"text":text})
        def chat(r):
            asks.append(r.request.post_data_json["q"])
            r.fulfill(json={"ok":True,"text":"Gold volatility depends on liquidity and news." if len(asks)==1 else "Clear the chart.","check":[]})
        pg.route("**/api/scanner/ask/voice",transcribe)
        pg.route("**/api/scanner/ask",chat)
        pg.route("**/api/scanner/ask/chart",lambda r:r.fulfill(json={"ok":True,"commands":[]}))
    errors=load(page,configure)
    page.locator("#mob [data-v=chat]").click();page.locator("#mic").click()
    expect(page.locator("#cstate")).to_have_text("Listening")
    page.evaluate("window.__phrase()")
    page.wait_for_function("window.__replyPlaying===true")
    expect(page.locator("#cstate")).to_have_text("Replying · listening")
    # The reply is deliberately never ended by the browser; speaking must
    # interrupt it immediately and deliver the next actual chart command.
    page.evaluate("window.__phrase()")
    page.wait_for_function("window.__replyPlaying===false && Draw.list('XAUUSD').some(x=>x.kind==='hline'&&x.pts[0].p===2703)",timeout=12000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=12000)
    page.evaluate("window.__phrase()")
    page.wait_for_function("window.__replyPlaying===true")
    # Simulate the microphone picking up the answer that Jarvis just spoke.
    page.evaluate("window.__phrase()")
    expect(page.locator("#did")).to_contain_text("Listening for your next instruction")
    assert page.evaluate("Draw.list('XAUUSD').some(x=>x.kind==='hline'&&x.pts[0].p===2703)"),"self echo erased drawing"
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=12000)
    page.evaluate("window.__phrase()")
    expect(page.locator("#call")).to_be_hidden(timeout=12000)
    assert len(heard)==5 and page.evaluate("window.__micStarts")==1 and not errors,errors
    page.close()
    print("PASS: during an unfinished reply, speech interrupts playback and chart action executes; echoed reply never executes; one persistent mic")
if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(browser);browser.close()
