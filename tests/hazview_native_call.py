"""Phone-size call: the mic starts the browser's own listening (no recorded clips, no rate limit) and a spoken request changes the chart."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
INIT = """
window.__clips=0;
Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>{window.__clips++;throw new Error('clip mic must not be used')}},configurable:true});
Object.defineProperty(window,'speechSynthesis',{value:{getVoices:()=>[],addEventListener(){},speak(u){setTimeout(()=>u.onend&&u.onend(),30)},cancel(){}},configurable:true});
window.__recs=[];
class SR{constructor(){window.__recs.push(this)}start(){setTimeout(()=>this.onstart&&this.onstart(),5)}stop(){setTimeout(()=>this.onend&&this.onend(),5)}abort(){this.stop()}}
window.SpeechRecognition=window.webkitSpeechRecognition=SR;
window.__say=txt=>{const r=window.__recs.at(-1);r.onresult({resultIndex:0,results:[Object.assign([{transcript:txt}],{isFinal:true})]})};
"""
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.add_init_script(INIT); load(page)
    page.locator("#dotBtn").click(); page.locator("#pop").get_by_role("button",name="Text chat",exact=True).click()
    page.locator("#mic").click()
    page.wait_for_function("window.__recs.length>0",timeout=15000)
    page.evaluate("window.__say('take me to the five minute chart')")
    page.wait_for_function("cell().tf===5",timeout=15000)
    assert page.evaluate("window.__clips")==0
    print("PASS phone call uses the browser's own listening and a spoken request works")
    b.close()
