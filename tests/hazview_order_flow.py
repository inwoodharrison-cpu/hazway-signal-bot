"""Order flow tab: heatmap of resting orders and bubbles for executed trades, from the public gold perpetual feed (mocked here)."""
import json, sys
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
INIT = """
window.__sent=0;
class FakeWS{constructor(u){this.url=u;this.readyState=0;window.__ws=this;setTimeout(()=>{this.readyState=1;this.onopen&&this.onopen();
 let p=3600,n=0;this.iv=setInterval(()=>{n++;p+=Math.sin(n/9)*.12;
  this.onmessage&&this.onmessage({data:JSON.stringify({stream:'xauusdt@bookTicker',data:{b:(p-.005).toFixed(3),a:(p+.005).toFixed(3)}})});
  if(n%2===0){const big=n%23===0;this.onmessage&&this.onmessage({data:JSON.stringify({stream:'xauusdt@trade',data:{p:(p-(n%3===0?1.5:0)).toFixed(2),q:(big?60:Math.random()*3+.1).toFixed(3),T:Date.now(),m:(n%3===0)}})})}
 },60)},20)}
 close(){clearInterval(this.iv);this.readyState=3;this.onclose&&this.onclose()}}
window.WebSocket=FakeWS;
"""
def snapshot(route):
    bids=[[f"{3599.99-i*.01:.2f}", str(1+((i*37)%50))] for i in range(1000)]; asks=[[f"{3600.01+i*.01:.2f}", str(1+((i*53)%60)+(300 if i==400 else 0))] for i in range(1000)]
    route.fulfill(json={"bids":bids,"asks":asks},headers={"access-control-allow-origin":"*"})
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":1366,"height":900})
    page.add_init_script(INIT)
    errs=[]; page.on("pageerror",lambda e:errs.append(str(e)))
    load(page, lambda pg: pg.route("https://fapi.binance.com/**", snapshot))
    page.evaluate("document.body.classList.remove('notray');tab('flow')")
    page.wait_for_function("OrderFlow.state.trades.length>25 && OrderFlow.state.cols.length>=3", timeout=20000)
    page.wait_for_timeout(1500)
    txt=page.inner_text("#ofStats"); assert "oz bought" in txt and "oz sold" in txt, txt
    page.screenshot(path="/tmp/orderflow.png")
    print(page.evaluate("JSON.stringify({tr:OrderFlow.state.trades.length,cols:OrderFlow.state.cols.length,mids:OrderFlow.state.mids.length,cv:[document.querySelector('#ofCanvas').width,document.querySelector('#ofCanvas').height],cw:document.querySelector('#ofCanvas').clientWidth,ch:document.querySelector('#ofCanvas').clientHeight})"))
    px=page.evaluate("""(()=>{const cv=document.querySelector('#ofCanvas'),x=cv.getContext('2d');const d=x.getImageData(0,0,cv.width,cv.height).data;let green=0,red=0,heat=0;for(let i=0;i<d.length;i+=4){const r=d[i],g=d[i+1],bl=d[i+2];if(g>180&&r<140&&bl>120&&bl<200)green++;if(r>120&&r>g+50&&r>bl+50)red++;if(bl>150&&r<100&&g>90)heat++}return {green,red,heat}})()""")
    assert px["green"]>100 and px["red"]>100 and px["heat"]>500, px
    page.screenshot(path="/tmp/orderflow.png")
    assert not errs, errs
    print("PASS order flow tab draws the heatmap and buy/sell bubbles", px)
    b.close()
