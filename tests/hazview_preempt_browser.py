"""Explicit interruption cancels unfinished interpretation and slow chat.
The replacement local action runs without waiting for either held response.
"""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load
from hazview_call_flow_browser import INIT

def run(browser):
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script(INIT)
    phrases=["put the thingy back as it was", "stop, draw a horizontal line at 2704",
             "why does gold move at London open?", "draw a horizontal line at 2705"]
    heard=[];held=[];slow_chat=[]
    def configure(pg):
        def transcribe(r):
            t=phrases[len(heard)];heard.append(t);r.fulfill(json={"ok":True,"text":t})
        pg.route("**/api/scanner/ask/voice",transcribe)
        pg.route("**/api/scanner/ask/chart",lambda r:held.append(r))
        pg.route("**/api/scanner/ask",lambda r:slow_chat.append(r))
    errors=load(page,configure)
    page.locator("#mob [data-v=chat]").click();page.locator("#mic").click()
    expect(page.locator("#cstate")).to_have_text("Listening")
    def say():page.evaluate("window.__phrase()")
    say()
    for _ in range(80):
        if held:break
        page.wait_for_timeout(50)
    assert held,"first translation did not start"
    say()
    page.wait_for_function("Draw.list('XAUUSD').some(d=>d.kind==='hline'&&d.pts[0].p===2704)",timeout=12000)
    try:held[0].fulfill(json={"ok":True,"commands":["clear chart"]})
    except Exception:pass # aborted browser fetch
    expect(page.locator("#cstate")).to_have_text("Listening")
    assert page.evaluate("Draw.list('XAUUSD').some(d=>d.pts[0].p===2704)")
    say()
    for _ in range(80):
        if slow_chat:break
        page.wait_for_timeout(50)
    assert slow_chat,"slow question did not reach model"
    say()
    page.wait_for_function("Draw.list('XAUUSD').some(d=>d.pts[0].p===2705)",timeout=12000)
    try:slow_chat[0].fulfill(json={"ok":True,"text":"Stale answer","check":[]})
    except Exception:pass
    expect(page.locator("#cstate")).to_have_text("Listening")
    assert page.evaluate("Draw.list('XAUUSD').filter(d=>[2704,2705].includes(d.pts[0].p)).length===2")
    assert page.evaluate("window.__spoken.length===0 && window.__micStarts===1")
    assert not errors,errors
    page.locator("#cend").click();page.close()
    print("PASS explicitly cancelled slow chart translation and interrupted slow AI answer with immediate local chart actions; stale response cannot execute")
if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(b);b.close()
