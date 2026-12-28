"""Mobile: the Indicators menu has a Clear chart button that removes indicators and drawings."""
import sys; sys.path.insert(0,'.')
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    load(page)
    page.evaluate("TVCmd('add rsi');TVCmd('add supertrend');TVCmd('mark order blocks');TVCmd('draw trend lines')")
    page.wait_for_timeout(2500)
    before=page.evaluate("JSON.stringify({s:cell().scripts.length,d:Draw.count(cell().sym)})")
    page.evaluate("document.querySelector('#indBtn').click()")
    page.click("#iclear")
    page.wait_for_function("cell().scripts.length===0 && Draw.count(cell().sym)===0")
    print(before,'->',page.evaluate("JSON.stringify({s:cell().scripts.length,d:Draw.count(cell().sym)})"))

    b.close()
