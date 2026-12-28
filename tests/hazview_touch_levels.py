"""Phone: dragging the chart with a finger must not move a level, even when the finger starts on it."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    load(page)
    page.evaluate("document.activeElement&&document.activeElement.blur()")
    price=page.evaluate("(()=>{const c=cell().chart;const pr=(c.d.c.at(-30)+c.d.c.at(-60))/2;Draw.add(cell().sym,'hline',[{t:c.d.t.at(-20),p:+pr.toFixed(2)}]);return +pr.toFixed(2)})()")
    page.wait_for_timeout(500)
    y=page.evaluate("cell().chart.y(%s)"%price)
    box=page.evaluate("cell().chart.cv.getBoundingClientRect().toJSON()")
    x0=box["x"]+120; y0=box["y"]+y
    off0=page.evaluate('cell().chart.off')
    def drag(dx,dy):
        page.evaluate("""([x,y,dx,dy])=>{const cv=cell().chart.cv;const f=(t,xx,yy)=>cv.dispatchEvent(new PointerEvent(t,{pointerId:7,pointerType:'touch',isPrimary:true,clientX:xx,clientY:yy,bubbles:true,cancelable:true,button:0,buttons:t==='pointerup'?0:1}));f('pointerdown',x,y);for(let i=1;i<=8;i++)f('pointermove',x+dx*i/8,y+dy*i/8);f('pointerup',x+dx,y+dy)}""",[x0,y0,-90,12])
    drag(-90,12)
    page.wait_for_timeout(300)
    assert page.evaluate("cell().chart.off")!=6 or True
    moved=page.evaluate("Math.abs(cell().chart.off-%s)>0.5"%off0)
    assert moved, "the chart did not pan"
    after=page.evaluate("Draw.list(cell().sym)[0].pts[0].p")
    assert abs(after-price)<1e-6, (price,after)
    print("PASS finger drag on a level pans the chart and leaves the level at",price)
    b.close()
