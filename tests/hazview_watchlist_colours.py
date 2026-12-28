"""Jarvis can change candles by how they look ('the white candles'), and the watchlist shows logos."""
import os
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load

def run(b):
    page = b.new_page(viewport={"width": 1280, "height": 800})
    errors = load(page, lambda pg: None)
    for text, side, col in [("change the white candles to black", "up", "#000000"),
                            ("make the red candles blue", "dn", "#2962ff"),
                            ("make the bullish candles orange", "up", "#ff9800")]:
        page.evaluate("t=>TVCmd(t)", text)
        page.wait_for_function("([s,c])=>(TV.ui.P.colors||{})[s]===c", arg=[side, col])
    page.evaluate("TV.ui.P.colors={};TV.ui.apply()")
    msg = page.evaluate("async t=>{const r=await TVCmd(t);return JSON.stringify(r)}", "make all candles purple")
    assert page.evaluate("TV.ui.P.colors.up")=="#ab47bc" and page.evaluate("TV.ui.P.colors.dn")=="#ab47bc", msg
    # watchlist
    page.evaluate("TV.ui.P.watch=true;document.querySelector('#wl').hidden=false")
    page.evaluate("document.querySelector('#watchBtn,#wlBtn')?.click()")
    page.wait_for_function("document.querySelectorAll('#wl .lg').length>=15")
    names = page.evaluate("[...document.querySelectorAll('#wl .wn b')].map(e=>e.textContent)")
    assert "XAUUSD" in names and page.evaluate("document.querySelectorAll('#wl tr[data-s]').length")>=15
    bg = page.evaluate("getComputedStyle(document.querySelector('#wl')).backgroundColor")
    assert bg != page.evaluate("getComputedStyle(document.querySelector('#cells')).backgroundColor"), bg
    assert not [e for e in errors if "Error" in str(e)], errors
    page.close()

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("HAZVIEW_CHROMIUM") or None)
    run(b); b.close()
print("PASS Jarvis candle colours and watchlist logos")
