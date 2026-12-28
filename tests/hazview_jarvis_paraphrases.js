const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync('quant/jarvis.js','utf8');
const c={sym:'XAUUSD',tf:15},marks=[],d={t:[1,2,3],c:[2350,2351,2352]};
const MK={XAUUSD:{name:'Gold',dg:2},NAS100:{name:'Nasdaq',dg:2}};
const Jarvis=new Function('localStorage','setInterval','cell','series','Rep','MK','Draw','TV','setSym','tfName',src+';return Jarvis')(
 {getItem:()=>null},()=>{},()=>c,async()=>d,{on:false},MK,{add:(sym,kind,pts,opt)=>marks.push({sym,kind,pts,opt})},{ui:{goTf:async tf=>{c.tf=tf}}},async sym=>{c.sym=sym},String);
const parse=p=>Jarvis.parse(p);
(async()=>{
 assert.deepEqual(parse('could you please take me to gold on the five-minute chart'),[{do:'market',sym:'XAUUSD'},{do:'tf',tf:5}]);
 assert.deepEqual(parse('pull up gold on the fifteen minutes'),[{do:'market',sym:'XAUUSD'},{do:'tf',tf:15}]);
 assert.deepEqual(parse('bring me to nasdaq'),[{do:'market',sym:'NAS100'}]);
 assert.equal(parse('map out support and resistance on gold').at(-1).kinds[0],'sr');
 assert.deepEqual(parse('outline fair-value gaps across all timeframes').at(-1).tfs,[5,15,60,240,1440]);
 assert.equal(parse('draw me a fibonacci retracement')[0].kinds[0],'fib');
 assert.equal(parse('highlight demand zones on the four hour chart').at(-1).side,1);
 assert.equal(parse('switch to X A U U S D five minute')[0].sym,'XAUUSD');
 for(const q of ['how do I draw a line at 2350?',"don't draw a line at 2350",'could you tell me what gold means','buy gold','place a market order at 2350','draw fib then buy gold','draw fib and place a live order','why are supply zones at this price?','please remove the last drawing']){
  assert.equal(parse(q),null,q);if(q!=='please remove the last drawing')assert.equal(Jarvis.actionAllowed(q),false,q)
 }
 await Jarvis.perform(parse('take me to gold on five-minute chart'));assert.equal(c.tf,5);assert.equal(c.sym,'XAUUSD');
 assert.equal(Jarvis.speechText('see you in trial'),'see you in trial'); // acoustic second decode must recover it, never force a clear
 assert.equal(Jarvis.speechText('put the R S eye on'),'add RSI');
 assert.equal(Jarvis.speechText('take my study off the graph'),'remove my indicator');
 assert.equal(Jarvis.speechText('get rid of everything except the candles'),'clear the chart');
 assert.equal(Jarvis.speechText('draw a fibber nachi'),'draw a Fibonacci');
 assert.equal(Jarvis.speechText('draw a line at 2350.25'),'draw a line at 2350.25');
 assert.equal(Jarvis.speechText('do not clear the chart'),'do not clear the chart');
 const line=await Jarvis.perform(parse('sketch a horizontal line at 2350'));
 assert.equal(line.head,'Drawn');assert.equal(marks[0].kind,'hline');assert.equal(marks[0].pts[0].p,2350);
 const zone=await Jarvis.perform(parse('outline a zone 2350 to 2360 called entry area'));
 assert.equal(zone.head,'Drawn');assert.equal(marks[1].kind,'rect');assert.deepEqual(marks[1].pts.map(p=>p.p),[2360,2350]);
 console.log('Jarvis paraphrase parsing, safety fences, navigation and exact drawing dispatch passed');
})().catch(e=>{console.error(e);process.exitCode=1});
