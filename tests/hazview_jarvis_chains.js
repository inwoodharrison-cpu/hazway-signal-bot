const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync('quant/jarvis.js','utf8'),c={sym:'XAUUSD',tf:15},actions=[],d={t:[1,2,3],c:[2350,2351,2352]},MK={XAUUSD:{name:'Gold',dg:2}};
let translations=0,answers=[];
const basic=(p,dry)=>{if(!/^(?:clear chart|remove my indicator|remove RSI|add RSI)$/i.test(p))return false;if(!dry)actions.push(p);return true};
const w={TVBasic:basic};
const j=new Function('localStorage','setInterval','window','location','fetch','cell','series','Rep','MK','Draw','TV','setSym','tfName',src+';return Jarvis')(
 {getItem:()=>null},()=>{},w,{hostname:'example.com'},async()=>{translations++;return {ok:true,json:async()=>({ok:true,commands:answers})}},()=>c,async()=>d,{on:false},MK,{add:(sym,kind,pts)=>actions.push(kind+':'+pts.map(p=>p.p).join(','))},{ui:{goTf:async tf=>{c.tf=tf;actions.push('tf:'+tf)}}},async sym=>{c.sym=sym;actions.push(sym)},String);
(async()=>{
 assert.deepEqual(j.splitCommands('right switch to gold and then go to the five minute then draw support and resistance and add RSI'),['switch to gold','go to the five minute','draw support and resistance','add RSI']);
 assert.deepEqual(j.splitCommands('draw a zone 2,350 and 2,360 called entry, then show long and short'),['draw a zone 2,350 and 2,360 called entry','show long and short']);
 assert.deepEqual(j.splitCommands('show supply and demand'),['show supply and demand']);
 assert.deepEqual(j.splitCommands('show next level'),['show next level']);
 assert.equal(j.classifyClause('remove my indicator').type,'basic');
 let p=await j.planCompound('right clear chart, switch to gold then go to five minute and draw a line at 2350 then show long and short',{fast:t=>t==='show long and short'});
 assert.equal(translations,0);assert.deepEqual(actions,[]);assert.equal(p.plans.length,5);
 await j.executeCompound(p,{runFast:async t=>{actions.push(t);return t}});
 assert.deepEqual(actions,['clear chart','XAUUSD','tf:5','hline:2350','show long and short']);
 const n=actions.length;answers=[];p=await j.planCompound('draw line at 2350 then fry eggs');
 assert.ok(p.error);await assert.rejects(j.executeCompound(p));assert.equal(actions.length,n);
 p=await j.planCompound('draw fib then buy gold');assert.ok(p.error);assert.equal(translations,1);
 answers=['remove my indicator','add RSI'];p=await j.planCompound('clear chart then take away my study then put oscillator up');
 assert.equal(translations,2);assert.equal(p.error,undefined);
 await j.executeCompound(p);assert.deepEqual(actions.slice(n),['clear chart','remove my indicator','add RSI']);
 answers=['remove RSI'];p=await j.planCompound('clear chart then take away my study then put oscillator up');
 assert.ok(p.error);assert.equal(translations,3);
 console.log('Ordered chain segmentation, all-clause validation, exact price and fast action dispatch, batch translation PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
