"""Actual HazView chart + indicator picker, synthetic market fixture."""
import os
import re
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load

NAME = "Directional price efficiency"

def run(browser):
    for width,height,touch in [(320,640,True),(1280,800,False)]:
        page=browser.new_page(viewport={"width":width,"height":height},is_mobile=touch,has_touch=touch)
        errors=load(page)
        assert page.evaluate("!cell().chart.scripts.some(s=>s.name==='Directional price efficiency')")
        page.evaluate("document.fonts.ready.then(()=>true)")
        original=page.evaluate("cell().chart.scripts.filter(s=>s.res&&!s.hide&&!s.res.meta.overlay&&s.res.plots.some(p=>!p.hide)).length")
        page.locator("#indBtn").click()
        page.locator("#iq").fill("efficiency")
        entry=page.locator("#il [data-i=b-efficiency]")
        expect(entry).to_contain_text("not executed volume")
        entry.click()
        page.wait_for_function("""cell().chart.scripts.some(s=>s.name==='Directional price efficiency'&&s.res?.plots[0].data.some(Number.isFinite)&&!s.res.meta.overlay)""")
        check="""() => {
            const c=cell().chart, s=c.scripts.find(s=>s.name==='Directional price efficiency');
            return s.res.plots[0].data.filter(Number.isFinite).every(v=>v>=-100&&v<=100)
                && s.res.T.at(-1)===c.d.t.at(-1) && !Number.isFinite(s.res.plots[0].data.at(-1))
                && c.sc.h>100
        }"""
        assert page.evaluate(check)
        # The chart may resize after fonts and the mobile modal settle. Verify
        # rendered pane geometry against the current canvas, not a stale
        # absolute height captured before the picker opened.
        page.wait_for_function("""n=>{
            const c=cell().chart, ph=c.H-24;
            const subs=c.scripts.filter(s=>s.res&&!s.hide&&!s.res.meta.overlay&&s.res.plots.some(p=>!p.hide)).slice(0,8);
            const expected=ph-Math.min(ph*.55/subs.length,ph*.22,130)*subs.length;
            return subs.length===n+1 && c.sc.h<ph && Math.abs(c.sc.h-expected)<1;
        }""",arg=original)

        page.evaluate("TV.ui.goTf(15)")
        page.wait_for_function("cell().tf===15&&cell().chart.tf===15&&"+check.replace("() =>","(()=>",1)+")()")
        row=page.locator(".sc").filter(has_text=re.compile(NAME,re.I)).first
        expect(row).to_be_visible()
        row.get_by_role("button",name="Remove",exact=False).click()
        page.wait_for_function("!cell().chart.scripts.some(s=>s.name==='Directional price efficiency')")
        assert not errors,errors
        print(f"PASS {width}px: off by default, real indicator picker/pane, timeframe recomputation, forming bar excluded, remove")
        page.close()

if __name__=="__main__":
    with sync_playwright() as p:
        b=p.chromium.launch(**({"executable_path":os.environ["HAZVIEW_CHROMIUM"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}),args=["--no-sandbox"])
        run(b);b.close()
