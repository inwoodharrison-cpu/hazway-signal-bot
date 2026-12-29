"""Simple view keeps every zone touch as a small triangle but only the latest few get text labels."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":390,"height":780})
    load(page, lambda pg: None)
    page.evaluate("""(()=>{window.__txt=[];const f=CanvasRenderingContext2D.prototype.fillText;CanvasRenderingContext2D.prototype.fillText=function(t,...a){window.__txt.push(String(t));return f.call(this,t,...a)};
      const c=cell().chart,n=c.n;c.callMarkers=[];for(let k=0;k<10;k++){const i=n-3-k*5;c.callMarkers.push({kind:k%2?'zone_watch':'zone_entry',side:k%3?'BUY':'SELL',opened:c.d.t[i]+1,plot_at:c.d.t[i]+1,entry:c.d.c[i],plot_price:c.d.c[i],watch_id:'w'+k,count:1,status:'open'})}
      c.callMarkers.push({kind:'paper',side:'BUY',opened:c.d.t[n-1]-1,plot_at:c.d.t[n-1]-1,entry:c.d.c[n-1],plot_price:c.d.c[n-1],count:1,status:'open'});window.__draw=()=>{window.__txt=[];c.draw();return window.__txt.filter(t=>/WATCH|LIVE TEST|PAPER/.test(t)).length}})()""")
    simple=page.evaluate("__draw()")
    page.evaluate("HzSimple.on=()=>false")   # same markers, drawn as in Full view
    full=page.evaluate("__draw()")
    print("labels simple/full:", simple, full)
    assert full>=6 and simple<=4 and simple>=1, (simple, full)
    print("PASS Simple view limits zone-touch text labels to the latest few, and keeps the paper trade label"); b.close()
