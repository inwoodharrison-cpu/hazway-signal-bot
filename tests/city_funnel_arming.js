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

// #317 safe aggregate projection; only the actual Performance renderer runs.
const x={...f,
 detector_observation_coverage:{known_cycles:7,unknown_cycles:33,latest:{at:1798617000,counts:{raw:1,expired:1,eligible:0,entry:98765.4321}}},
 london_midpoint_input_coverage:{known_cycles:7,unknown_cycles:33,latest:{at:1798617000,state:'aligned_inputs_available',
   coverage:{state:'aligned_inputs_available',range_expected_m15:28,range_aligned_m15:28,london_due_m15:3,london_contiguous_m15:3,
      first_possible_confirmation_at:1798614900,entry:98765.4321}}}};
got=render(x);
const value=label=>got.lines.find(row=>row[0]===label)?.[1];
assert.equal(value('Detector receipts known / unknown'),'7 / 33');
assert.equal(value('Latest raw / expired outputs'),'1 / 1');
assert.equal(value('Latest fresh detector outputs'),0);
assert.match(value('Latest London midpoint inputs'),/^Due inputs aligned · /);
assert.equal(value('Asia M15 aligned / expected'),'28 / 28');
assert.equal(value('London M15 contiguous / due'),'3 / 3');
assert(got.notes.some(n=>n.includes('not missed trades or orders')));
assert(got.notes.some(n=>n.includes('does not establish a setup or eligibility')));
assert(!JSON.stringify(got).includes('98765.4321'));
got=render({...x,london_midpoint_input_coverage:{latest:{at:1798617000,coverage:{...x.london_midpoint_input_coverage.latest.coverage,
  state:'london_prefix_input_incomplete',london_contiguous_m15:1}}}});
assert.match(value('Latest London midpoint inputs'),/^London inputs incomplete/);
assert.equal(value('London M15 contiguous / due'),'1 / 3');
got=render({...x,detector_observation_coverage:{known_cycles:0,unknown_cycles:40,latest:{counts:null}},
  london_midpoint_input_coverage:{latest:{state:'unavailable',coverage:null}}});
assert.equal(value('Latest raw / expired outputs'),null);
assert.equal(value('Latest fresh detector outputs'),null);
assert(got.notes.some(n=>n.includes('coverage unavailable for the latest applicable or older')));
assert(!got.lines.some(row=>row[0]==='Asia M15 aligned / expected'));
got=render({...x,london_midpoint_input_coverage:{latest:{coverage:{state:'__proto__',range_aligned_m15:98765.4321}}}});
assert(!JSON.stringify(got).includes('98765.4321'));
console.log('City Performance renders safe timestamp and detector counts, incomplete inputs and unknown legacy');
