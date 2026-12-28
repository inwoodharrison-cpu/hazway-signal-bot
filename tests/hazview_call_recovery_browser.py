"""Mobile Jarvis: a follow-up spoken during a slow answer must not be cut off."""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load
from hazview_call_flow_browser import INIT

def run(browser):
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script("try{localStorage.hqEars='clips'}catch(e){}");page.add_init_script(INIT)
    phrases=["why is gold volatile today?","draw a horizontal line at 2703","hang up"]
    pending=[]; heard=[]
    def configure(pg):
        def transcribe(r):
            text=phrases[len(heard)];heard.append(text)
            r.fulfill(json={"ok":True,"text":text})
        pg.route("**/api/scanner/ask/voice",transcribe)
        pg.route("**/api/scanner/ask",lambda r:pending.append(r))
        pg.route("**/api/scanner/ask/chart",lambda r:r.fulfill(json={"ok":True,"commands":[]}))
    errors=load(page,configure)
    page.locator("#mob [data-v=chat]").click()
    expect(page.locator("#cstate")).to_have_text("Listening")
    page.evaluate("window.__phrase()")
    for _ in range(80):
        if pending:break
        page.wait_for_timeout(50)
    assert pending, "first question did not reach chat backend"
    # Start a separate spoken command, but don't end it until the preceding
    # question's response has returned. The old code muted the mic here.
    page.evaluate("""()=>{for(let i=0;i<15;i++)window.__proc.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(2048).fill(.07)}})}""")
    pending.pop().fulfill(json={"ok":True,"text":"Gold volatility depends on liquidity and news.","check":[]})
    page.wait_for_timeout(200)
    page.evaluate("""()=>{for(let i=0;i<25;i++)window.__proc.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(2048)}})}""")
    page.wait_for_function("Draw.list('XAUUSD').some(s=>s.kind==='hline'&&s.pts[0].p===2703)",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert len(heard)==2 and page.evaluate("window.__spoken.length")==0
    assert page.evaluate("window.__micStarts")==1
    page.evaluate("window.__phrase()")
    expect(page.locator("#call")).to_be_hidden(timeout=15000)
    assert len(heard)==3 and page.evaluate("window.__micStops")==1
    assert not errors,errors
    page.close()
    print("PASS: spoken follow-up during slow question survives answer arrival; action performed, no stale speech, spoken hang-up releases mic")

if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(browser);browser.close()
