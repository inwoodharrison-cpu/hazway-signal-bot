/* Closed-only, direction and exact path arithmetic for the optional indicator. */
const assert = require('node:assert/strict'), fs = require('node:fs'), HQ = require('../quant/engine');
const m = { exports: {} }; new Function('module', fs.readFileSync('quant/indicators.js', 'utf8') + '\nmodule.exports=INDICATORS;')(m);
const item=m.exports.find(x=>x.id==='b-efficiency');
assert.ok(item);
const run=(v,tf,confirmed=v.map(()=>true))=>{
  const d={t:v.map((_,i)=>1704067200+i*tf*60),o:v,h:v,l:v,c:v};
  const r=HQ.run(item.code,d,tf,{sym:'XAUUSD',confirmed});
  assert.equal(r.meta.overlay,false);
  assert.deepEqual(r.warns,[]);
  assert.equal(r.alerts.length,0);
  return r.plots[0].data;
};
for(const tf of [1,5,15,60,240,1440]){
  const up=Array.from({length:50},(_,i)=>100+i), down=up.map(x=>300-x);
  assert.ok(run(up,tf).slice(0,20).every(Number.isNaN));
  assert.ok(run(up,tf).slice(20).every(x=>x===100));
  assert.ok(run(down,tf).slice(20).every(x=>x===-100));
  assert.ok(run(up.map(()=>100),tf).slice(20).every(x=>x===0));
  assert.ok(run(up.map((_,i)=>100+i%2),tf).slice(20).every(x=>x===0));
  const v=up.map((x,i)=>x+(i%3===0?4:0)), res=run(v,tf);
  for(let i=20;i<v.length;i++){
    const path=v.slice(i-19,i+1).reduce((s,x,j)=>s+Math.abs(x-v[i-20+j]),0);
    assert.ok(Math.abs(res[i]-100*(v[i]-v[i-20])/path)<1e-9);
  }
  assert.deepEqual(run([...v,500],tf).slice(0,v.length),res);
  const flags=v.map((_,i)=>i!==v.length-1);
  const incomplete=run(v,tf,flags), mutated=run([...v.slice(0,-1),999],tf,flags);
  assert.deepEqual(incomplete,mutated);
  assert.ok(Number.isNaN(incomplete.at(-1)));
  assert.deepEqual(incomplete.slice(0,-1),res.slice(0,-1));
  const gapFlags=v.map((_,i)=>i!==25);
  const gap=run(v,tf,gapFlags);
  assert.ok(gap.slice(25,46).every(Number.isNaN));
  assert.equal(gap[46],res[46]);
}
console.log('Directional price efficiency PASS (six timeframes, exact path, no unfinished data, causal prefix)');
