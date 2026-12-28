"""Check the actual call UI in small phone widths and landscape.
The control strip never overlaps the chart or bottom navigation, can expand,
and keeps the same real call lifecycle and microphone permission.
"""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load
from hazview_call_flow_browser import INIT

def run(browser,width,height):
    page=browser.new_page(viewport={"width":width,"height":height},is_mobile=True,has_touch=True)
    page.add_init_script("try{localStorage.hqEars='clips'}catch(e){}");page.add_init_script(INIT)
    heard=[]
    def configure(pg):
        def transcribe(r):
            heard.append(1);r.fulfill(json={"ok":True,"text":"draw a horizontal line at 2703"})
        pg.route("**/api/scanner/ask/voice",transcribe)
    errors=load(page,configure)
    before=page.locator("#cells").bounding_box()["height"]
    page.locator("#mob [data-v=chat]").click()
    expect(page.locator("#cstate")).to_have_text("Listening")
    expect(page.locator("#chat")).to_be_hidden()
    page.locator("#mob [data-v=chat]").click()
    assert page.evaluate("window.__micStarts")==1
    call=page.locator("#call");details=page.locator("#callDetails")
    expect(call).to_be_visible();expect(details).to_be_hidden()
    expect(page.locator("#callExpand")).to_be_hidden()
    expect(page.locator("#cstate")).to_have_attribute("aria-expanded","false")
    expect(page.locator("#foot")).to_be_hidden()
    assert abs(before-page.locator("#cells").bounding_box()["height"])<=5,(before,page.locator("#cells").bounding_box())
    bounds=call.bounding_box();nav=page.locator("#mob").bounding_box();chart=page.locator("#desk").bounding_box()
    assert bounds["height"]<=44.5,(width,bounds)
    assert chart["y"]+chart["height"]<=bounds["y"]+.5,(chart,bounds)
    assert bounds["y"]+bounds["height"]<=nav["y"]+.5,(bounds,nav)
    for sel in ("#cstate","#vstop","#cend"):
        b=page.locator(sel).bounding_box()
        assert min(b["width"],b["height"])>=44 and b["x"]>=0 and b["x"]+b["width"]<=width+.5,(sel,b,width)
    page.evaluate("window.__phrase()")
    page.wait_for_function("Draw.list('XAUUSD').some(s=>s.kind==='hline'&&s.pts[0].p===2703)")
    expect(page.locator("#cstate")).to_have_text("Listening")
    expect(details).to_be_hidden()
    page.locator("#cstate").click()
    expect(details).to_be_visible();expect(page.locator("#heard")).to_contain_text("draw a horizontal line")
    expect(page.locator("#vchoice")).to_be_visible()
    box=details.bounding_box();assert box["height"]<=min(.45*height,330)+.5 and box["y"]>=0,(width,height,box)
    assert call.bounding_box()["height"]<=44.5
    # The pre-call chart footer controls remain accessible from the detail panel.
    expect(page.locator("#callRange")).to_be_visible()
    expect(page.locator("#callDate")).to_be_visible()
    page.locator("#callRange").click();expect(page.locator("#pop")).to_be_visible()
    page.evaluate("document.querySelector('#pop').hidden=true")
    page.locator("#callDate").click();expect(page.locator("#dlg")).to_be_visible()
    page.evaluate("document.querySelector('#dlg').close()")
    page.locator("#cstate").click();expect(details).to_be_hidden()
    assert page.evaluate("window.__micStarts")==1
    page.locator("#cend").click();expect(call).to_be_hidden()
    expect(page.locator("#foot")).to_be_visible()
    assert page.evaluate("window.__micStops")==1 and not errors,errors
    page.close()
    print(f"PASS compact Jarvis call on {width}×{height}; 44px footer replacement, chart height preserved, controls, expand/collapse, speech and end call")

def desktop_and_permission(browser):
    for denied in [False,True]:
        page=browser.new_page(viewport={"width":1366,"height":768})
        page.add_init_script("try{localStorage.hqEars='clips'}catch(e){}");page.add_init_script(INIT)
        errors=load(page)
        if denied:
            page.evaluate("""() => {navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException('Denied','NotAllowedError')}}""")
        page.locator("#quantBtn").click()
        expect(page.locator("#call")).to_be_visible()
        if denied:
            expect(page.locator("#ctext")).to_be_visible()
        else:
            expect(page.locator("#cstate")).to_have_text("Listening")
            expect(page.locator("#callDetails")).to_be_hidden()
            assert page.evaluate("window.__micStarts")==1
        page.locator("#cend").click()
        expect(page.locator("#call")).to_be_hidden()
        assert not errors,errors
        page.close()

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        for width,height in [(320,640),(390,844),(844,390)]:
            run(b,width,height)
        desktop_and_permission(b)
        b.close()
