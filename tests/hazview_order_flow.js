const assert=require('assert'), OF=require('../quant/orderflow.js'), T=OF._t, S=OF.state;
const at=1800000000000;
const trade=(id=1,t=at,extra={})=>({stream:'xauusdt@aggTrade',data:{e:'aggTrade',s:'XAUUSDT',a:id,T:t,p:'2700.25',q:'2.5',m:false,...extra}});
const book=(id=1,t=at,extra={})=>({stream:'xauusdt@bookTicker',data:{e:'bookTicker',s:'XAUUSDT',u:id,T:t,b:'2700.20',a:'2700.30',B:'1',A:'2',...extra}});
assert.deepStrictEqual(T.parseTrade(trade(),at),{id:1,t:at,p:2700.25,q:2.5,buy:true});
for(const m of [trade(1,at,{s:'BTCUSDT'}),trade(1,at,{e:'trade'}),trade(1,at,{m:'false'}),trade(1,at,{q:'0'}),
  trade(1,at,{p:true}),trade(1,at,{p:'Infinity'}),trade(1,at,{st:2}),trade(1,at-15001),trade(1,at+2001),trade('1'),
  {...trade(),stream:'xauusdt@trade'}])assert.strictEqual(T.parseTrade(m,at),null);
assert(T.parseBook(book(),at));
for(const m of [book(1,at,{s:'BTCUSDT'}),book(1,at,{a:'2699'}),book(1,at,{B:'bad'}),book(1,at-15001),
  book('1'),{...book(),stream:'other'}])assert.strictEqual(T.parseBook(m,at),null);
assert(!T.coverage(at).trade);
assert(T.accept('trade',T.parseTrade(trade(),at),at));
assert(T.coverage(at).trade&&!T.coverage(at).book);
assert(!T.accept('trade',T.parseTrade(trade(),at+1),at+1));
assert.strictEqual(S.trades.length,1);
assert(T.accept('trade',T.parseTrade(trade(2,at+1000,{m:true}),at+1000),at+1000));
assert.strictEqual(T.coverage(at+1000).tradeSeconds,1);
assert(T.accept('trade',T.parseTrade(trade(4,at+2000),at+2000),at+2000));
assert.strictEqual(T.coverage(at+2000).tradeSeconds,0);
assert(S.feeds.trade.gaps>0&&S.trades.length===3);
assert(!T.accept('trade',T.parseTrade(trade(4,at+2000,{q:'7'}),at+2001),at+2001));
assert(!T.coverage(at+2001).trade);
assert(!T.accept('trade',T.parseTrade(trade(5,at+1000),at+2002),at+2002));
assert(T.accept('trade',T.parseTrade(trade(6,at+3000),at+3000),at+3000));
assert(T.accept('book',T.parseBook(book(1,at+3000),at+3000),at+3000));
assert(T.coverage(at+3000).book&&T.coverage(at+3000).trade);
T.refreshFreshness(at+18001);
assert(!T.coverage(at+18001).trade&&!T.coverage(at+18001).book);
assert(T.browserStatus(at+18001).includes('stale'));
const depth={lastUpdateId:1,T:at,E:at,bids:[['2700','2'],['2699','3']],asks:[['2701','4'],['2702','5']]};
assert(T.parseDepth(depth,at));
for(const d of [{...depth,T:at-15001},{...depth,bids:[['2702','2']]},{...depth,bids:[['2699','1'],['2700','1']]},
  {...depth,asks:[['2701','-1']]},{...depth,lastUpdateId:'1'}])assert.strictEqual(T.parseDepth(d,at),null);
const server={version:'orderflow-status-aggregate-v1',venue_evidence:{recent:{receipt_checked_minutes:3,expected_completed_minutes:60,
  contiguous_verified_suffix_minutes:2,missing_minutes:56,conflict_minutes:1}},prospective:{counts:{pending:1,frozen:2,unavailable:3,
  uninspected_cases:4,corrupt_cases:5,pending_past_deadline:1,orphan_observations:1}},private:'DO_NOT_DISPLAY'};
const text=T.formatServer(server);
assert(text.includes('3/60')&&text.includes('2 contiguous')&&text.includes('4 uninspected')&&text.includes('1 overdue')&&!text.includes('DO_NOT_DISPLAY'));
assert(T.formatServer({}).includes('unavailable'));
const proxy={...server,oanda_quote_activity_proxy:{state:'observed_contiguous_samples',quote_activity:{up_midpoint:4,down_midpoint:3,unchanged_midpoint:2}}};
assert(T.formatServer(proxy).includes('OANDA quote proxy: 4 up / 3 down / 2 unchanged (not executed volume)'));
assert(T.formatServer({...server,oanda_quote_activity_proxy:{state:'gap'}}).includes('OANDA quote proxy unavailable or gapped'));
console.log('PASS routed order-flow strict parsing, dedup/freshness/gap, depth and aggregate-status projection');
const t1=10000,mids=[],trades=[];
for(let t=t1-620;t<t1-30;t+=.25)mids.push([t,3600+Math.sin(t/7)*.4]);
for(let t=t1-620;t<t1-30;t+=4){trades.push({t,p:3600,q:1,buy:true});trades.push({t:t+1,p:3600,q:1,buy:false});}
const flat=[],rise=[],heavy=[];
for(let t=t1-30;t<=t1;t+=.25){flat.push([t,3600+(t%2)*.02]);rise.push([t,3600+(t-(t1-30))/10]);}
for(let t=t1-28;t<t1;t+=2)heavy.push({t,p:3600.3,q:4,buy:true});
assert.deepStrictEqual(OF.detect(t1,trades.concat(heavy),mids.concat(flat)).map(e=>e.side),['buy']);
assert.deepStrictEqual(OF.detect(t1,trades.concat(heavy),mids.concat(rise)),[]);
assert.deepStrictEqual(OF.detect(t1,trades,mids.concat(flat)),[]);
assert.deepStrictEqual(OF.detect(t1,trades.concat(heavy),mids.concat(flat),t1-60),[]);
console.log('PASS pressure/stall heuristic requires sufficient observed baseline');
