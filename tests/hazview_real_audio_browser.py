"""Exercise actual Chromium getUserMedia + AudioWorklet with a spoken WAV
fake microphone, including a busy chart/UI thread. No provider mocks affect
the audio capture; the network transcription response is isolated."""
import gzip
import io
import os
from pathlib import Path
import tempfile
import wave
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
ORIGIN="https://hazway-audio.test"

def fixture(output):
    with gzip.open(ROOT/"tests/fixtures/voice/clear.wav.gz","rb") as z:
        with wave.open(io.BytesIO(z.read()),"rb") as w:
            rate=w.getframerate();data=w.readframes(w.getnframes())
    with wave.open(str(output),"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
        # Lead with room tone and enough time for Safari-like startup; trailing
        # silence keeps the assertion from depending on browser's file looping.
        w.writeframes(b"\0"*(rate*2*2)+data+b"\0"*(rate*2*2))

def run(browser):
    import http.server,threading,json
    captures=[];errors=[]
    html="""<!doctype html><meta charset=utf-8>
    <button id=start>Start</button><button id=end>End</button>
    <script src="/quant/voice-dsp.js"></script><script src="/quant/callmic.js"></script>
    <script>
    const mic=HazCallMic.create();window.mic=mic;window.heard=[];window.states=[];
    mic.onFinal(x=>heard.push(x));mic.onState(x=>states.push(x));
    document.querySelector('#start').onclick=async()=>{window.started=await mic.startCall()};
    document.querySelector('#end').onclick=()=>mic.stop();
    </script>"""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path=="/":body=html.encode();mime="text/html"
            elif self.path.startswith("/quant/"):
                file=ROOT/"quant"/self.path.split("/")[-1]
                if not file.is_file():self.send_error(404);return
                body=file.read_bytes();mime="application/javascript"
            else:self.send_error(404);return
            self.send_response(200);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_POST(self):
            if self.path!="/api/scanner/ask/voice":self.send_error(404);return
            captures.append(self.rfile.read(int(self.headers["Content-Length"])))
            if self.headers["X-Hazway-Voice-Quality"]!="2":self.send_error(400);return
            body=json.dumps({"ok":True,"text":"Clear the chart and remove my indicator","recogniser":"test-stub"}).encode()
            self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def log_message(self,*args):pass
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin="http://127.0.0.1:"+str(server.server_port)
    ctx=browser.new_context();ctx.grant_permissions(["microphone"],origin=origin)
    page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(origin+"/");page.locator("#start").click()
    page.wait_for_function("window.started===true",timeout=10000)
    assert page.evaluate("window.mic.quality().path")=="audio-worklet",page.evaluate("window.mic.quality()")
    # While the microphone is actively recording, emulate a stalled UI thread.
    page.wait_for_timeout(1900)
    page.evaluate("""()=>{const end=performance.now()+1800;while(performance.now()<end){};}""")
    page.wait_for_function("window.heard.length>=1",timeout=13000)
    assert captures
    if os.getenv("HAZVIEW_CAPTURE_OUTPUT"):Path(os.environ["HAZVIEW_CAPTURE_OUTPUT"]).write_bytes(captures[0])
    with wave.open(io.BytesIO(captures[0]),"rb") as w:
        assert (w.getframerate(),w.getnchannels(),w.getsampwidth())==(16000,1,2)
        data=w.readframes(w.getnframes()); seconds=w.getnframes()/w.getframerate()
        assert 2.5<seconds<5.5,seconds
    import array,math
    x=array.array("h",data);rms=math.sqrt(sum(a*a for a in x)/len(x))/32768
    assert .008<rms<.6,rms
    q=page.evaluate("window.heard[0].quality")
    assert q["path"]=="audio-worklet" and q["seconds"]>=2.5 and q["clipped_pct"]<3,q
    page.locator("#end").click();page.wait_for_function("!window.mic.active()")
    assert not errors,errors
    print("PASS actual synthetic spoken audio through Chromium getUserMedia/AudioWorklet during 1.8s UI stall, PCM duration",seconds,"RMS",round(rms,3))
    ctx.close();server.shutdown();server.server_close()

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/"capture.wav";fixture(f)
        with sync_playwright() as p:
            opts={"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}
            browser=p.chromium.launch(**opts,args=["--no-sandbox","--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream","--use-file-for-fake-audio-capture="+str(f)])
            run(browser);browser.close()
