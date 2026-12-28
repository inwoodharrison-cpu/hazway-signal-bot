/* Regression cases for Pine higher-timeframe and confirmed-only live alert logic. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const HQ = require('../quant/engine.js');
const d = {t:[],o:[],h:[],l:[],c:[]};
for (let i=0;i<12;i++) {
  d.t.push(1704067200+i*60);
  for (const k of ['o','h','l','c']) d[k].push(100+i);
}
const run = (src,opt={}) => HQ.run('//@version=6\nindicator("test")\n'+src,d,1,{sym:'XAUUSD',...opt});
const values = r => r.plots[0].data.map(v=>Number.isNaN(v)?null:v);
for (const expr of ['close','close[0]','close[0.5]','close[1+0]','[close[1],high]','[close,high]']) {
  const lhs = expr[0]==='['?'[a,b]':'a';
  assert.throws(()=>run(`${lhs}=request.security(syminfo.tickerid,"5",${expr},lookahead=barmerge.lookahead_on)\nplot(a)`), /Unsafe request.security/);
}
assert.deepEqual(values(run('a=request.security(syminfo.tickerid,"5",close[1],lookahead=barmerge.lookahead_on)\nplot(a)')),
  [null,null,null,null,null,104,104,104,104,104,109,109]);
assert.deepEqual(values(run('[a,b]=request.security(syminfo.tickerid,"5",[close[1],high[1]],lookahead=barmerge.lookahead_on)\nplot(a)')),
  [null,null,null,null,null,104,104,104,104,104,109,109]);
assert.deepEqual(values(run('a=request.security(syminfo.tickerid,"5",close,gaps=barmerge.gaps_on)\nplot(a)')),
  [null,null,null,null,104,null,null,null,null,109,null,null]);
assert.deepEqual(values(run('a=request.security(syminfo.tickerid,"5",close[1],gaps=barmerge.gaps_on,lookahead=barmerge.lookahead_on)\nplot(a)')),
  [null,null,null,null,null,104,null,null,null,null,109,null]);
assert.deepEqual(values(run('a=request.security(syminfo.tickerid,"5",close)\nplot(a)')),
  [null,null,null,null,104,104,104,104,104,109,109,109]);
assert.throws(()=>run('a=request.security(syminfo.tickerid,"5",request.security("DXY","60",close))\nplot(a)'), /Nested request.security/);
const indirect = 'f()=>request.security("DXY","60",close)\na=request.security(syminfo.tickerid,"5",f())\nplot(a)';
assert.throws(()=>run(indirect), /Nested request.security/);
const cross = run('a=request.security("DXY","5",close)\nplot(a)');
assert.ok(values(cross).every(v=>v===null));
assert.ok(cross.warns.some(w=>w.includes('DXY data is not loaded')));
let r = run('plot(barstate.isconfirmed ? close : na)\nalertcondition(true,"test")');
assert.equal(values(r).at(-1),null);
assert.equal(r.alerts[0].hits.at(-1),10);
r = run('plot(barstate.isconfirmed ? close : na)\nalertcondition(true,"test")',{confirmed:d.t.map(()=>true)});
assert.equal(values(r).at(-1),111);
assert.equal(r.alerts[0].hits.at(-1),11);
let completion=d.t.map((_,i)=>i!==4&&i!==11);
assert.deepEqual(values(run('a=request.security(syminfo.tickerid,"5",close)\nplot(a)',{confirmed:completion})),
  [null,null,null,null,null,null,null,null,null,109,109,109]);

// Known user functions can safely return an explicit historical tuple, as
// in the shipped Hazway SDP Levels and V7. Reject uncertain return shapes.
const safe = 'f()=>\n    x=close\n    [x[1],high[1]]\n[a,b]=request.security(syminfo.tickerid,"5",f(),lookahead=barmerge.lookahead_on)\nplot(a)';
assert.deepEqual(values(run(safe)), [null,null,null,null,null,104,104,104,104,104,109,109]);
for (const body of ['[close[0],high[1]]','[close[1],high]','close > open ? close[1] : close[2]','close','ta.sma(close,3)']) {
  const tuple=body.startsWith('[');
  const script='f()=>'+body+'\n'+(tuple?'[a,b]':'a')+'=request.security(syminfo.tickerid,"5",f(),lookahead=barmerge.lookahead_on)\nplot(a)';
  assert.throws(()=>run(script),/Unsafe request.security/);
}
assert.throws(()=>run('f()=>close[1]\ng()=>f()\na=request.security(syminfo.tickerid,"5",g(),lookahead=barmerge.lookahead_on)\nplot(a)'),/Unsafe request.security/);
for (const tf of [1,5]) {
  // Deterministic oscillating/impulse OHLC: no private price history in tests.
  const bars={t:[],o:[],h:[],l:[],c:[]};
  for(let i=0;i<2000;i++){
    const o=2000+Math.sin(i/18)*20+Math.sin(i/7)*5+(i%120<30?i%120*2:60-(i%120-30)*2/3);
    const c=o+(i%11<5?3:-3);
    bars.t.push(1704067200+i*60*tf);bars.o.push(o);bars.c.push(c);
    bars.h.push(Math.max(o,c)+1);bars.l.push(Math.min(o,c)-1);
  }
  for (const file of ['sdp-levels.txt','sdp-v7.txt']) {
    const src=fs.readFileSync('quant/lib/'+file,'utf8');
    const out=HQ.run(src,bars,tf,{sym:'XAUUSD',confirmed:bars.t.map(()=>true)});
    assert.equal(out.meta.kind,'indicator',file+' '+tf);
    assert.ok(out.objs.some(o=>o.kind==='box'),file+' '+tf+' no zones');
    assert.ok(out.objs.some(o=>o.kind==='line'),file+' '+tf+' no levels');
    if(file==='sdp-v7.txt') assert.ok(out.plots.length>0);
  }
}
// Exercise the actual TV function in an isolated context, including reload.
const src=fs.readFileSync('quant/tv.js','utf8');
const fn=src.slice(src.indexOf('  function scriptAlerts('),src.indexOf('  function alertsDlg('));
const storage={hzScriptAlerts:['s1']},messages=[];
const context=()=>vm.createContext({
  Rep:{on:false},load:(k,d)=>storage[k]??d,keep:(k,v)=>storage[k]=v,ring:m=>messages.push(m),tfName:tf=>tf+'m'
});
const testCtx=context();vm.runInContext(fn,testCtx);
const result={sym:'XAUUSD',tf:1,T:[1,2,3],confirmed:[true,true,false],alerts:[
  {id:10,title:'same',message:'closed hit',hits:[1,2]},
  {id:11,title:'same',message:'forming only',hits:[2]},
  {id:12,title:'same',message:'second condition',hits:[1]}
]};
const s={id:'s1',name:'test',res:result};
const c={sym:'XAUUSD',tf:1,chart:{d:{t:[1,2,3],complete:[true,true,false]}}};
testCtx.scriptAlerts(s,c); assert.deepEqual(messages,['XAUUSD 1m: closed hit (test)','XAUUSD 1m: second condition (test)']);
testCtx.scriptAlerts(s,c); assert.equal(messages.length,2);
const reloaded=context();vm.runInContext(fn,reloaded);reloaded.scriptAlerts(s,c);assert.equal(messages.length,2);
reloaded.scriptAlerts(s,{...c,sym:'EURUSD'});assert.equal(messages.length,2);
reloaded.scriptAlerts({...s,res:{...result,sym:'EURUSD'}},{...c,sym:'EURUSD'});assert.equal(messages.length,4);
reloaded.scriptAlerts({...s,res:{...result,tf:5}},{...c,tf:5});assert.equal(messages.length,6);
reloaded.Rep.on=true;reloaded.scriptAlerts({...s,res:{...result,tf:15}},{...c,tf:15});assert.equal(messages.length,6);
console.log('Pine HTF and confirmed-only alert regression: PASS');

// SDP Plus confirmed level lifecycle
{
const src=fs.readFileSync(require('node:path').join(__dirname,'../quant/lib/sdp-levels.txt'),'utf8').replace(/hisTxt   = input.text_area\("[^"]+"/,'hisTxt   = input.text_area("2700"');
function sample(tail=[],confirmed=true,n=90){
 const values=Array(n).fill(2705).concat(tail), t=[],o=[],h=[],l=[],c=[];
 values.forEach((x,i)=>{const y=Array.isArray(x)?x[0]:x;t.push(1798502400+i*900);o.push(y);h.push(x[2]??y+0.4);l.push(x[1]??y-0.4);c.push(y)});
 const result=HQ.run(src,{t,o,h,l,c},15,{tick:.01,sym:'XAUUSD',confirmed:t.map((_,i)=>confirmed||i<t.length-1)});
 return result.objs.filter(z=>z.kind==='label'&&z.y===2700).map(z=>z.text)
}

assert.deepEqual(sample([2698]),[]);
assert.deepEqual(sample([2698],false),['S 2700.00  1/5']);
assert.deepEqual(sample([[2702,2698]]),['S 2700.00  2/5 SWEEP']);
assert.deepEqual(sample([2698,2697,[2698,2697,2700]]),['R 2700.00  2/5 FLIP']);
assert.deepEqual(sample([2700.2,2700.3,2700.2]),['S 2700.00  2/5']);
assert.deepEqual(sample(Array(6).fill([2700.2,2705]).flat()),['S 2700.00  5/5']);
}
