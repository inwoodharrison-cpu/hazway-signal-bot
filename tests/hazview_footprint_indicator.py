"""Actual HazView chart flow regression. All routes and WS are isolated fixtures."""
import os,time
from playwright.sync_api import sync_playwright, expect
from hazview_mobile_browser import load

INIT="""
window.__footSockets=[];
class FixtureWS {
 constructor(url){this.url=url;this.readyState=0;window.__footSockets.push(this);
   setTimeout(()=>{if(this.readyState===0){this.readyState=1;this.onopen?.();}},20);}
 close(){if(this.readyState===3)return;this.readyState=3;this.onclose?.();}
 emit(d){this.onmessage?.({data:JSON.stringify(d)});}
}
window.WebSocket=FixtureWS;
"""
def status(route):
    end=int(time.time())//300*300-300
    route.fulfill(json={"version":"orderflow-status-aggregate-v1","oanda_quote_activity_proxy":{
        "version":"oanda-received-quote-activity-v1","source":"OANDA XAU_USD stored bid/ask samples",
        "state":"observed_contiguous_samples","window_s":300,"start_s":end-300,"end_exclusive_s":end,
        "as_of_s":end+65,"window_age_s":65,
        "quote_activity":{"up_midpoint":128,"down_midpoint":141,"unchanged_midpoint":12,"unique_provider_observations":282}}})

def configure(page):
    page.route("**/api/desk/orderflow-status",status)
    page.route("https://fapi.binance.com/**",lambda route:route.fulfill(status=451,headers={"access-control-allow-origin":"*"},body=""))

def run(browser,width):
    page=browser.new_page(viewport={"width":width,"height":844},is_mobile=width<861,has_touch=width<861)
    page.add_init_script(INIT)
    errors=load(page,configure)
    page.locator("#indBtn").click()
    page.locator('[data-i="x-footprint"]').click()
    label=page.locator(".footprint-status")
    expect(label).to_contain_text("OANDA tick activity")
    expect(label).to_contain_text("Price updates, not executed volume")
    expect(label).to_contain_text("Venue footprint unavailable")
    expect(label).to_contain_text("5m quotes ↑128 ↓141 =12")
    page.wait_for_function("Footprint.debug().quoteBars>0 && cell().chart.sym==='XAUUSD'")
    assert page.evaluate("Footprint.debug().source")=="oanda_quote_activity"
    px=page.evaluate("""() => {
      const ch=cell().chart,[a,b]=ch.range(),x=ch.x,ratio=ch.pixelRatio, d=ch.d;
      const i=Footprint._t.quoteBars(ch,a,b).find(q=>ch.xOf(q.i)>20&&ch.xOf(q.i)<ch.pw-20)?.i;
      if(i==null)return null;
      ch.draw();
      const X=Math.round(ch.xOf(i)*ratio),Y=Math.round((ch.sc.top+ch.sc.h-90-4)*ratio);
      return Array.from(x.getImageData(X,Y,1,1).data);
    }""")
    assert px and px[2]>px[1]+25 and px[1]>px[0]+15,px
    bb=label.bounding_box()
    assert bb and bb["x"]>=0 and bb["x"]+bb["width"]<=width+1 and bb["y"]>=0 and bb["y"]+bb["height"]<=844,bb
    assert page.evaluate("cell().chart.footprintStatus.scrollWidth<=cell().chart.footprintStatus.clientWidth+1")
    # No available candle counts must not be drawn as evidence. Inject a
    # completed independent venue candle (not the quote proxy) at compact zoom.
    page.evaluate("""() => {
      const c=cell().chart, [a,b]=c.range(), st=Footprint.store.XAUUSDT;
      for(let i=a;i<=b;i++)c.d.v[i]=0;
      c.draw();
    }""")
    assert page.evaluate("Footprint.debug().quoteBars") == 0
    expect(label).to_contain_text("Executed footprint unavailable")
    page.evaluate("""() => {
      const c=cell().chart,st=Footprint.store.XAUUSDT,[a,b]=c.range();
      const i=Math.min(c.n-2,b),t=c.d.t[i],tf=c.tf*60;
      for(let m=t/60;m<(t+tf)/60;m++)st.kl.set(m,[10,2,true]);
      st.klFrom=t/60; c.w=7;c.draw();
    }""")
    assert page.evaluate("Footprint.debug().venueBars>0 && Footprint.debug().quoteBars===0")
    expect(label).to_contain_text("Binance separate venue")
    expect(label).to_contain_text("Completed venue qty")
    # Switching symbols must not leak chart provenance or old venue/quote strip.
    page.evaluate("setSym('EURUSD')")
    page.wait_for_function("cell().chart.sym==='EURUSD'")
    expect(label).to_contain_text("unavailable on this market")
    assert page.evaluate("!cell().chart.footprint")
    page.locator("#indBtn").click()
    page.locator('[data-i="x-footprint"]').click()
    expect(label).to_have_count(0)
    assert page.evaluate("!Footprint.on()&&!cell().chart.footprint")
    assert not errors,errors
    page.close()
    print("PASS actual HazView "+str(width)+"px: restricted venue, real chart activity pixels, visible status, missing counts, genuine compact totals, symbol switch, removal",px)

if __name__=="__main__":
    with sync_playwright() as p:
        kw={"executable_path":os.environ["HAZVIEW_CHROMIUM"],"args":["--no-sandbox"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}
        b=p.chromium.launch(**kw)
        run(b,390);run(b,1366);b.close()
