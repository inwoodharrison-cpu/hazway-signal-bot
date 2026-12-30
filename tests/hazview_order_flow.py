"""Synthetic Chromium regression of actual HazView Order Flow panel.
All WebSocket/depth/status messages are local fixtures, no external collection.
"""
import os
import time
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load

TRADE="wss://fstream.binance.com/market/stream?streams=xauusdt@aggTrade"
BOOK="wss://fstream.binance.com/public/stream?streams=xauusdt@bookTicker"
INIT="""
window.__flowSockets=[];
class FakeWS {
 constructor(url){this.url=url;this.readyState=0;window.__flowSockets.push(this);
   setTimeout(()=>{if(this.readyState===0){this.readyState=1;this.onopen?.();}},20);}
 emit(payload){this.onmessage?.({data:JSON.stringify(payload)});}
 close(){if(this.readyState===3)return;this.readyState=3;this.onclose?.();}
}
window.WebSocket=FakeWS;
"""
EMIT="""() => {
 const t=Date.now()-5000, a=__flowSockets.findLast(s=>s.url.endsWith('@aggTrade')&&s.readyState===1),
       b=__flowSockets.findLast(s=>s.url.endsWith('@bookTicker')&&s.readyState===1);
 if(!a||!b)throw Error('routed sockets not open');
 const trade=(id,tm,p,q,m)=>({stream:'xauusdt@aggTrade',data:{e:'aggTrade',s:'XAUUSDT',a:id,T:tm,p:String(p),q:String(q),m}});
 a.emit({...trade(999,t,3600,100,false),stream:'xauusdt@trade'});
 a.emit(trade(999,t,3600,100,'false'));
 for(let i=1;i<=20;i++){
   a.emit(trade(i,t+i*100,i%2?3599:3601,i%2?8:10,i%2===0));
   b.emit({stream:'xauusdt@bookTicker',data:{e:'bookTicker',s:'XAUUSDT',u:i,T:t+i*200,b:'3599.99',a:'3600.01',B:'5',A:'6'}});
 }
 a.emit(trade(20,t+2000,3601,10,true)); // duplicate cannot renew or add
 a.emit(trade(22,t+2200,3601,10,true)); // gap: no full-minute coverage
}"""

def setup(page):
    page.add_init_script(INIT)
    counts={"depth":0,"server":0}
    def depth(route):
        counts["depth"]+=1
        bids=[[f"{3599.99-i*.01:.2f}",str(1+((i*37)%50))] for i in range(500)]
        asks=[[f"{3600.01+i*.01:.2f}",str(1+((i*53)%60))] for i in range(500)]
        now=int(time.time()*1000)
        route.fulfill(json={"lastUpdateId":counts["depth"],"T":now-1,"E":now,"bids":bids,"asks":asks},
                      headers={"access-control-allow-origin":"*"})
    def server(route):
        counts["server"]+=1
        route.fulfill(json={"version":"orderflow-status-aggregate-v1",
             "venue_evidence":{"recent":{"receipt_checked_minutes":3,"expected_completed_minutes":60,
             "contiguous_verified_suffix_minutes":2,"missing_minutes":56,"conflict_minutes":1}},
             "prospective":{"counts":{"pending":1,"frozen":2,"unavailable":0,"uninspected_cases":0,
             "corrupt_cases":0,"pending_past_deadline":1}},"oanda_quote_activity_proxy":{"state":"observed_contiguous_samples","quote_activity":{"up_midpoint":4,"down_midpoint":3,"unchanged_midpoint":2}},"raw_price":"DO_NOT_DISPLAY"})
    errors=load(page,lambda pg:(pg.route("https://fapi.binance.com/**",depth),pg.route("**/api/desk/orderflow-status",server)))
    return counts,errors

