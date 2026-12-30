// Test the actual persistent audio service with an isolated synthetic mic.
const assert=require('node:assert/strict'), M=require('../quant/callmic.js');
(async()=>{
 let getMic=0,stopped=0,uploads=0,proc,resolveLast,hold=false,failOnce=false,events=[],heard=[];
 const track={readyState:'live',enabled:true,stop(){stopped++;this.readyState='ended'},addEventListener(){}};
 const stream={getTracks:()=>[track],getAudioTracks:()=>[track]};
 class Context{
   constructor(){this.state='running';this.sampleRate=48000;this.destination={}}
   async resume(){this.state='running'}
   createMediaStreamSource(){return{connect(){},disconnect(){}}}
   createScriptProcessor(){return proc={connect(){},disconnect(){}}}
   createGain(){return{gain:{value:1},connect(){},disconnect(){}}}
   async close(){this.state='closed'}
 }
 const env={navigator:{mediaDevices:{async getUserMedia(){getMic++;return stream}}},AudioContext:Context,
   fetch:async(url,o)=>{
     assert.equal(url,'/api/scanner/ask/voice');assert.equal(o.headers['Content-Type'],'audio/wav');
     const v=new DataView(o.body);assert.equal(v.getUint32(24,true),16000);assert.equal(v.getUint32(0,false),0x52494646);
     assert.ok(o.body.byteLength<1500000);uploads++;
     if(failOnce){failOnce=false;throw Error("temporary network failure")}
     if(hold)await new Promise(r=>resolveLast=r);
     return {ok:true,json:async()=>({ok:true,text:'utterance '+uploads})};
   }};
 const C=M.create(env);C.onFinal(v=>heard.push(v.text));C.onState(v=>events.push(v.state));
 const sample=(amp,n)=>{for(let i=0;i<n;i++)proc.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(2048).fill(amp)}})};
 const settle=()=>new Promise(r=>setImmediate(r));
 await C.startCall();assert.equal(getMic,1);assert.equal(track.enabled,true);
 sample(0,30);assert.equal(uploads,0);
 sample(.07,15);sample(0,25);await settle();assert.equal(uploads,1);assert.deepEqual(heard,['utterance 1']);assert.equal(track.enabled,true);C.pause();assert.equal(track.enabled,false);
 // While Jarvis is answering, the live track is held but disabled.
 sample(.12,30);sample(0,30);await settle();assert.equal(uploads,1);
 await C.resume();assert.equal(getMic,1);assert.equal(track.enabled,true);
 sample(.07,15);sample(0,25);await settle();assert.equal(uploads,2);assert.deepEqual(heard,['utterance 1','utterance 2']);
 await C.resume();assert.equal(getMic,1);hold=true;sample(.07,15);sample(0,25);sample(.07,15);sample(0,25);await settle();
 assert.equal(uploads,3);hold=false;resolveLast();await settle();assert.equal(uploads,4);assert.deepEqual(heard,['utterance 1','utterance 2','utterance 3','utterance 4']);
 // A transient transport failure retries the exact recorded utterance, once.
 failOnce=true;sample(.07,15);sample(0,25);await new Promise(r=>setTimeout(r,450));
 assert.equal(uploads,6);assert.deepEqual(heard,['utterance 1','utterance 2','utterance 3','utterance 4','utterance 6']);assert.ok(events.includes('recovering'));
 // Leaving the tab cancels the current clip and queued clips; a late result
 // cannot execute after the mic has been paused, even if the server completed.
 hold=true;sample(.07,15);sample(0,25);sample(.07,15);sample(0,25);await settle();
 assert.equal(uploads,7);assert.equal(C.hasPending(),true);
 C.pause();hold=false;resolveLast();await settle();assert.equal(heard.length,5);assert.equal(C.hasPending(),false);
 await C.resume();sample(.07,15);sample(0,25);await settle();assert.equal(uploads,8);assert.equal(heard.length,6);
 hold=true;sample(.07,15);sample(0,25);await settle();assert.equal(uploads,9);await C.stop();resolveLast();await settle();assert.equal(stopped,1);assert.equal(heard.length,6);
 assert.ok(events.filter(x=>x==='listening').length>=2);
 console.log('Persistent mic: one permission, multi-turn voice clips, no self-recording, hang-up cancels, WAV 16k PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

// CI's existing persistent-call suite also guards async resume generation races.
require('./hazview_call_epoch.js');
