/* Test the same feed helpers used by the actual HazView chart, with synthetic
   OANDA REST/SSE observations only. No broker requests or orders. */
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require('node:path').join(__dirname,'../quant/tv.js'),'utf8');
const ctx=vm.createContext({});vm.runInContext(source.slice(0,source.indexOf('const TV = '))+';globalThis.Feed=HZFeed;',ctx);
const H=ctx.Feed;
const d=H.parse('time,open,high,low,close,volume\n0,100,102,99,101,12\n60,101,104,100,103,5\n',0), obs=new Map();
assert.equal(d.complete[0],true);assert.equal(d.complete[1],false);
assert.equal(H.mid(100,102),101);assert(Number.isNaN(H.mid(102,100)));
assert.equal(H.accept({price:103,at:62,source:'stream'},102,61,'stream'),false);
assert.equal(H.accept({price:103,at:62,source:'stream'},103,62,'stream'),false);
assert.equal(H.accept({price:103,at:62,source:'stream'},104,62,'stream'),true);
assert.equal(H.accept({price:103,at:62,source:'stream'},104,62,'sample'),false);
assert.equal(H.status({at:100,source:'stream'},110).live,true);
assert.equal(H.status({at:100,source:'sample'},110).text,'5s samples');
assert.equal(H.status({at:100,source:'stream'},120).live,false);
assert.equal(H.status({at:100,source:'stream'},110,true).live,false);
assert.equal(H.status(undefined,110).live,false);
H.observe(d,60,106,62,obs); H.observe(d,60,98,63,obs); H.observe(d,60,105,64,obs);
assert.equal(d.h.at(-1),106);assert.equal(d.l.at(-1),98);assert.equal(d.c.at(-1),105);
assert(H.reconcile(d,[[60,102,104,100,103,9,false]],obs).changed);
assert.equal(d.o.at(-1),102);assert.equal(d.v.at(-1),9);assert.equal(d.c.at(-1),105);
assert.equal(d.h.at(-1),106);assert.equal(d.l.at(-1),98);
assert(H.reconcile(d,[[60,102,107,98,105,11,false]],obs).changed); // volume-only correction also persists
assert(H.reconcile(d,[[60,102,105,100,104,12,true]],obs).completed);
assert.equal(d.c.at(-1),104);assert.equal(d.h.at(-1),105);assert.equal(d.l.at(-1),100);assert.equal(obs.size,0);
assert(!H.reconcile(d,[[60,102,104,100,103,9,false]],obs).changed);
assert(!H.observe(d,60,109,119,obs));assert.equal(d.c.at(-1),104);
assert(H.observe(d,240,109,241,obs));assert.deepEqual([...d.t],[0,60,240]); // no made-up missing candles
assert(H.reconcile(d,[[120,104,106,103,105,4,true],[180,105,108,104,107,6,true]],obs).inserted);
assert.deepEqual([...d.t],[0,60,120,180,240]);
assert.equal(d.complete.at(-1),false);

// UTC four-hour boundaries match the desk's OANDA-mid H1 aggregation even
// across NY daylight saving time. Weekly/monthly use calendar boundaries.
for(const iso of ['2026-01-05T04:00:00Z','2026-07-06T04:00:00Z']){
 const t=Date.parse(iso)/1000;assert.equal(H.bucket(t+3599,240,'4h'),t);
}
const june=Date.parse('2026-06-01T00:00:00Z')/1000;
assert.equal(H.bucket(june+3*86400,10080,'1W'),june);
assert.equal(H.bucket(june+29*86400,43200,'1M'),june);
assert.equal(H.end(june,43200,'1M'),Date.parse('2026-07-01T00:00:00Z')/1000);
const hourly=H.parse('time,open,high,low,close,volume\n'+Array.from({length:5},(_,i)=>[june+i*3600,100+i,103+i,99+i,101+i,10].join(',')).join('\n'),june+4*3600);
const h4=H.aggregate(hourly,240,'4h',60);
assert.deepEqual([...h4.t],[june,june+14400]);assert.deepEqual([...h4.o],[100,104]);
assert.deepEqual([...h4.c],[104,105]);assert.deepEqual([...h4.h],[106,107]);assert.deepEqual([...h4.l],[99,103]);
assert.deepEqual([...h4.v],[40,10]);assert.deepEqual([...h4.complete],[true,false]);
console.log('PASS: midpoint, out-of-order/duplicate detection, honest freshness, provisional/confirmed reconciliation, missing candle recovery, UTC H4/calendar buckets');

// Historical aggregate gaps are not completed candles. Preserve partial
// price visualization so forming charts do not disappear.
const m30=H.parse('time,open,high,low,close,volume\n900,100,102,99,101,1\n1800,101,103,100,102,2\n2700,102,104,101,103,2\n3600,103,105,102,104,2\n',3600);
assert.deepEqual([...H.aggregate(m30,30,'30m',15).complete],[false,true,false]);
const m20=H.parse('time,open,high,low,close,volume\n0,100,102,99,101,1\n600,101,103,100,102,2\n900,102,104,101,103,2\n1200,103,105,102,104,2\n1500,104,106,103,105,2\n1800,105,107,104,106,2\n2100,106,108,105,107,2\n',2100);
assert.deepEqual([...H.aggregate(m20,20,'20m',5).complete],[false,true]);
const m30forming=H.parse('time,open,high,low,close,volume\n0,100,102,99,101,1\n900,101,103,100,102,2\n',0);
assert.deepEqual([...H.aggregate(m30forming,30,'30m',15).complete],[false]);
console.log('PASS: missing aligned intraday constituents and forming bars remain unconfirmed');