def open_panel(page,mobile=False):
    if mobile:
        page.evaluate("view('tray');tab('flow')")
    else:
        page.locator("button[aria-label='More']").click()
        page.locator("#pop button",has_text="Order flow").click()
    page.wait_for_function("__flowSockets.some(s=>s.url.endsWith('@aggTrade')&&s.readyState===1)&&__flowSockets.some(s=>s.url.endsWith('@bookTicker')&&s.readyState===1)")
    urls=page.evaluate("__flowSockets.filter(s=>s.url.includes('fstream.binance.com')).map(s=>s.url)")
    assert sorted(urls)==sorted([TRADE,BOOK]),urls

def run(browser,mobile):
    page=browser.new_page(viewport={"width":390 if mobile else 1366,"height":844 if mobile else 900},
                          is_mobile=mobile,has_touch=mobile)
    counts,errors=setup(page)
    assert counts=={"depth":0,"server":0},counts
    open_panel(page,mobile)
    page.wait_for_function("document.querySelector('#ofStatus')?.textContent.includes('waiting for valid events')")
    assert "receiving" not in page.inner_text("#ofStatus"),page.inner_text("#ofStatus")
    page.wait_for_function("document.querySelector('#ofServer')?.textContent.includes('3/60')")
    assert "DO_NOT_DISPLAY" not in page.inner_text("#ofServer")
    assert "not browser coverage" in page.inner_text("#ofServer")
    assert "OANDA quote proxy: 4 up / 3 down / 2 unchanged (not executed volume)" in page.inner_text("#ofServer")
    page.evaluate(EMIT)
    page.wait_for_function("OrderFlow.state.trades.length===21 && OrderFlow.state.cols.length>=1")
    page.wait_for_function("document.querySelector('#ofStats')?.textContent.includes('21 aggregates')")
    assert "partial" in page.inner_text("#ofStats") and "qty" in page.inner_text("#ofStats")
    assert "receiving" in page.inner_text("#ofStatus")
    px=page.evaluate("""(()=>{const cv=document.querySelector('#ofCanvas'),d=cv.getContext('2d').getImageData(0,0,cv.width,cv.height).data;
      let green=0,red=0,heat=0;for(let i=0;i<d.length;i+=4){const r=d[i],g=d[i+1],b=d[i+2];
      if(g>150&&r<140&&b>80&&b<210)green++;if(r>120&&r>g+40&&r>b+40)red++;if(b>120&&r<120&&g>65)heat++}
      return {green,red,heat,width:cv.width,height:cv.height}})()""")
    assert px["width"]>100 and px["height"]>100 and px["green"]>0 and px["red"]>0 and px["heat"]>0,px
    assert counts["server"]==1,counts
    # A documented HTTP restriction stops the existing depth polling, not an
    # alternate route/provider. Entirely intercepted fixture, no network.
    if not mobile:
        def restricted(route):
            counts["depth"]+=1;route.fulfill(status=429,body="",headers={"access-control-allow-origin":"*"})
        page.route("https://fapi.binance.com/**",restricted)
        page.evaluate("OrderFlow.state.snapAt=Date.now()-6000")
        page.wait_for_function("OrderFlow.state.depthBlocked")
        dcount=counts["depth"]
        page.evaluate("OrderFlow.state.snapAt=Date.now()-6000")
        page.wait_for_timeout(900)
        assert counts["depth"]==dcount
        assert "restricted" in page.inner_text("#ofStatus")
    page.locator("#ofPause").click()
    page.wait_for_function("__flowSockets.every(s=>s.readyState===3)")
    n=page.evaluate("OrderFlow.state.trades.length")
    page.evaluate("""__flowSockets[0].emit({stream:'xauusdt@aggTrade',data:{e:'aggTrade',s:'XAUUSDT',a:23,T:Date.now(),p:'1',q:'1',m:false}})""")
    assert page.evaluate("OrderFlow.state.trades.length")==n
    page.locator("#ofPause").click()
    page.wait_for_function("__flowSockets.length===4 && __flowSockets.slice(2).every(s=>s.readyState===1)")
    # Hidden but still mounted tray must stop both sources and not poll even if due.
    if mobile:page.evaluate("view('chart')")
    else:page.evaluate("document.body.classList.add('notray')")
    page.wait_for_function("__flowSockets.every(s=>s.readyState===3)")
    dc,sc=counts["depth"],counts["server"]
    page.evaluate("OrderFlow.state.serverAt=Date.now()-31000;OrderFlow.state.snapAt=Date.now()-6000")
    page.wait_for_timeout(1300)
    assert counts=={"depth":dc,"server":sc},counts
    assert not errors,errors
    page.close()
    print("PASS actual "+("mobile" if mobile else "desktop")+" panel: routed streams, rendered observed bubbles/depth, retained status, pause/hidden lifecycle",px)


