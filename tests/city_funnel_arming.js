const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync('city_v8.html','utf8'),start=html.indexOf(" if(opsPage==='Performance')"),end=html.indexOf(" if(opsPage==='Agents')",start);
assert(start>=0&&end>start);
function render(fdata){
  const lines=[],notes=[];
  const ctx={opsPage:'Performance',live:{},opsData:k=>k==='funnel'?fdata:null,opsSection:t=>({title:t}),
    opsLine:(p,k,v)=>lines.push([k,v]),opsNode:(p,tag,t)=>notes.push(t),opsAge:x=>x==null?'Unavailable':String(x),opsNum:x=>x};
  vm.createContext(ctx);vm.runInContext('(function(){'+html.slice(start,end)+'})()',ctx);
  return {lines,notes};
}
const f={counts:{stored_cycles:40,valid_cycles:40,cycles_no_detected:40,versioned_cycles:12},versioned_stage_counts:{published:0,pending:0},
 arming_coverage:{latest_versioned:{session:'ASIA',age_s:20,armed:0,detected:0},unarmed_cycles:10,armed_no_detection:2,unarmed_detected:0}};
let got=render(f);
assert.deepStrictEqual(got.lines.find(x=>x[0]==='Latest recorded strategies armed'),['Latest recorded strategies armed',0]);
assert.deepStrictEqual(got.lines.find(x=>x[0]==='Armed cycles without detections'),['Armed cycles without detections',2]);
assert(got.notes.some(n=>n.startsWith('No strategies armed for that recorded session')));
got=render({...f,arming_coverage:null});
assert(got.notes.some(n=>n.includes('Arming evidence unavailable')));
assert(!got.notes.some(n=>n.startsWith('No strategies armed')));
console.log('City performance actual renderer separates unarmed, no detections and unknown arming');
