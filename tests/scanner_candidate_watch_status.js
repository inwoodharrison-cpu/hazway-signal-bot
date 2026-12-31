/* Run actual scanner status functions without browser or external network. */
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../scanner.html'),'utf8');
const ctx=vm.createContext({RP:false,SNAP:false,deskOffline:false,D:{ready:true,paused:false}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/candidatewatch.js'),'utf8'),ctx);
vm.runInContext(source.slice(source.indexOf('function candidateWatchStatus('),source.indexOf('function goldStrategyList(')),ctx);
const now=1800;
const g={count:2,watch_receipt:{available:2,checkpoint:1790,due:0,checked:0,errors:0},candidates:[{id:'a',tf:5,watch_eligible:true,last_check:null},{id:'b',tf:15,watch_eligible:true,last_check:null}]};
assert.equal(ctx.registryWatchStatus(g,now),'registered');
g.candidates[0].last_check={at:1500,detected:false};
assert.equal(ctx.candidateWatchStatus(g,g.candidates[0],now),'active');
assert.equal(ctx.candidateWatchStatus(g,g.candidates[1],now),'registered');
assert.equal(ctx.registryWatchStatus(g,now),'partial');
g.candidates[1].last_check={at:900,detected:false};
assert.equal(ctx.registryWatchStatus(g,now),'active');
g.candidates[0].last_check={at:1300};assert.equal(ctx.registryWatchStatus(g,now),'partial');
g.candidates[0].last_check={at:1900};assert.equal(ctx.registryWatchStatus(g,now),'partial');
g.watch_receipt.checkpoint=1500;assert.equal(ctx.registryWatchStatus(g,now),'registered');
ctx.D.paused=true;assert.equal(ctx.registryWatchStatus(g,now),'paused');
console.log('PASS: candidate activity requires fresh per-ID checks, not registration or idle receipt');

for (const f of ['scanner.html','desk.html','os.html','command.html']) { const page=fs.readFileSync(path.join(__dirname,'../'+f),'utf8'); assert.ok(page.includes('/scanner-file/candidatewatch.js')); assert.ok(page.includes('HazwayCandidateWatch')); }
const cw=ctx.HazwayCandidateWatch;
assert.equal(cw.forwardLabel({forward:{state:'recorded',target_pips:130,entered:4,resolved:2,tp1_hits:1,stressed_R:-.6625,resolved_utc_days:2}}),'Forward 130p: 2/4 resolved · TP1 1/4 · -0.66R stressed · 2 resolved days');
assert.equal(cw.forwardLabel({forward:{state:'recorded',target_pips:120,entered:0,observed:3}}),'Forward 120p: 0 entries · 3 observations');
assert.equal(cw.forwardLabel({}), 'Forward evidence awaiting recorded data');