def native_heatmap(browser,mobile):
    from playwright.sync_api import expect
    page=browser.new_page(viewport={"width":390 if mobile else 1366,"height":844},
                          is_mobile=mobile,has_touch=mobile)
    page.add_init_script(INIT)
    calls={"native":0}
    # Real chart fixture's visible latest price is near 2700; samples are direct
    # provider-shaped price buckets at an actual candle time, not interpolated.
    row={}
    def native(route):
        calls["native"]+=1
        state="observed" if calls["native"]==1 else "unavailable"
        route.fulfill(json={"version":"oanda-quoted-liquidity-v1","source":"OANDA XAU_USD account-specific quoted liquidity",
          "state":state,"sample_count":1,"sample_interval_s":5,"history_window_s":2100,
          "as_of_s":time.time(),"epoch":"1234567890abcdef","environment":"practice",
          "samples":[row] if calls["native"]==1 else []})
    errors=load(page,lambda pg:pg.route("**/api/chart-quoted-liquidity*",native))
    assert calls["native"]==0
    row.update(page.evaluate("""()=>{const c=cell().chart,i=c.n-1,t=c.d.t[i],p=c.d.h[i]+.65;
       return {t:Math.min(Date.now()/1000-1,t+c.tf*60-1),bids:[[p-.1,10000],[p-.2,1000]],asks:[[p+.1,5000],[p+.2,300]]};}"""))
    page.locator("#indBtn").click()
    page.locator('[data-i="x-heatmap"]').click()
    label=page.locator(".quote-heatmap-status")
    try:
        expect(label).to_contain_text("OANDA practice quote liquidity")
    except AssertionError as e:
        raise AssertionError((str(e),calls,errors,page.evaluate("({hidden:document.hidden,cells:cells.map(c=>[c.sym,c.chart.sym,c.chart.end,c.chart.el.isConnected,c.chart.el.getClientRects().length])})"))) from e
    expect(label).to_contain_text("Not resting exchange orders / executed volume")
    page.wait_for_function("QuoteHeatmap.debug().cells>0")
    # Canvas pixels at an observed provider bucket differ with overlay toggled.
    proof=page.evaluate("""r=>{
      const c=cell().chart,[a,b]=c.range(),points=QuoteHeatmap._t.plot(c,a,b,[r]);
      c.draw(); const ratio=c.pixelRatio,x=c.x;
      const get=p=>Array.from(x.getImageData(Math.max(0,Math.round(p.x*ratio)-1),Math.max(0,Math.round(p.y*ratio)-1),3,3).data);
      const on=points.map(get);QuoteHeatmap.set(false);c.draw();const off=points.map(get);
      return {cells:points.length,changed:on.some((v,i)=>v.join()!==off[i].join())};
    }""",row)
    assert proof["cells"]>0 and proof["changed"],proof
    expect(label).to_have_count(0)
    assert page.evaluate("__flowSockets.length") == 0 # no additional venue collection
    n=calls["native"];page.wait_for_timeout(1200);assert calls["native"]==n
    assert not errors,errors
    page.close();print("PASS actual chart native quote heatmap "+("mobile" if mobile else "desktop"),proof)

if __name__=="__main__":
    with sync_playwright() as p:
        kw={"executable_path":os.environ["HAZVIEW_CHROMIUM"],"args":["--no-sandbox"]} if os.environ.get("HAZVIEW_CHROMIUM") else {}
        browser=p.chromium.launch(**kw)
        run(browser,False);run(browser,True);native_heatmap(browser,False);native_heatmap(browser,True);browser.close()
