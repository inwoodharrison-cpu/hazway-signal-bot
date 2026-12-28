"""Real browser layout regression with isolated synthetic candles.

Ensures all default timeframes remain visible (previously clipped on desktop
and 320px phones) and the chart keeps its space with mobile chrome. No network
prices, accounts or orders are used.
Run: HAZVIEW_CHROMIUM=/path/to/chromium python tests/hazview_visual_layout.py
"""
import os
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load, click_menu


def within(box, container):
    return box["x"] + .5 >= container["x"] and box["x"] + box["width"] <= container["x"] + container["width"] + .5


def check_layout(browser, width, height):
    mobile = width < 861
    page = browser.new_page(viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile)
    errors = load(page)
    top = page.locator("#top").bounding_box()
    tfs = page.locator("#tfs").bounding_box()
    chart = page.locator("#cells").bounding_box()
    assert top and tfs and chart
    for button in page.locator("#tfs button").all():
        box = button.bounding_box()
        assert box and within(box, tfs) and within(box, top), (width, button.inner_text(), box, tfs)
        if mobile:
            assert box["height"] >= 44, box
    for selector in ["#symBtn", "#indBtn", "#moreTf", "#dotBtn"] + (["#penBtn"] if mobile else []):
        box = page.locator(selector).bounding_box()
        assert box and within(box, top), (width, selector, box, top)
        if mobile:
            assert box["height"] >= 44, box
    assert chart["y"] >= top["height"]-.5
    if mobile:
        assert chart["height"] >= height - 200, (width, height, chart)
        # The footer remains available outside the canvas and touch controls
        # remain distinct from the updated paper/research filters.
        assert page.locator("#goDate").bounding_box()["y"] >= chart["y"] + chart["height"] - .5
        click_menu(page, "Gold call markers")
        for selector in ("#markPaper", "#markZones", "#markExactZones", "#markResearch", "#markSkip"):
            box = page.locator(selector).bounding_box()
            d = page.locator("#dlg").bounding_box()
            assert box and within(box, d) and box["height"] >= 44, (width, selector, box, d)
    assert not errors, errors
    page.close()
    print(f"PASS {width}x{height} chart layout, full default timeframe strip and controls")


if __name__ == "__main__":
    with sync_playwright() as pw:
        exe = os.environ.get("HAZVIEW_CHROMIUM")
        browser = pw.chromium.launch(**({"executable_path": exe} if exe else {}), args=["--no-sandbox"])
        for width, height in ((320,640), (390,844), (844,390), (1024,768), (1440,900)):
            check_layout(browser, width, height)
        browser.close()
