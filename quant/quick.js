function positionIntent(t){
 t=t.toLowerCase().replace(/\balong and (?:a )?short\b/g,'a long and short');
 if(/\b(close|cancel|delete|remove|explain|history|backtest|don't|do not|how long|long term|short term|my positions?)\b/.test(t))return [];
 if(/\b(analy[sz]e|scan|check|read) (the |this |my )?(chart|market)\b/.test(t)&&! /\b(long|short|buy|sell)\b/.test(t))return [1,-1];
 // Buy-side / sell-side liquidity, order blocks and zones are drawings, not position boxes.
 if(/\b(liquidity|order blocks?|fair value gaps?|fvg|supply|demand|support|resistance)\b/.test(t)&&!/\b(positions?|set ?ups?|trades?|entries|entry)\b/.test(t))return [];
 const both=/\b(both sides|both positions|both setups)\b/.test(t);
 const l=both||/\b(long|longs|buy)\b/.test(t),s=both||/\b(short|shorts|sell)\b/.test(t);
 if(!(l&&s)&&!/(positions?|entries|entry|set ?ups?|trade|where|show|mark|draw|take profit|go (long|short)|^(long|short|buy|sell)[.!?]?$)/.test(t))return [];
 return [l&&1,s&&-1].filter(Boolean);
}
function levelsFor(d,n,side,gold,spread,dg){
 if(n<32)return;
 const atr=Studies.atr(d,n),px=d.c[n-1],tick=10**-dg;
 if(!(atr>0&&px>0))return;
 const pad=Math.max(atr*.25,spread,tick*2);
 const candidates=Studies.pivots(d,Math.max(0,n-120),n,3).reverse();
 for(const p of candidates){
  if(p.up!==(side<0)||side*(px-p.p)<=pad||Math.abs(px-p.p)>4*atr)continue;
  const lows=side>0?d.l:d.h;
  if(lows.slice(p.i+1,n).some(v=>side*(v-p.p)<0))continue;
  const entry=+(p.p+side*pad).toFixed(dg);
  const risk=Math.ceil(Math.max(gold?6:0,Math.abs(entry-p.p)+pad,1.2*atr)/tick)*tick;
  if(gold&&risk>10.000001)continue;
  const targets=[0,-1,1,2].map(k=>+(entry+side*risk*k).toFixed(dg));
  if(targets.every(x=>x>0))return targets;
 }
}
function chartRequest(t){
 t=t.toLowerCase().replace(/\balong and (?:a )?short\b/g,'a long and short');
 if(/\b(remove|clear|delete|hide|cancel|don't|do not|explain|backtest|write|code)\b/.test(t))return;
 if(/\b(entry|enter|entries|golden pocket|golden zone)\b/.test(t)&&/\b(fib|fibonacci|retracement|golden|there|that|it)\b/.test(t))return 'fib-entry';
 if(/\b(supply|demand|support|resistance)\b/.test(t))return 'zones';
 if(/\b(make|find|give|pick|take|place|suggest|show|draw|mark|plan)\b.*\b(trade|setup|position)\b/.test(t)&&!/\b(long|short|buy|sell|both)\b/.test(t))return 'best';
}
function chartZones(t,d,n,dg){
 const atr=Studies.atr(d,n),px=d.c[n-1],out=[];
 const pivots=Studies.pivots(d,Math.max(0,n-240),n,4);
 for(const name of ['support','resistance','supply','demand']){
  if(!t.toLowerCase().includes(name))continue;
  const high=['supply','resistance'].includes(name),zone=['supply','demand'].includes(name),used=[];
  for(const p of pivots.filter(p=>p.up===high).sort((a,b)=>Math.abs(a.p-px)-Math.abs(b.p-px))){
   const i=p.i,sign=high?-1:1;
   if((px-p.p)*sign<=0||used.some(v=>Math.abs(v-p.p)<atr*.65))continue;
   if(d.c.slice(i+1,n).some(v=>(v-p.p)*sign<0))continue;
   if(zone&&!d.c.slice(i+1,i+5).some(v=>(v-p.p)*sign>=atr*1.5))continue;
   const edge=p.p+sign*Math.max(.15*atr,Math.min(.65*atr,Math.abs(p.p-(high?Math.max:Math.min)(d.o[i],d.c[i]))));
   out.push({what:name,kind:zone?'zone':'level',p1:p.p,p2:zone?edge:undefined,t1:d.t[i],color:high?'#ff727f':'#56adff',text:name+' '+p.p.toFixed(dg)});
   used.push(p.p);if(used.length===2)break;
  }
 }
 return out;
}
function drawPaperBoxes(ch){
 const groups=new Map(),x=ch.x;
 for(const q of ch.draws)if(q.paperBox&&q.quick===ch.tf&&ch.idx(q.t1)<ch.n){
  if(!groups.has(q.paperBox))groups.set(q.paperBox,[]);
  groups.get(q.paperBox).push(q);
 }
 let j=0;ch.boxCount=0;
 for(const [name,rows] of groups){
  if(rows.length!==4)continue;
  const [entry,stop,first,last]=rows.map(q=>ch.y(q.p1));
  const right=ch.xOf(ch.idx(rows[0].t1))+8;
  const w=Math.min(156,(ch.pw-right-6)/groups.size-4),left=right+j++*(w+4);
  if(w<30||left>ch.pw)continue;
  x.save();x.font='bold 11px system-ui';x.textAlign='left';
  for(const [end,col] of [[last,'#20d4a1'],[stop,'#ff5469']]){
   x.globalAlpha=.24;x.fillStyle=col;x.fillRect(left,entry,w,end-entry);
   x.globalAlpha=.9;x.strokeStyle=col;x.strokeRect(left,entry,w,end-entry);
  }
  x.globalAlpha=1;
  rows.forEach((r,i)=>{
   const y=ch.y(r.p1);x.fillStyle=i===0?'#fff':i===1?'#ff8794':'#62ffcd';
   x.fillRect(left,y,w,1);
   x.fillText((i===0?name+' entry':['','SL','TP1','TP2'][i])+' '+r.p1.toFixed(ch.dg),left+3,y-6,w-6);
  });
  x.restore();ch.boxCount++;
 }
}
