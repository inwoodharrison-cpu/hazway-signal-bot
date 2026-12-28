const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync('quant/chart.js','utf8');
const canvas=()=>({
  handlers:{},addEventListener(k,f){this.handlers[k]=f},style:{},
  getBoundingClientRect:()=>({left:0,top:0}),getContext:()=>({}),setAttribute(){}
});
const document={createElement:canvas},ResizeObserver=class{observe(){}};
const frames=new Map();let frame=0;
const requestAnimationFrame=f=>{frames.set(++frame,f);return frame},cancelAnimationFrame=id=>frames.delete(id);
const C=eval(src+'\nChart'), c=new C({append(){}},{});
c.W=390;c.H=700;c.d={t:Array.from({length:10000},(_,i)=>i)};c.sc={top:0,h:600,min:100,max:200};c.hit=()=>null;
function touch(type,pointerId,clientX){c.cv.handlers['pointer'+type]({type:'pointer'+type,pointerId,clientX,clientY:50,pointerType:'touch',button:0})}
const at=x=>c.off-(c.pw-x)/c.w, approx=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const anchor=at(150);touch('down',1,100);touch('down',2,200);touch('move',2,250);
approx(at(175),anchor);
touch('up',2,250);const previous=c.off;touch('move',1,100);assert.equal(c.off,previous);
touch('move',1,110);approx(c.off,previous-10/c.w);touch('cancel',1,110);assert.equal(c.pt.size,0);

// The same historical candle stays at the same pixel after an in-place append.
c.off=-500;c.syncViewport();const i=c.iOf(c.pw/2),t=c.d.t[i],x=c.xOf(i);
c.d.t.push(10000,10001);c.setData(c.d,15);
approx(c.xOf(c.idx(t)),x);
// Inserting older data (including missed candles inside the window) is stable.
const old=c.d.t;
c.setData({t:[-2,-1,...old.slice(0,9900),9899.5,...old.slice(9900)]},15);
approx(c.xOf(c.idx(t)),x);
// Normal live edge follows the new candle, without pinning the old bar.
c.off=6;c.syncViewport();const latest=c.d.t.at(-1),liveX=c.xOf(c.idx(latest));
c.d.t.push(10002);c.syncViewport();approx(c.xOf(c.idx(latest)),liveX-c.w);
assert.equal(c.off,6);
// New ticks during a drag update the drag origin, preventing a snap back.
c.off=-100;c.syncViewport();touch('down',3,120);
const held=c.xOf(c.iOf(120)),heldT=c.d.t[c.iOf(120)];
c.d.t.push(10003);c.syncViewport();touch('move',3,130);
approx(c.xOf(c.idx(heldT)),held+10);touch('cancel',3,130);
// Fractional mouse-wheel zoom does not round the anchor to a different bar.
const fractional=c.indexAt(146.37); c.zoom(1.19,146.37);approx(c.indexAt(146.37),fractional);
const beforePrice=c.price(175),beforeSpan=c.sc.max-c.sc.min,base=(c.sc.max+c.sc.min)/2-c.po*beforeSpan;
c.priceZoom(1.23,175);const span=beforeSpan/c.pz,center=base+c.po*span;
approx(center+(.5-175/c.sc.h)*span,beforePrice);

// Label collision and bounds: occupied zone/indicator labels trigger a free slot.
c.labelRects=[{l:0,r:c.pw,t:48,b:62}];c.labelTop=40;c.tags=[];
const p=c.placeCallLabel(95,150,55,1);assert.ok(p);
assert.ok(p.y>=40&&p.y<=c.sc.h-9);
assert.ok(p.y-7>=64 || p.y+7<=46);
const previousWidth=c.W;c.W=1200;c.labelRects=[{l:850,r:950,t:48,b:62}];
const desktopLabel=c.placeCallLabel(95,900,55,1);assert.ok(desktopLabel);assert.equal(desktopLabel.x,900);
c.W=previousWidth;

// A mouse-only crosshair update schedules an overlay repaint, not a full chart draw.
c.raf=0;c.crossRaf=0;frames.clear();let full=0,cross=0;
c.draw=()=>full++;c.drawCross=()=>cross++;
c.cv.handlers.pointermove({pointerId:9,clientX:110,clientY:90,pointerType:'mouse'});
assert.ok(c.crossRaf);assert.equal(c.raf,0);
const callback=frames.get(c.crossRaf);callback();assert.equal(cross,1);assert.equal(full,0);
assert.notEqual(c.cv,c.crossCv);assert.equal(c.crossCv.style.pointerEvents,'none');
console.log('Pinch, handoff, pan, historical/live anchoring, wheel and price zoom, label collision and crosshair overlay passed');
