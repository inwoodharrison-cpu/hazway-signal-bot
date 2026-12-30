"""Actual Command module/WebGL smoke, using only local synthetic API fixtures.

Optional targeted regression, no external service calls during test.
Obtain the free pinned upstream package with npm pack three@0.160.0 and unpack
it; supply HAZWAY_THREE_DIR=/path/to/package. Use a locally installed Playwright
Chromium, or HAZVIEW_CHROMIUM=/path/to/chromium. This does not verify public
CDN reachability, physical device performance, or actual GLTF/model assets.
"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
CDN="https://cdn.jsdelivr.net/npm/three@0.160.0/"
ORIGIN="http://hazway-command.invalid"
THREE=Path(os.environ["HAZWAY_THREE_DIR"]).resolve()
assert (THREE/"build/three.module.js").is_file(),"Extract exact free Three.js 0.160.0 package first"
SYNTHETIC={"agents":{"listener":{"name":"Synthetic listener","status":"ok","last":"2026-12-30T01:00:00Z","note":"Test fixture only"}},
           "market":{"open":True},"signals":[],"events":[],"chat":[],"record":{"closed":0},"paper":{"balance":10000},"councils":[]}

def check(browser,width,height):
    phase={"online":False};hits=[];errors=[]
    page=browser.new_page(viewport={"width":width,"height":height})
    page.on("pageerror",lambda e:errors.append(str(e)))
    def route(r):
        u=r.request.url
        if u.startswith(CDN):
            file=(THREE/u[len(CDN):]).resolve()
            if THREE not in file.parents or not file.is_file():return r.fulfill(status=404,body="")
            return r.fulfill(path=str(file),content_type="application/javascript")
        if not u.startswith(ORIGIN):return r.abort()
        path=u[len(ORIGIN):].split("?",1)[0]
        if path=="/command":return r.fulfill(body=(ROOT/"command.html").read_text(),content_type="text/html")
        if path=="/api/state":
            hits.append(phase["online"])
            return r.fulfill(status=200,json=SYNTHETIC) if phase["online"] else r.fulfill(status=503,json={"error":"offline fixture"})
        if path.startswith("/api/"):return r.fulfill(status=503,json={"error":"unavailable fixture"})
        return r.fulfill(status=404,body="")
    page.route("**/*",route)
    page.goto(ORIGIN+"/command",wait_until="domcontentloaded",timeout=45000)
    page.wait_for_function("window.__ready===true",timeout=45000)
    page.wait_for_function("document.querySelector('#chips').textContent.includes('Offline')",timeout=15000)
    offline=page.locator("#chips").text_content()
    assert "Preview" not in offline and "Live" not in offline,offline
    phase["online"]=True
    page.wait_for_function("document.querySelector('#chips').textContent.includes('Market open')&&document.querySelector('#chips').textContent.includes('Live')",timeout=35000)
    phase["online"]=False
    page.wait_for_function("document.querySelector('#chips').textContent.includes('Stale')",timeout=35000)
    assert not errors,errors
    assert len(hits)>=3,hits
    print(f"PASS Command {width}x{height}: actual module/WebGL, offline -> live -> stale, no synthetic fallback")
    page.close()

if __name__=="__main__":
    with sync_playwright() as p:
        args=["--no-sandbox","--disable-dev-shm-usage","--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader","--disable-gpu-sandbox"]
        opt={"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}
        b=p.chromium.launch(args=args,**opt)
        for size in ((390,844),(1024,720)):check(b,*size)
        b.close()
