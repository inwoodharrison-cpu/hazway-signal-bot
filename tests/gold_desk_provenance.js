/* Run actual Gold desk render/expiry functions with DOM doubles, no network. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const text=fs.readFileSync('desk.html','utf8');
function section(start,end){const a=text.indexOf(start),b=text.indexOf(end,a);assert(a>=0&&b>a);return text.slice(a,b)}
const sim=section('function simApply(s){','document.getElementById(\'mtfResearchBtn\')');
const direct=section('function renderDirect(s){','async function poll(){');
const pnl=section('const gbp=v=>','function drawEq(){');
const nodes={};
const get=id=>nodes[id]??=( {textContent:'',innerHTML:'',style:{}} );
const env={Date:{now:()=>20000},SIM:{p:2000,t0:0},simScript:()=>[[],[]],simB:get('simB'),simBan:get('simBan'),
 document:{getElementById:get},window:{HazwayMTF:{paint(){},candidate(){return 'advisory'}}},
 esc:v=>String(v??'—'),drawEq(){}};
for(const id of ['pBig','pSub','pToday','pWeek','pDD','pR','pCalls','pWin','pOpen','pBest','pRun'])env[id]=get(id)
vm.createContext(env);vm.runInContext(sim+direct+pnl,env);
const real={signals:[{id:123}]};
assert.strictEqual(env.simApply(real),real);assert.equal(env.SIM,null);assert.equal(env.simBan.style.display,'none');
env.renderDirect({strategy_direct:{enabled:true,prices_private:true,recent:[{signal:{strat:'Gold',tf:5,side:'BUY'},mandatory:{verified:true,policy_path:'strategy_specific_as_tested'},state:'held'}]}});
assert.match(nodes.directBody.innerHTML,/Exact candidate levels private/);assert.match(nodes.directBody.innerHTML,/strategy_specific_as_tested/);
assert(!nodes.directBody.innerHTML.includes('Independent safety: Not cleared'));
env.renderPnl({});assert.equal(nodes.pBig.textContent,'—');
env.renderPnl({record:{closed:4,calls:5,win_rate:.5,open:1,modeled_result_audit:{classifiable:1,current_closed:2,modeled_net_R:null,legacy_closed:2}},paper:{balance:10100,pnl:100,pct:1,today:20,week:30,max_dd_pct:1,trades:[]}});
assert.match(nodes.pSub.textContent,/Current stored-plan audit: 1\/2 classifiable, R unavailable, 2 legacy excluded/);
console.log('Gold desk: actual simulation expires to real snapshot; protected details, policy path, unknown account and current cohort display passed');
