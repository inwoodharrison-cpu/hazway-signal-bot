const assert=require('node:assert/strict'),C=require('../quant/coach-core.js');
const d={equity:1000,riskPct:1,min:.01,step:.01,max:'',stopMode:'pips',distance:100,pipSize:.1,spread:.3,slippage:0,commission:0,method:'contract',contract:100,fx:.8};
const close=(a,b)=>assert(Math.abs(a-b)<1e-8,[a,b]);
let p=C.lotSize(d);assert(p.ok);assert.equal(p.lots,.01);close(p.budget,10);close(p.risk,8.24);close(p.riskPct,.824);
p=C.lotSize({...d,equity:50});assert(p.ok);assert(p.belowMinimum);assert.equal(p.lots,0);close(p.minRisk,8.24);close(p.minRiskPct,16.48);
assert.equal(C.lotSize({...d,distance:1000,pipSize:.01}).lots,.01);
assert.equal(C.lotSize({...d,stopMode:'price',distance:10}).lots,.01);
assert.equal(C.lotSize({...d,stopMode:'prices',entry:2750,stop:2760}).lots,.01);
const tick=C.lotSize({...d,method:'tick',tickSize:.01,tickLoss:.8,fx:''});close(tick.lossLot,824);assert.equal(tick.lots,.01);
const cent=C.lotSize({...d,equity:5000,fx:100,contract:1});assert.equal(cent.lots,.04);
assert.equal(C.lotSize({...d,equity:5000,min:.03,step:.02}).lots,.05);
assert.equal(C.lotSize({...d,equity:5000,min:.03,step:.02,max:.04}).lots,.03);
assert.equal(C.lotSize({...d,equity:3000,spread:0,fx:1,commission:0}).lots,.03);
assert.equal(C.lotSize({...d,spread:0,slippage:2,commission:100}).lots,0);
for(const change of [{riskPct:0},{equity:''},{distance:0},{pipSize:0},{fx:''},{commission:-1},{min:0},{step:0},{max:.001},{stopMode:'prices',entry:100,stop:100},{method:'tick',tickLoss:0,tickSize:.01}])assert(!C.lotSize({...d,...change}).ok,JSON.stringify(change));
// Numerically safe across a variety of budgets and nontrivial lot increments.
for(const min of [.01,.03,.05])for(const step of [.01,.02,.05])for(let equity=10;equity<30000;equity+=171){
 const q=C.lotSize({...d,min,step,equity});assert(q.ok);assert(q.risk<=q.budget+1e-8);if(q.lots)assert(Math.abs((q.lots-min)/step-Math.round((q.lots-min)/step))<1e-6);
}
console.log('Lot sizing: gold pip conventions, GBP conversion, MT5 loss-tick mode, cent-account assumption, spread, commission, increment floor, risk bounds, minimum and optional maximum passed');
