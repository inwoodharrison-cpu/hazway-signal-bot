import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const html=fs.readFileSync('city_v8.html','utf8');
const a=html.indexOf('const engineAudio=(()=>{'),b=html.indexOf('const soundButton=',a);
assert(a>=0&&b>a);
class Param {constructor(){this.value=0}setTargetAtTime(v){this.value=v}setValueAtTime(v){this.value=v}exponentialRampToValueAtTime(v){this.value=v}}
class Node {
 constructor(){for(const key of ['gain','frequency','playbackRate','threshold','knee','ratio','attack','release'])this[key]=new Param()}
 connect(){}disconnect(){}start(){}stop(){}
}
let resumes=0,blocked=true;
class Audio {
 constructor(){this.state='suspended';this.currentTime=1;this.sampleRate=8000;this.destination=new Node()}
 createGain(){return new Node()}createDynamicsCompressor(){return new Node()}createBiquadFilter(){return new Node()}createOscillator(){return new Node()}createBufferSource(){return new Node()}
 createBuffer(channels,n){const data=new Float32Array(n);return {getChannelData:()=>data}}
 createAnalyser(){const n=new Node();n.getFloatTimeDomainData=a=>a.fill(.012);return n}
 async resume(){resumes++;if(blocked)throw Object.assign(new Error('blocked'),{name:'NotAllowedError'});this.state='running'}
}
const storage=new Map([['hazway-engine-volume','55']]);let stamp=1000;
const context=vm.createContext({window:{AudioContext:Audio},console,Math,Float32Array,atob,performance:{now:()=>stamp},localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)}});
const engine=vm.runInContext(html.slice(a,b)+'\nengineAudio',context);
assert.equal(engine.getVolume(),65);
assert.equal(engine.status().state,'not started');
engine.start();
await new Promise(r=>setImmediate(r));
assert.equal(engine.status().error,'NotAllowedError');
assert.equal(engine.status().samples,4);
blocked=false;engine.unlock();
await new Promise(r=>setImmediate(r));
assert.equal(engine.status().state,'running');
assert.equal(engine.status().error,'');
assert(engine.status().rms>.001);
engine.getContext().state='interrupted';stamp+=300;engine.unlock();
await new Promise(r=>setImmediate(r));
assert.equal(engine.status().state,'running');
assert(resumes>=3);
engine.setVolume(0);assert.equal(engine.status().volume,0);
engine.toggle();assert.equal(engine.status().enabled,false);
engine.enable();assert.equal(engine.status().enabled,true);
engine.setVolume(65);engine.stop();assert.equal(engine.status().active,false);assert.equal(engine.status().rms,0);
console.log('BMW engine Web Audio control tests passed (mock audio graph, not physical speakers).');
