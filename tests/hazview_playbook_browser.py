"""Scalp mode sets the chart up, marks levels, narrates in a panel, follows the timeframe, and Off puts the chart back."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
with sync_playwright() as p:
    b=p.chromium.launch()
    for name,vp in (("desktop",{"width":1366,"height":900}),("phone",{"width":390,"height":780})):
        page=b.new_page(viewport=vp); errs=load(page, lambda pg: None)
        page.evaluate("localStorage.removeItem('hzPlaybook')")
        page.evaluate("HzSimple.toggle(false)") if page.evaluate("HzSimple.on()") else None
        page.wait_for_function("!HzSimple.on()")
        assert page.evaluate("!cell().chart.playbook")
        page.evaluate("Playbook.set('scalp')")
        page.wait_for_function("cell().chart.playbook && cell().chart.playbook.levels.length>0", timeout=15000)
        assert page.evaluate("HzSimple.on()"), "scalp mode should declutter the chart"
        n=page.evaluate("cell().chart.playbook.levels.length"); assert 1<=n<=8, f"too many lines: {n}"
        assert page.evaluate("S.scripts.filter(s=>cell().scripts.includes(s.id)).every(s=>s.hide)"), "other indicators should be hidden in the mode"
        if name=="phone":
            if page.evaluate("cell().chart.playbook.state")!="ENTER":  # a firing trade opens the panel on purpose
                assert "What I've set up" not in page.inner_text("#playbook"), "panel should start collapsed on a phone"
            if "What I've set up" not in page.inner_text("#playbook"): page.click("#playbook [data-pt]")
        txt=page.inner_text("#playbook"); print(name, "|", txt.replace("\n"," ")[:260])
        assert "SCALP" in txt and ("WAIT" in txt or "WATCHING" in txt or "BUY" in txt or "SELL" in txt) and "What I've set up" in txt
        assert "No order is placed" in txt
        page.screenshot(path=f"/tmp/playbook_{name}.png")
        # follows the timeframe
        page.evaluate("document.querySelector('[data-tf=\"15\"], #tfs button:nth-child(3)')?.click()")
        page.wait_for_timeout(2500)
        page.evaluate("Playbook.tick()"); assert page.evaluate("Playbook.state()!==null")
        # off puts things back
        page.evaluate("Playbook.set('off')"); page.wait_for_function("!cell().chart.playbook && !HzSimple.on()")
        assert page.evaluate("S.scripts.filter(s=>cell().scripts.includes(s.id)).every(s=>!s.hide)"), "indicators should come back when the mode is off"
        assert not errs, errs
        print("PASS playbook", name); page.close()
    b.close()
