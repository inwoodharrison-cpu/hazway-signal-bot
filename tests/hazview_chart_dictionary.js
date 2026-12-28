const assert=require('node:assert/strict'),fs=require('node:fs');
const code=fs.readFileSync('quant/marks.js','utf8');
const M=new Function(code+';return Marks')();
const d={t:[],o:[],h:[],l:[],c:[],complete:[]};
for(let i=0;i<100;i++){d.t.push(i*60);d.o.push(100+Math.sin(i)*.1);d.c.push(100+Math.cos(i)*.1);d.h.push(101+Math.sin(i)*.1);d.l.push(99-Math.sin(i)*.1);d.complete.push(i<99)}
// Gap opens and then closes through the opposite edge. It is not an IFVG
// until that later candle is closed, and the opposite edge isn't broken.
Object.assign(d.h,{38:101,39:103.6,40:104,41:104,42:103.9,43:104,44:103.8,45:101.4});
Object.assign(d.l,{38:99.5,39:100.8,40:103,41:103.1,42:103,43:103.1,44:101,45:99.7});
Object.assign(d.c,{38:100,39:103,40:103.5,41:103.6,42:103.4,43:103.5,44:102,45:100});
const atr=M.atrSeries(d),before=M.inverseFvg(d,44,atr),after=M.inverseFvg(d,98,atr);
assert.ok(!before.some(x=>x.i===38&&x.born===45));
assert.ok(after.some(x=>x.i===38&&x.born===45&&x.side===-1),after);
// Real confirmed swing and a later wick through followed by close back below.
d.h[70]=106;d.c[70]=102;d.h[80]=107;d.c[80]=103;
assert.ok(M.sweeps(d,98).some(x=>x.i===70&&x.born===80&&x.side===-1));
assert.equal(M.confirmedEnd(d),98);d.complete[98]=false;assert.equal(M.confirmedEnd(d),97);
console.log('PASS glossary algorithms use confirmed gaps, inverse flips and liquidity sweeps without lookahead');
