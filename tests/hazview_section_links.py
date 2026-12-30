"""Existing section deep links, no model, provider data or order calls."""
import os
from playwright.sync_api import sync_playwright,expect
from hazview_mobile_browser import load
from hazview_order_flow import INIT

def run(browser,width):
    mobile=width<861
    page=browser.new_page(viewport={"width":width,"height":844},is_mobile=mobile,has_touch=mobile)
    # Every external HTTP request is already blocked by the base fixture;
    # block the separate-venue socket too, so this cannot start collection.
    page.add_init_script(INIT)
    errors=load(page)
    page.evaluate("location.hash='orderflow'")
    expect(page.locator("#pane .ofhead")).to_contain_text("separate venue")
    assert page.evaluate("S.tab==='flow'")
    if mobile: assert page.evaluate("document.body.dataset.v==='tray'")
    page.evaluate("location.hash='jarvis'")
    page.wait_for_function("!document.body.classList.contains('nochat')")
    if mobile:assert page.evaluate("document.body.dataset.v==='chat'")
    page.evaluate("location.hash='replay'")
    page.wait_for_function("Rep.on && !!document.querySelector('.rep')")
    mark=page.evaluate("Rep.t")
    page.evaluate("location.hash='replay'")
    page.wait_for_function("location.hash===''")
    assert page.evaluate("Rep.on && Rep.play===null && Rep.t==="+str(mark))
    got=page.evaluate("async()=>{Rep.stop();return await TVCmd('open market replay',false)}")
    assert got is True,got
    page.wait_for_function("Rep.on")
    page.evaluate("async()=>await TVCmd('open Jarvis chat',false)")
    page.wait_for_function("!document.body.classList.contains('nochat')")
    assert not errors,errors
    page.close()
    print("PASS",width,"section links, replay idempotent, no real provider connection")

if __name__=="__main__":
    with sync_playwright() as p:
        exe=os.environ.get("HAZVIEW_CHROMIUM")
        browser=p.chromium.launch(**({"executable_path":exe} if exe else {}),args=["--no-sandbox"])
        for w in (390,1280):run(browser,w)
        browser.close()
