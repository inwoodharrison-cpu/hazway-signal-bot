const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('command.html','utf8');
const get=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const fixture=source.split('\n').find(l=>l.startsWith('const DEMO = '))+'\n';
assert(fixture.length<1000 && !fixture.includes('Dukascopy') && !fixture.includes('trade_called'));
const logic=get('const D = {','const snap =');
const chart=get('async function loadChart(fit)','function sizeChart()');
const el=()=>({textContent:'',style:{}});
function env(search){
  const els={};
  const ctx=vm.createContext({URLSearchParams,location:{search},AbortSignal,console,
    $:id=>els[id]||(els[id]=el()),onData:()=>{},drawChart:()=>{},hudDraw:()=>{},
    paintChart:()=>{},cv:{width:100,height:80,getContext:()=>({clearRect(){}})}});
  vm.runInContext(fixture+logic+'\nconst CH={tf:5,rp:null,data:null,cs:[],view:null,A:null};\n'+chart,ctx);
  return {ctx,els,run:s=>vm.runInContext(s,ctx)}
}
(async()=>{
  const {ctx,els,run}=env('');
  let available=false;
  ctx.fetch=async p=>{if(!available||p!=='/api/state')throw Error('offline');
    return {ok:true,text:async()=>JSON.stringify({agents:{scanner:{status:'ok'}},market:{open:true}})}};
  await run('poll()');
  assert.equal(run('connectionState'),'offline');assert.equal(run('demo'),false);
  assert.equal(run('D.state'),null);assert(!run('D.quote'));
  available=true;await run('poll()');assert.equal(run('connectionState'),'live');
  available=false;await run('poll()');assert.equal(run('connectionState'),'stale');
  available=true;await run('poll()');assert.equal(run('connectionState'),'live');
  await run('loadChart(true)');assert.equal(els.chfeed.textContent,'Chart unavailable');
  assert.equal(run('CH.cs.length'),0);assert.equal(els.chpx.textContent,'—');
  const v=env('?demo');v.ctx.fetch=()=>{throw Error('preview should not fetch')};
  await v.run('poll()');assert.equal(v.run('connectionState'),'preview');assert.equal(v.run('D.state.signals.length'),0);
  await v.run('loadChart(true)');assert.equal(v.els.chfeed.textContent,'Preview · no market data');
  console.log('PASS Command live/offline/recovery, explicit empty preview, no static price fallback');
})().catch(e=>{console.error(e);process.exitCode=1});
