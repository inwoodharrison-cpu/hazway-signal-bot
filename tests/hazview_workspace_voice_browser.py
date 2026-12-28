"""Real mobile workspace controls via one persistent voice call.
Known transcript fixtures isolate chart interpretation from speech/provider I/O.
No broker operations are available.
"""
import math, os, re
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load, NOW
from hazview_call_flow_browser import INIT

def market_csv(res):
    last=(NOW//(res*60))*res*60
    rows=[];prev=2685.0
    for i in range(600):
        c=2685+i*.025+1.5*math.sin(i/5.0)
        # A confirmed last opposite candle, displacement beyond its prior ten
        # candles, and a new price floor after the move.
        if i==570:c=prev-.5
        elif i==571:c=prev+2.8
        elif i>=572:c=2703.5+(i-572)*.035+.25*math.sin(i/4)
        o=prev+.035*math.sin(i*.73)
        rows.append(f"{last-(599-i)*res*60},{o:.3f},{max(o,c)+.12+.012*math.sin(i*.31):.3f},{min(o,c)-.12-.012*math.cos(i*.31):.3f},{c:.3f},100")
        prev=c
    return "time,open,high,low,close,volume\n"+"\n".join(rows)

def run(browser):
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script("try{localStorage.hqEars='clips'}catch(e){}");page.add_init_script(INIT)
    phrases=[
        "draw the trend line","show me the bullish order blocks","open object tree","close dialog",
        "show the data window","hide the data window","go to tests","open paper account","go back to the chart",
        "show volume","hide volume","lock drawings","unlock drawings","hide drawings","show drawings",
        "open indicator templates","close dialog","open drawing tools","close dialog","show current positions","close dialog",
        "draw a line at the current price","clear drawings",
        "open chart settings and then go to canvas and then hide grid lines and then save settings",
        "open chart settings","go to scales and lines","enable log scale","save settings",
        "add commodity channel index","remove commodity channel index"
    ]
    heard=[]; model_calls=[]
    def configure(pg):
        def transcribe(r):
            text=phrases[len(heard)];heard.append(text);r.fulfill(json={"ok":True,"text":text})
        def data(r):
            res=int(re.search(r"(\d+)\.csv$",r.request.url)[1])
            r.fulfill(content_type="text/csv",body=market_csv(res),headers={"X-Completed-Through":str((NOW//(res*60)-1)*res*60)})
        def unexpected(r):
            model_calls.append(r.request.url);r.fulfill(json={"ok":True,"commands":[],"text":"Unexpected model call"})
        pg.route("**/quant/data/*.csv",data)
        pg.route("**/api/scanner/ask/voice",transcribe)
        pg.route("**/api/scanner/ask/chart",unexpected)
        pg.route("**/api/scanner/ask",unexpected)
    errors=load(page,configure)
    # Make sure real zone algorithms see known valid structure on fixture.
    assert page.evaluate("Marks.best(cell().chart.d,['ob'],3).some(z=>z.side===1)")
    assert page.evaluate("Marks.trendlines(cell().chart.d,cell().chart.d.t.length-2,Marks.atrSeries(cell().chart.d)).length>0")
    page.locator("#mob [data-v=chat]").click()
    expect(page.locator("#cstate")).to_have_text("Listening")
    def say(check):
        n=len(heard)+1
        page.evaluate("window.__phrase()")
        page.wait_for_function(check,timeout=12000)
        expect(page.locator("#cstate")).to_have_text("Listening",timeout=12000)
        assert len(heard)==n
    say("Draw.list('XAUUSD').some(s=>s.tag==='trend'&&s.kind==='trend')")
    say("Draw.list('XAUUSD').some(s=>s.tag==='ob'&&s.text.includes('Bullish'))&&Draw.list('XAUUSD').some(s=>s.tag==='trend')")
    say("document.querySelector('#dlg')?.open&&document.querySelector('#dlg').textContent.includes('Object tree')")
    # Dialog may cover the call card, but the same microphone stays active.
    say("!document.querySelector('#dlg').open")
    say("!!document.querySelector('#dwin')")
    say("!document.querySelector('#dwin')")
    say("document.body.dataset.v==='tray'&&S.tab==='results'")
    say("document.body.dataset.v==='tray'&&S.tab==='paper'")
    say("document.body.dataset.v==='chart'")
    say("TV.P.volume===true")
    say("TV.P.volume===false")
    say("Draw.st.lock===true")
    say("Draw.st.lock===false")
    say("Draw.st.hide===true")
    say("Draw.st.hide===false")
    say("document.querySelector('#dlg')?.open&&document.querySelector('#dlg').textContent.includes('Indicator templates')")
    say("!document.querySelector('#dlg').open")
    say("document.querySelector('#dlg')?.open&&document.body.classList.contains('drawing')")
    say("!document.querySelector('#dlg').open")
    say("document.querySelector('#dlg')?.open&&document.querySelector('#dlg').textContent.includes('Open positions')")
    say("!document.querySelector('#dlg').open")
    say("Draw.list('XAUUSD').some(s=>s.kind==='hline'&&s.text==='Displayed price')")
    say("Draw.list('XAUUSD').length===0")
    say("!document.querySelector('#dlg').open&&TV.P.opt?.gridV===false&&TV.P.opt?.gridH===false")
    say("document.querySelector('#dlg').open&&document.querySelector('#setSave')")
    say("document.querySelector('#dlg [data-tab=scales]')?.getAttribute('aria-selected')==='true'")
    say("cell().chart.log===true")
    say("!document.querySelector('#dlg').open&&cell().chart.log===true")
    say("cell().scripts.some(id=>S.scripts.some(s=>s.id===id&&s.lib==='b-cci'))")
    say("!cell().scripts.some(id=>S.scripts.some(s=>s.id===id&&s.lib==='b-cci'))")
    assert not model_calls, model_calls
    assert page.evaluate("window.__spoken.length===0 && window.__micStarts===1")
    assert not errors,errors
    page.locator("#cend").click();page.close()
    print(f"PASS {len(phrases)} local app actions including genuine order block & confirmed trend line, menus, panels, overlays, silent voice and no AI round trip")

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(b);b.close()
