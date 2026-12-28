"""Real mobile UI, synthetic microphone + transcriber, ordered commands."""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load
from hazview_call_flow_browser import INIT

def run(b):
    page=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script(INIT)
    sent=[]
    phrases=["remove my indicator and then clear the chart and then add RSI and then go to five minute chart and then draw a Fibonacci","remove RSI","clear the chart"]
    def configure(pg):
        def hear(r):
            i=len(sent);sent.append(i)
            r.fulfill(json={"ok":True,"text":phrases[min(i,len(phrases)-1)]})
        pg.route("**/api/scanner/ask/voice",hear)
    errors=load(page,configure)
    original=page.evaluate("cell().scripts.slice()")
    assert original
    page.evaluate("Draw.add('XAUUSD','hline',[{t:cell().chart.d.t.at(-1),p:2700}],{text:'old drawing'})")
    page.locator("#mob [data-v=chat]").click();page.locator("#mic").click()
    expect(page.locator("#cstate")).to_have_text("Listening")
    page.evaluate("window.__phrase()")
    page.wait_for_function("cell().tf===5 && cell().scripts.length===1 && S.scripts.some(s=>cell().scripts.includes(s.id)&&/relative strength index/i.test(s.name)) && Draw.list('XAUUSD').some(x=>x.kind==='fib')",timeout=20000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=10000)
    assert page.evaluate("(ids)=>ids.every(id=>!cell().scripts.includes(id)&&S.scripts.some(s=>s.id===id))",arg=original)
    assert page.evaluate("cell().chart.scannerZones.length===0 && cell().chart.callMarkers.length===0 && cell().chart.bot.length===0 && !TV.P.volume && !TV.P.vp")
    assert not page.evaluate("Draw.list('XAUUSD').some(s=>s.text==='old drawing')")
    # Two separate utterances with no extra tap and no artificial spoken wait.
    # Both are captured immediately, even if the first upload is still pending.
    page.evaluate("window.__phrase();window.__phrase()")
    page.wait_for_function("cell().scripts.length===0 && Draw.list('XAUUSD').length===0",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=10000)
    assert page.evaluate("cell().chart.type==='candles' && !cell().chart.scripts.length && !cell().chart.draws.length && !cell().chart.bot.length && !cell().chart.callMarkers.length && !cell().chart.scannerZones.length")
    assert len(sent)==3 and page.evaluate("window.__micStarts")==1
    assert page.evaluate("window.__spoken.length")==0
    page.locator("#cend").click()
    expect(page.locator("#call")).to_be_hidden()
    assert page.evaluate("window.__micStops")==1
    assert not errors,errors
    page.close()
    print("PASS one spoken chain (remove/clear/add/change timeframe/draw), two rapid separate turns, candles only, saved scripts retained, no spoken-action delay")

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(b);b.close()
