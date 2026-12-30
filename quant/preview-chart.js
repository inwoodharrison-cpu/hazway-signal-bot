/* Lightweight workspace host for the actual HazView Chart engine.
   Data is supplied by the host's existing authorized endpoint. No independent
   stream, brokerage, strategy or local account runs here. */
import './engine.js';
import './chart.js';
const {Chart,K,O}=globalThis.HazwayChartCore;
Object.assign(K,{bg:'#000000',grid:'#151515',ink:'#d1d4dc',mute:'#787b86',up:'#089981',dn:'#f23645',cu:'#2962ff',cd:'#000000',wu:'#2962ff',bu:'#2962ff',wd:'#b2b5be',bd:'#b2b5be',gold:'#2962ff',line:'#242424',me:'#2962ff',ai:'#ab47bc'});
O.countdown=false;
const finite=x=>typeof x==='number'&&Number.isFinite(x), positive=x=>finite(x)&&x>0;
export function candleData(rows){
 const out={t:[],o:[],h:[],l:[],c:[]};
 for(const r of rows||[]){
  const v=Array.isArray(r)?{time:r[0],open:r[1],high:r[2],low:r[3],close:r[4]}:r;
  if(!v||!Number.isInteger(v.time)||v.time<0||!['open','high','low','close'].every(k=>positive(v[k]))||v.low>Math.min(v.open,v.close)||v.high<Math.max(v.open,v.close)||v.time<=(out.t.at(-1)??-1))continue;
  out.t.push(v.time);out.o.push(v.open);out.h.push(v.high);out.l.push(v.low);out.c.push(v.close);
 }
 return out;
}
function checkedTf(tf){return Number.isFinite(tf)&&tf>0?tf:5;}
export function createChart(host,options={}){
 if(!host)throw Error('HazView chart host unavailable');
 const el=document.createElement('div');Object.assign(el.style,{position:'absolute',inset:'0',overflow:'hidden'});
 if(getComputedStyle(host).position==='static')host.style.position='relative';
 host.append(el);host.dataset.chartEngine='hazview';
 const lines=new Set(),priceLines=new Set(),primitives=new Set(),subs=new Set();
 let markers=[],tf=checkedTf(options.timeframe),wantView=null,fitNext=true,rangeSignature='',removed=false;
 const chart=new Chart(el,{hover:i=>options.hover?.(i,chart.d)});
 chart.cv.style.display='block';if(options.touchAction==='pan-y')chart.cv.style.touchAction='pan-y';chart.sym=options.symbol||'XAUUSD';chart.dg=Number.isInteger(options.digits)?options.digits:2;
 let currentRows=[];
 const getRange=()=>chart.d?.t?.length&&chart.W?{from:chart.indexAt(0)-.5,to:chart.indexAt(chart.pw)+.5}:null;
 function applyView(v){if(!v||!finite(v.from)||!finite(v.to)||v.to<=v.from||!chart.d?.t?.length||!chart.W)return false;
  chart.w=Math.max(.6,Math.min(40,chart.pw/Math.max(5,v.to-v.from)));chart.off=v.to-(chart.n-1);chart.viewStamp=null;chart.paint();return true;}
 function fitContent(){const n=chart.d?.t?.length||0;if(n)wantView={from:Math.max(0,n-Math.min(100,n)),to:n+3};if(applyView(wantView)){wantView=null;fitNext=false;}}
 const scale={getVisibleLogicalRange:getRange,setVisibleLogicalRange(v){wantView=v;fitNext=false;if(applyView(v))wantView=null;},
  fitContent, width:()=>Math.max(0,chart.pw||0),options:()=>({barSpacing:chart.w}),applyOptions:()=>chart.paint(),
  timeToCoordinate(t){if(!chart.d?.t?.length||!finite(t)||!chart.W||t<chart.d.t[0]||t>chart.d.t.at(-1))return null;return chart.xOf(chart.idx(t));},
  subscribeVisibleLogicalRangeChange(fn){subs.add(fn);},unsubscribeVisibleLogicalRangeChange(fn){subs.delete(fn);}};
 const series={
  setData(rows){currentRows=rows||[];const d=candleData(currentRows);if(!d.t.length){chart.setData(d,tf);return}
   const initial=!chart.d?.t?.length||chart.tf!==tf;chart.setData(d,tf);chart.size();if(wantView){if(applyView(wantView))wantView=null;}else if(initial||fitNext){fitContent();fitNext=false;}},
  setTimeframe(v){const next=checkedTf(v);if(next!==tf){tf=next;fitNext=true;wantView=null;}},
  applyOptions(o){const n=o?.priceFormat?.precision;if(Number.isInteger(n)&&n>=0&&n<=8)chart.dg=n;chart.paint();},
  setMarkers(ms){markers=Array.isArray(ms)?ms:[];chart.paint();},
  createPriceLine(o){const line={...o};if(positive(line.price))priceLines.add(line);chart.paint();return line;},
  removePriceLine(line){priceLines.delete(line);chart.paint();},
  priceToCoordinate(p){return chart.sc&&positive(p)?chart.y(p):null;},
  attachPrimitive(p){primitives.add(p);p.attached?.({chart:api,series,requestUpdate:()=>chart.paint()});chart.paint();},
  detachPrimitive(p){primitives.delete(p);p.detached?.();chart.paint();}
 };
 function runPrimitives(layer){const x=chart.x,ratio=chart.pixelRatio||1;
  for(const p of primitives){for(const v of p.paneViews?.()||[]){if((v.zOrder?.()==='bottom'?'bottom':'top')!==layer)continue;
   const renderer=v.renderer?.();if(!renderer)continue;x.save();try{
    renderer.draw?.({useBitmapCoordinateSpace(fn){x.save();x.setTransform(1,0,0,1,0,0);try{fn({context:x,bitmapSize:{width:chart.pw*ratio,height:chart.sc.h*ratio},horizontalPixelRatio:ratio,verticalPixelRatio:ratio})}finally{x.restore()}}});
   }finally{x.restore();}}}
 }
 chart.externalLayers=(layer,a,b)=>{
  runPrimitives(layer);options.layers?.(layer,chart,a,b);if(layer!=='top')return;const x=chart.x,d=chart.d;
  for(const l of lines){let started=false;x.save();x.strokeStyle=l.opts.color||K.gold;x.lineWidth=l.opts.lineWidth||1.5;x.setLineDash(l.opts.lineStyle?[4,4]:[]);x.beginPath();
   for(let i=a;i<=b;i++){const p=l.data.get(d.t[i]);if(!finite(p)){started=false;continue}const X=chart.xOf(i),Y=chart.y(p);started?x.lineTo(X,Y):x.moveTo(X,Y);started=true;}x.stroke();x.restore();}
  for(const l of priceLines){const y=chart.y(l.price);if(y>=0&&y<=chart.sc.h)chart.hl(l.price,l.color||K.gold,l.title||'',!!l.lineStyle);}
  for(const m of markers){if(!finite(m.time)||m.time<d.t[0]||m.time>d.t.at(-1)+tf*60)continue;const i=chart.idx(m.time);if(i<a||i>b)continue;const below=m.position==='belowBar',X=chart.xOf(i),Y=chart.y(below?d.l[i]:d.h[i])+(below?10:-10);x.save();x.fillStyle=m.color||K.gold;x.textAlign='center';x.font='10px system-ui';x.beginPath();
   if((m.shape||'').startsWith('arrow')){x.moveTo(X,Y);x.lineTo(X-4,Y+(below?7:-7));x.lineTo(X+4,Y+(below?7:-7));x.closePath();}else{x.arc(X,Y,3,0,Math.PI*2)}x.fill();if(m.text)x.fillText(String(m.text).slice(0,70),X,Y+(below?15:-10));x.restore();}
 };
 chart.externalScalePrices=()=>[...priceLines].filter(l=>l.autoscale===true).map(l=>l.price).concat(options.scalePrices?.()||[]);
 chart.externalRendered=()=>{if(removed)return;if(wantView&&applyView(wantView))wantView=null;
  if(chart.sc){for(const l of priceLines){if(l.axisLabelVisible===false)continue;chart.tag(l.price,l.color||K.gold,'#ffffff');}}
  const v=getRange(),key=v?JSON.stringify([v.from,v.to,chart.d.t.length]):'';if(key!==rangeSignature){rangeSignature=key;for(const fn of subs)queueMicrotask(()=>{if(!removed)fn(v)})}
 };
 const api={addCandlestickSeries:()=>series,addLineSeries(opts={}){const l={opts,data:new Map(),setData(rows){l.data=new Map((rows||[]).filter(r=>finite(r.time)&&finite(r.value)).map(r=>[r.time,r.value]));chart.paint()}};lines.add(l);return l;},
  removeSeries(l){lines.delete(l);chart.paint();},timeScale:()=>scale,paneSize:()=>({width:chart.pw,height:chart.sc?.h||0}),chart,series,
  setTimeframe(v){series.setTimeframe(v);},setData:series.setData,remove(){removed=true;chart.ro.disconnect();chart.stopGlide();if(chart.raf)cancelAnimationFrame(chart.raf);if(chart.crossRaf)cancelAnimationFrame(chart.crossRaf);for(const p of primitives)p.detached?.();subs.clear();el.remove();}};
 return api;
}
