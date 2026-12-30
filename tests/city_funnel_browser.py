"""Browser check of the exact City Performance renderer and existing dialog CSS.

Local synthetic aggregate receipts only, not a live City/market/provider session.
"""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

source=Path(__file__).resolve().parents[1].joinpath("city_v8.html").read_text()
css=next(row for row in source.splitlines() if row.startswith("#hz-operations{"))
start=source.index("function opsNode(")
end=source.index("function opsOpen(",start)
helpers=source[start:end]
start=source.index(" if(opsPage==='Performance')")
end=source.index(" if(opsPage==='Agents')",start)
performance=source[start:end]
script=helpers+"""
const opsBody=document.querySelector('.hz-ops-body');
const opsPage='Performance',live={};
let data;
function opsData(k){return k==='funnel'?data:null}
window.fixtureRender=function(receipt){data=receipt;opsBody.replaceChildren();renderPerformance()}
function renderPerformance(){
"""+performance+"\n}"
markup=f"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>{css}</style>
</head><body style="margin:0;background:#070c14;font-family:Arial,sans-serif"><dialog id="hz-operations">
<header class="hz-ops-head"><strong>Live desk activity</strong></header><div class="hz-ops-tabs">Performance</div>
<div class="hz-ops-body"></div></dialog><script>{script}</script></body></html>"""

sample={"counts":{"stored_cycles":40,"valid_cycles":40,"cycles_no_detected":40,"versioned_cycles":40},
        "versioned_stage_counts":{"published":0,"pending":0},
        "arming_coverage":{"latest_versioned":{"session":"LONDON","age_s":20,"armed":1,"detected":0},
                          "unarmed_cycles":33,"armed_no_detection":7,"unarmed_detected":0},
        "detector_observation_coverage":{"known_cycles":7,"unknown_cycles":33,
                         "latest":{"at":1798617000,"counts":{"raw":1,"expired":1,"eligible":0,"entry":98765.4321}}},
        "london_midpoint_input_coverage":{"known_cycles":7,"unknown_cycles":0,
                         "latest":{"at":1798617000,"coverage":{"state":"aligned_inputs_available",
                             "range_expected_m15":28,"range_aligned_m15":28,"london_due_m15":3,
                             "london_contiguous_m15":3,"first_possible_confirmation_at":1798614900,"entry":98765.4321}}}}

with sync_playwright() as p:
    browser=p.chromium.launch()
    for width,height in ((320,640),(390,844),(1280,800)):
        page=browser.new_page(viewport={"width":width,"height":height})
        errors=[];requests=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.on("request",lambda req:requests.append(req.url))
        page.set_content(markup)
        page.evaluate("document.querySelector('#hz-operations').showModal()")
        page.evaluate("window.fixtureRender", sample)
        def line(label):
            row=page.locator(".hz-ops-line").filter(has=page.locator("span",has_text=label))
            assert row.count()==1,(width,label,row.count())
            return row.locator("strong").inner_text()
        assert line("Latest raw / expired outputs")=="1 / 1"
        assert line("Latest fresh detector outputs")=="0"
        assert line("Asia M15 aligned / expected")=="28 / 28"
        assert line("London M15 contiguous / due")=="3 / 3"
        assert line("Latest London midpoint inputs").startswith("Due inputs aligned")
        assert "98765.4321" not in page.locator("body").inner_text()
        assert "not missed trades or orders" in page.locator("body").inner_text()
        assert "does not establish a setup or eligibility" in page.locator("body").inner_text()
        def fits():
            d=page.locator("#hz-operations").evaluate("""e=>({width:e.clientWidth,scroll:e.scrollWidth,rect:e.getBoundingClientRect().toJSON()})""")
            assert d["scroll"]<=d["width"]+1,(width,d)
            assert d["rect"]["left"]>=-1 and d["rect"]["right"]<=width+1,(width,d)
        fits()
        bad=json.loads(json.dumps(sample))
        bad["london_midpoint_input_coverage"]["latest"]["coverage"].update(state="london_prefix_input_incomplete",london_contiguous_m15=1)
        page.evaluate("window.fixtureRender",bad)
        assert "London inputs incomplete" in line("Latest London midpoint inputs")
        assert line("London M15 contiguous / due")=="1 / 3"
        fits()
        old={k:v for k,v in sample.items() if k not in ("detector_observation_coverage","london_midpoint_input_coverage")}
        page.evaluate("window.fixtureRender", old)
        assert line("Latest raw / expired outputs")=="Unavailable"
        assert line("Latest fresh detector outputs")=="Unavailable"
        assert "London midpoint input coverage unavailable" in page.locator("body").inner_text()
        assert page.locator(".hz-ops-line").filter(has_text="Asia M15 aligned / expected").count()==0
        fits()
        assert not requests,(width,requests)
        assert not errors,(width,errors)
        page.close()
        print(f"City Performance detector coverage browser {width}x{height}: pass")
    browser.close()
