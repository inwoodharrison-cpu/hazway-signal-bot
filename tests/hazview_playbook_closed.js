// Shared chart/Coach adapter: no forming candle, no replay lookahead, no stale entry.
const assert=require('node:assert/strict'),P=require('../quant/playbook.js');
const now=1800000000,tf=5,n=85,d={t:[],o:[],h:[],l:[],c:[],v:[],complete:[]};
for(let i=0;i<n;i++){const t=now-(n-i)*300,p=3500+Math.sin(i/3)*2+i*.04;d.t.push(t);d.o.push(p-.1);d.h.push(p+.5);d.l.push(p-.5);d.c.push(p);d.v.push(100);d.complete.push(true)}
const next={...d,t:[...d.t,now],o:[...d.o,4000],h:[...d.h,4100],l:[...d.l,3900],c:[...d.c,4050],v:[...d.v,10000],complete:[...d.complete,false]};
const opts={mode:'scalp',sym:'XAUUSD',dg:2,now};
const a=P.observe(d,tf,opts),b=P.observe(next,tf,opts);
assert.deepEqual(b,a);assert.equal(a.observedThrough,now);
const through=d.t[69]+300,r=P.observe(next,tf,{...opts,replay:true,through,zones:[{color:'orange',side:1,born:now,top:3500,bottom:3400}],zoneCheckedAt:now});
const truncated=Object.fromEntries(Object.entries(d).map(([k,v])=>[k,v.slice(0,70)]));
assert.deepEqual(r,P.observe(truncated,tf,{...opts,replay:true,through}));
assert.equal(r.observedThrough,through);assert.equal(r.replay,true);
const s=P.observe(d,tf,{...opts,now:now+1000});assert.equal(s.state,'WAIT');assert.equal(s.plan,null);assert.match(s.headline,/stale/);
assert.equal(P.observe({...d,complete:undefined},tf,opts).state,'WAIT');
console.log('Scalp/swing shared adapter uses confirmed bars, bounded replay and refuses stale entry');
