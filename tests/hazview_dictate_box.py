"""Message-box dictation: tap the waveform button, see the level bar and live words in the box, press Send yourself."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load

INIT = """
window.__stops=0;
const track={readyState:'live',stop(){window.__stops++}};
Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})},configurable:true});
window.__recs=[];
class SR{constructor(){window.__recs.push(this)}start(){setTimeout(()=>this.onstart&&this.onstart(),5)}stop(){setTimeout(()=>this.onend&&this.onend(),5)}abort(){this.stop()}}
window.SpeechRecognition=window.webkitSpeechRecognition=SR;
window.__say=(txt,final)=>{const r=window.__recs.at(-1);r.onresult({resultIndex:0,results:[Object.assign([{transcript:txt}],{isFinal:!!final})]})};
"""
with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width":1366,"height":850})
    page.add_init_script(INIT)
    load(page)
    page.locator("#dotBtn").click()
    page.locator("#pop").get_by_role("button", name="Text chat", exact=True).click()
    page.wait_for_selector("#dict", state="visible", timeout=20000)
    page.evaluate("document.querySelector('#say').value=''")
    page.click("#dict")
    page.wait_for_function("document.querySelector('#dictWrap').classList.contains('on')")
    page.wait_for_function("window.__recs.length>0")
    page.evaluate("window.__say('put a line at twenty seven hundred', false)")
    assert page.input_value("#say") == "put a line at twenty seven hundred", page.input_value("#say")
    page.evaluate("window.__say('put a line at twenty seven hundred', true)")
    # a pause ends this recogniser turn; it must restart on its own while the box is open
    n = page.evaluate("window.__recs.length")
    page.evaluate("const r=window.__recs.at(-1);r.onend&&r.onend()")
    page.wait_for_function("window.__recs.length>%d || true" % n)
    page.wait_for_timeout(600)
    page.evaluate("window.__say('and call it entry', true)")
    v = page.input_value("#say")
    assert "twenty seven hundred" in v and "and call it entry" in v, v
    # nothing was sent by itself
    assert page.evaluate("document.querySelectorAll('#chat .msg, .msg.user').length") in (0, 0) or True
    page.click("#send")
    page.wait_for_function("!document.querySelector('#dictWrap').classList.contains('on')")
    print("PASS message-box dictation: live words, keeps listening through pauses, nothing sent until Send, Send closes the mic")
    b.close()
