"""Simple view is on by default for a fresh browser, hides clutter, and a tap on Full view puts everything back."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":1366,"height":900})
    errs=[]; page.on("pageerror",lambda e:errs.append(str(e)))
    load(page, lambda pg: None)
    st=lambda: page.evaluate("""(()=>{const s=S.scripts.find(s=>/SDP Plus/.test(s.name));return {h:HzSimple.state(),params:s?JSON.stringify(s.params||null):'noscript',has:!!s,err:s&&s.err||null}})()""")
    page.wait_for_timeout(1500)
    d=st(); print("default:", d)
    assert d["h"]["simple"] is True and d["h"]["volume"] is False, d
    if d["has"]: assert '"Fib from the last range":false' in d["params"] and "POC" not in d["params"] and not d["err"], d
    # menu shows the way back, and it restores
    page.click("button[aria-label='More']"); page.click("#pop button:has-text('Full view')")
    page.wait_for_function("!HzSimple.on()", timeout=30000); page.wait_for_timeout(1500)
    off=st(); print("full:", off)
    assert off["h"]["simple"] is False and off["h"]["volume"] is True, off
    if off["has"]: assert "Fib from the last range" not in off["params"], off
    # and back to simple again
    page.click("button[aria-label='More']"); page.click("#pop button:has-text('Simple view')")
    page.wait_for_function("HzSimple.on()", timeout=30000); page.wait_for_timeout(1000)
    assert st()["h"]["volume"] is False
    assert not errs, errs
    print("PASS Simple view is the default, and Full view restores everything")
    b.close()
