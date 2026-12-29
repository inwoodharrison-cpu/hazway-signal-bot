import sys; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":1366,"height":900}); errs=load(page)
    page.click("#indBtn"); page.wait_for_selector('[data-i="x-footprint"]')
    assert "Footprint" in page.inner_text('[data-i="x-footprint"]')
    page.click('[data-i="x-footprint"]'); page.wait_for_function("Footprint.on()")
    assert page.evaluate("!!cell().chart.footprint")
    print("PASS footprint is in the Indicators list and turns on", errs); b.close()
