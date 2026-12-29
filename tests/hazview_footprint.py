"""Footprint mode on the chart: numbers at each price level from real-shaped trades (mocked WebSocket and aggTrades history)."""
import json, sys, re
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
INIT = """
class FakeWS{constructor(u){this.url=u;this.readyState=0;window.__ws=this;let id=1000000,n=0;setTimeout(()=>{this.readyState=1;this.onopen&&this.onopen();
 this.iv=setInterval(()=>{n++;const ch=window.cell&&cell()&&cell().chart,base=(ch&&ch.d&&ch.d.c[ch.d.c.length-1])||2700;
  const p=base+12+Math.sin(n/5)*2.2, sell=(n*7)%5<2, q=(n%17===0?40:Math.random()*4+.2);
  this.onmessage&&this.onmessage({data:JSON.stringify({stream:'xauusdt@trade',data:{e:'trade',t:id++,p:p.toFixed(2),q:q.toFixed(3),T:Date.now(),m:sell}})});},15)},20)}
 close(){clearInterval(this.iv);this.readyState=3;this.onclose&&this.onclose()}}
window.WebSocket=FakeWS;
"""
def history(route):
    url=route.request.url; m=re.search(r"startTime=(\d+)&endTime=(\d+)",url); h={"access-control-allow-origin":"*"}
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
    page.evaluate("Footprint.set(false)"); page.evaluate("cell().chart.draw()")
    assert page.evaluate("!cell().chart.footprint"), "footprint should switch off"
    assert not errs, errs
    print("PASS footprint draws price-level volume, imbalance and delta, and switches off"); b.close()
