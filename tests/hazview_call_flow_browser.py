"""Actual HazView mobile UI using synthetic device audio and mocked transcriber."""
import os
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load

# Every test importing INIT injects PCM through ScriptProcessor, not through
# SpeechRecognition. Choose that path deterministically even when Chromium
# exposes a native speech API. The real-audio test has its own fixture.
INIT = """
try{localStorage.hqEars='clips'}catch(e){}
window.__micStarts=0;window.__micStops=0;window.__spoken=[];
const track={readyState:'live',enabled:true,stop(){this.readyState='ended';window.__micStops++},addEventListener(){}};
Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>{window.__micStarts++;return {getTracks:()=>[track],getAudioTracks:()=>[track]}}},configurable:true});
class AC{
 constructor(){this.sampleRate=48000;this.state='running';this.destination={}}
 resume(){this.state='running';return Promise.resolve()}
 createMediaStreamSource(){return {connect(){},disconnect(){}}}
 createScriptProcessor(){return window.__proc={connect(){},disconnect(){}}}
 createGain(){return {gain:{value:1},connect(){},disconnect(){}}}
 close(){this.state='closed';return Promise.resolve()}
}
Object.defineProperty(window,'AudioContext',{value:AC,configurable:true});
Object.defineProperty(window,'speechSynthesis',{value:{getVoices:()=>[],addEventListener(){},speak(u){window.__spoken.push(u.text);setTimeout(()=>u.onend?.(),35)},cancel(){}},configurable:true});
window.__phrase=()=>{for(let i=0;i<15;i++)window.__proc.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(2048).fill(.07)}});for(let i=0;i<25;i++)window.__proc.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(2048)}})};
"""
def run(b):
    page=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script("try{localStorage.hqEars='clips'}catch(e){}");page.add_init_script(INIT)
    sent=[]
    def configure(pg):
        def hear(r):
            count=len(sent)
            sent.append(r.request.headers.get("content-type"))
            phrase=["draw me a fibonacci retracement","take me to gold on the five-minute chart","sketch a horizontal line at 2700","how do I draw a line at 2705?"][min(count,3)]
            r.fulfill(json={"ok":True,"text":phrase})
        pg.route("**/api/scanner/ask/voice",hear)
    errors=load(page,configure)
    # The chat-side mic, not only the More menu, opens the persistent call.
    page.locator("#dotBtn").click()
    page.locator("#pop").get_by_role("button",name="Text chat",exact=True).click()
    page.locator("#mic").click()
    expect(page.locator("#call")).to_be_visible()
    expect(page.locator("#cstate")).to_have_text("Listening")
    assert page.evaluate("window.__micStarts")==1
    page.evaluate("window.__phrase()")
    page.wait_for_function("Draw.list('XAUUSD').some(s=>s.kind==='fib')")
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert len(sent)==1 and page.evaluate("window.__micStarts")==1
    page.evaluate("window.__phrase()")
    page.wait_for_function("cell().tf===5",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert len(sent)==2 and page.evaluate("window.__micStarts")==1
    assert len(page.evaluate("window.__spoken"))==0
    page.evaluate("window.__phrase()")
    page.wait_for_function("Draw.list('XAUUSD').some(s=>s.kind==='hline'&&s.pts[0].p===2700)",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert len(sent)==3 and page.evaluate("window.__micStarts")==1
    page.evaluate("window.__phrase()")
    page.wait_for_function("window.__spoken.length>=1",timeout=15000)
    expect(page.locator("#cstate")).to_have_text("Listening",timeout=15000)
    assert not page.evaluate("Draw.list('XAUUSD').some(s=>s.pts?.[0]?.p===2705)")
    assert len(sent)==4 and page.evaluate("window.__micStarts")==1
    page.locator("#cend").click()
    expect(page.locator("#call")).to_be_hidden()
    assert page.evaluate("window.__micStops")==1
    assert not errors,errors
    page.close()
    print("PASS mobile chat mic starts one call, three differently phrased chart actions and a non-mutating question, instant chart actions and spoken Q&A/resume, single mic permission, End releases track")

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(b);b.close()
