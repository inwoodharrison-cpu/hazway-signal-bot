"""Footprint mode on the chart: numbers at each price level from real-shaped trades (mocked WebSocket and aggTrades history)."""
import json, sys, re
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
INIT = """
class FakeWS{constructor(u){if(u!=='wss://fstream.binance.com/market/stream?streams=xauusdt@aggTrade')throw new Error('Unexpected aggregate route '+u);this.url=u;this.readyState=0;window.__ws=this;let id=1000000,n=0;setTimeout(()=>{this.readyState=1;this.onopen&&this.onopen();
 this.iv=setInterval(()=>{n++;const ch=window.cell&&cell()&&cell().chart,base=(ch&&ch.d&&ch.d.c[ch.d.c.length-1])||2700;
  const p=base+12+Math.sin(n/5)*2.2, sell=(n*7)%5<2, q=(n%17===0?40:Math.random()*4+.2);
  this.onmessage&&this.onmessage({data:JSON.stringify({stream:'xauusdt@aggTrade',data:{e:'aggTrade',s:'XAUUSDT',st:1,a:id++,p:p.toFixed(2),q:q.toFixed(3),T:Date.now(),m:sell}})});},15)},20)}
 close(){clearInterval(this.iv);this.readyState=3;this.onclose&&this.onclose()}}
window.WebSocket=FakeWS;
"""
def history(route):
    url=route.request.url; m=re.search(r"startTime=(\d+)&endTime=(\d+)",url); h={"access-control-allow-origin":"*"}
    if "/klines" in url:
        em=re.search(r"endTime=(\d+)",url); end=int(em[1]) if em else int(__import__("time").time()*1000); rows=[]
        for k in range(1500):
            t=(end//60000-1499+k)*60000; v=3+((k*7)%11); tb=v*(0.7 if (k//40)%2==0 else 0.3)
            rows.append([t,"2700","2701","2699","2700",f"{v}",t+59999,"0",10,f"{tb}","0","0"])
        return route.fulfill(json=rows,headers=h)
    if not m: return route.fulfill(json=[],headers=h)
    s,e=int(m[1]),int(m[2]); rows=[]
    for k in range(900):
        t=s+(e-s)*k//900; p=2700+((k*37)%90)/30-1.5+((k//150)%3)*.4
        rows.append({"a":1000+k+ (s//3600000)%1000*1000,"p":f"{p:.2f}","q":f"{1+(k*13)%9}.{k%10}","T":t,"m":(k*7)%5<2})
    route.fulfill(json=rows,headers=h)
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":1366,"height":900}); page.add_init_script(INIT)
    errs=load(page, lambda pg: pg.route("https://fapi.binance.com/**", history))
    page.evaluate("Footprint.set(true)")
    page.wait_for_function("cell().chart.footprint && Footprint.store.XAUUSDT && Footprint.store.XAUUSDT.trades>300", timeout=20000)
    page.evaluate("(()=>{const c=cell().chart;c.show(c.n-7,c.n+1)})()")
    page.wait_for_timeout(2500)
    page.evaluate("cell().chart.draw()")
    d=page.evaluate("Footprint.debug()"); print("debug",d)
    assert d["candles"]>=2 and d["cells"]>=20, d
    print("basis offset", d.get("offset"))
    px=page.evaluate("""(()=>{const x=cell().chart.x,cv=x.canvas,dd=x.getImageData(0,0,cv.width,cv.height).data;let teal=0,coral=0;
      for(let i=0;i<dd.length;i+=4){const r=dd[i],g=dd[i+1],b=dd[i+2];if(Math.abs(r-61)<12&&Math.abs(g-184)<12&&Math.abs(b-142)<12)teal++;if(Math.abs(r-226)<12&&Math.abs(g-112)<12&&Math.abs(b-106)<12)coral++;}return {teal,coral}})()""")
    print("pixels",px); page.screenshot(path="/tmp/footprint.png"); assert px["teal"]>50, px
    page.screenshot(path="/tmp/footprint.png")
    # every timeframe: candle volume and buyer/seller delta come from the exchange's 1-minute candles
    for tf in (60,240,1440):
        page.evaluate(f"setTf({tf})"); page.wait_for_function(f"cell().tf==={tf} && cell().chart.tf==={tf}",timeout=15000)
        # Wait for actual full source-minute coverage, not merely the first page.
        page.wait_for_function("""() => {
          const c=cell().chart, st=Footprint.store.XAUUSDT, n=c.n, tf=c.tf*60;
          return c.d.t.slice(Math.max(0,n-8),n-1).some(t=>Footprint._t.coarse(st,t,t+tf));
        }""",timeout=30000)
        page.evaluate("(()=>{const c=cell().chart;c.show(Math.max(0,c.n-8),c.n+1)})()"); page.wait_for_timeout(800); page.evaluate("cell().chart.draw()")
        dd=page.evaluate("Footprint.debug()"); print("tf",tf,dd)
        assert dd["coarse"]>=1, ("no candle volume/delta on tf",tf,dd)
    page.evaluate("setTf(1)"); page.wait_for_function("cell().tf===1 && cell().chart.tf===1",timeout=15000); page.wait_for_timeout(800); page.evaluate("cell().chart.draw()")
    page.evaluate("Footprint.set(false)"); page.evaluate("cell().chart.draw()")
    assert page.evaluate("!cell().chart.footprint"), "footprint should switch off"
    assert not errs, errs
    print("PASS footprint draws price-level volume, imbalance and delta, and switches off"); b.close()
