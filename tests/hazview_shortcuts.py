"""Single-key chart shortcuts: C clears the chart, Shift+C only drawings, typing in a box is left alone."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load

def run(browser):
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    errors = load(page, lambda pg: None)
    sym = page.evaluate("cell().sym")
    page.evaluate("""(sym)=>{const ch=cell().chart,t=ch.d.t,p=ch.d.c[ch.d.c.length-1];
      Draw.add(sym,'hline',[{t:t[t.length-10],p}]);Draw.add(sym,'hline',[{t:t[t.length-20],p:p+3}])}""", sym)
    assert page.evaluate("Draw.count(cell().sym)") == 2
    # typing a c in a text box must not clear anything
    page.evaluate("document.body.insertAdjacentHTML('beforeend','<input id=zz>')")
    page.locator("#zz").press("c")
    assert page.evaluate("Draw.count(cell().sym)") == 2
    page.evaluate("document.querySelector('#zz').remove();document.activeElement.blur()")
    page.keyboard.press("Shift+C")
    page.wait_for_function("Draw.count(cell().sym)===0")
    page.evaluate("cell().chart.pz=2;cell().chart.po=5;Draw.add(cell().sym,'hline',[{t:cell().chart.d.t[5],p:2700}])")
    page.keyboard.press("c")
    page.wait_for_function("Draw.count(cell().sym)===0 && cell().chart.pz===1")
    page.evaluate("cell().chart.off=40")
    page.keyboard.press("r")
    page.wait_for_function("cell().chart.off<=6")
    # the market-search key handler must not also have opened a search for c or r
    assert page.evaluate("!document.querySelector('#dlg').open")
    assert not [e for e in errors if "Error" in str(e)], errors
    # Ctrl+Z brings back what Clear chart or a Jarvis command just did; Ctrl+Shift+Z does it again
    page.evaluate("cell().chart.pz=1;Draw.add(cell().sym,'hline',[{t:cell().chart.d.t[8],p:2700}]);document.activeElement.blur()")
    page.keyboard.press("c")
    page.wait_for_function("Draw.count(cell().sym)===0")
    page.keyboard.press("Control+z")
    page.wait_for_function("Draw.count(cell().sym)===1")
    page.keyboard.press("Control+Shift+z")
    page.wait_for_function("Draw.count(cell().sym)===0")
    page.keyboard.press("Control+z")
    page.wait_for_function("Draw.count(cell().sym)===1")
    colours_before = page.evaluate("JSON.stringify(TV.ui.P.colors||{})")
    page.evaluate("TVCmd('make the bullish candles orange')")
    page.wait_for_function("(TV.ui.P.colors||{}).up==='#ff9800'")
    page.keyboard.press("Control+z")
    page.wait_for_function("(TV.ui.P.colors||{}).up!=='#ff9800'")
    assert page.evaluate("JSON.stringify(TV.ui.P.colors||{})") == colours_before
    # drawing something new afterwards is undone first, by the drawing tools
    page.evaluate("TVCmd('make the bullish candles orange')")
    page.wait_for_function("(TV.ui.P.colors||{}).up==='#ff9800'")
    page.evaluate("Draw.add(cell().sym,'hline',[{t:cell().chart.d.t[12],p:2705}])")
    page.keyboard.press("Control+z")
    page.wait_for_function("Draw.count(cell().sym)===1 && (TV.ui.P.colors||{}).up==='#ff9800'")
    page.keyboard.press("Control+z")
    page.wait_for_function("(TV.ui.P.colors||{}).up!=='#ff9800'")
    # tapping the name and the timeframe in the chart legend opens the pickers
    page.locator("#cells .leg .px b").first.click()
    page.wait_for_function("document.querySelector('#dlg').open")
    page.keyboard.press("Escape")
    page.locator("#cells .leg .px .hvInterval").first.click()
    page.wait_for_function("document.querySelector('#dlg').open && /minute|hour|day/i.test(document.querySelector('#dlg').innerText)")
    page.close()

with sync_playwright() as p:
    import os
    b = p.chromium.launch(executable_path=os.environ.get("HAZVIEW_CHROMIUM") or None)
    run(b); b.close()
print("PASS C, Shift+C and R shortcuts")
