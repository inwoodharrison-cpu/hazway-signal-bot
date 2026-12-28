"""Actual mobile chart with simulated microphone and transcription responses.
No actual speech provider/account or physical handset is required."""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load
from hazview_call_flow_browser import INIT


def run(b):
    page=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script("try{localStorage.hqEars='clips'}catch(e){}");page.add_init_script(INIT)
    heard=[
        {"ok":True,"text":"clear the chart","agreement":"context_recovered","recogniser":"whisper-large-v3-turbo"},
        {"ok":True,"text":"put the R S eye on"},
        {"ok":True,"text":"","discarded":"unclear","heard":"clear chart"},
        {"ok":True,"text":"","discarded":"silence"},
        {"ok":True,"text":"take that oscillator off"},
        {"ok":True,"text":"show buy side liquidity"},
        {"ok":True,"text":"don't clear the chart"},
        {"ok":True,"text":"what is the last displayed candle close?"},
        {"ok":True,"text":"why is that relevant?"},
        {"ok":True,"text":"we looking bullish or bearish"},
        {"ok":True,"text":"switch to line chart"},
        {"ok":True,"text":"zoom in"},
        {"ok":True,"text":"hide watchlist"},
        {"ok":True,"text":"hide watchlist"},
    ]
    uploads=[]; requests=[]; conversation=[]
    def configure(pg):
        def transcribe(r):
            i=len(uploads);uploads.append(i);r.fulfill(json=heard[i])
        def interpret(r):
            q=r.request.post_data_json;requests.append(q)
            commands={"put the RSI on":["add rsi"],"take that oscillator off":["remove RSI"]}.get(q["q"],[])
            r.fulfill(json={"ok":True,"commands":commands})
        def chat(r):
            q=r.request.post_data_json;conversation.append(q)
            answer=("No chart changes made." if "don't clear" in q["q"] else
                    "The last displayed close is "+str(q["chart"]["bars"][-1][4])+"." if "last displayed" in q["q"] else
                    "It refers to the preceding candle close, not a forecast.")
            r.fulfill(json={"ok":True,"text":answer,"check":[]})
        pg.route("**/api/scanner/ask",chat)
        pg.route("**/api/scanner/ask/voice",transcribe)
        pg.route("**/api/scanner/ask/chart",interpret)
    errors=load(page,configure)
    original=page.evaluate("cell().scripts.slice()")
    assert original
    page.evaluate("Draw.add('XAUUSD','hline',[{t:cell().chart.d.t.at(-1),p:2700}],{text:'old drawing'})")
    page.locator("#mob [data-v=chat]").click()
    expect(page.locator("#cstate")).to_have_text("Listening")
    def say():
        page.evaluate("window.__phrase()")
    say()
    page.wait_for_function("cell().scripts.length===0 && Draw.list('XAUUSD').length===0")
    assert "clear the chart" in page.locator("#heard").inner_text()
    expect(page.locator("#cstate")).to_have_text("Listening")
    say()
    page.wait_for_function("cell().scripts.some(id=>S.scripts.some(s=>s.id===id&&/relative strength index/i.test(s.name)))")
    expect(page.locator("#cstate")).to_have_text("Listening")
    say()
    expect(page.locator("#did")).to_contain_text("could not hear that clearly enough")
    assert page.evaluate("cell().scripts.length===1")
    expect(page.locator("#cstate")).to_have_text("Listening")
    say()
    page.wait_for_timeout(300)
    assert page.evaluate("cell().scripts.length===1")
    expect(page.locator("#cstate")).to_have_text("Listening")
    say()
    page.wait_for_function("cell().scripts.length===0")
    expect(page.locator("#cstate")).to_have_text("Listening")
    assert requests[-1]["context"]["market"]=="XAUUSD"
    assert requests[-1]["context"]["previous"]=="add RSI"
    assert any("relative strength index" in x.lower() for x in requests[-1]["context"]["indicators"])
    say()
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    page.wait_for_function("!S.draws.some(x=>x.paperBox)")
    # Negated instruction must not trigger a clear.
    page.evaluate("Draw.add('XAUUSD','hline',[{t:cell().chart.d.t.at(-1),p:2701}],{text:'keep me'})")
    say()
    page.wait_for_function("window.__spoken.length>=1",timeout=15000)
    assert page.evaluate("Draw.list('XAUUSD').some(x=>x.text==='keep me')")
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    say()
    page.wait_for_function("window.__spoken.some(x=>x.includes('last displayed close'))",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    say()
    page.wait_for_function("window.__spoken.some(x=>x.includes('preceding candle close'))",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert conversation[-1]["voice"] is True
    assert conversation[-1]["chart"]["market"]=="XAUUSD"
    assert len(conversation[-1]["chart"]["bars"])==8
    assert any(m["role"]=="assistant" and "last displayed close" in m["text"] for m in conversation[-1]["past"])
    assert not any("You are HazView" in m["text"] for m in conversation[-1]["past"])
    assert page.evaluate("window.__micStarts===1")
    assert page.evaluate("""() => {
      const test=side=>{
        const c=Array.from({length:41},(_,i)=>i===40?10000:2700+i*side), d={t:c.map((_,i)=>i*60),h:c.map(p=>p+.5),l:c.map(p=>p-.5),c,complete:c.map((_,i)=>i<40)};
        return chartBias(d,41).direction
      };
      return test(1)==='bullish'&&test(-1)==='bearish'&&test(0)==='mixed';
    }""")
    say()
    page.wait_for_function("window.__spoken.some(x=>/looks (bullish|bearish|mixed) on confirmed candles/.test(x))",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert page.evaluate("!S.draws.some(x=>x.paperBox)")
    assert page.evaluate("window.__micStarts===1")
    say()
    page.wait_for_function("TV.P.types.main==='line'&&cell().chart.type==='line'")
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    width=page.evaluate("cell().chart.w")
    say()
    page.wait_for_function("(w)=>cell().chart.w>w",arg=width)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    say();say()
    page.wait_for_function("TV.P.watch===false")
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert page.evaluate("TV.P.watch===false")
    assert not errors,errors
    page.close()
    print("PASS reported mishearing, spelling repair, context-aware follow-up, uncertain speech/silence ignored, liquidity not position, negation preserved, actual answer field, contextual conversation, chart bias from confirmed candles")


if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(b);b.close()
