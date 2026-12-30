// Real persistent microphone lifecycle with an isolated synthetic AudioContext.
const assert = require('node:assert/strict'), Mic = require('../quant/callmic.js');
(async()=>{
  const tracks=[], contexts=[], events=[];
  let releaseOld;
  class Context {
    constructor(){this.state='running';this.sampleRate=48000;this.destination={};contexts.push(this)}
    async resume(){
      if(this.state==='suspended'&&this.defer)await new Promise(r=>releaseOld=r);
      this.state='running';
    }
    createMediaStreamSource(){return{connect(){},disconnect(){}}}
    createScriptProcessor(){return{connect(){},disconnect(){}}}
    createGain(){return{gain:{value:1},connect(){},disconnect(){}}}
    async close(){this.state='closed'}
  }
  const env={AudioContext:Context,navigator:{mediaDevices:{async getUserMedia(){
    const track={enabled:true,readyState:'live',addEventListener(){},stop(){this.readyState='ended'}};
    tracks.push(track);return{getTracks:()=>[track],getAudioTracks:()=>[track]};
  }}}};
  const c=Mic.create(env);c.onState(s=>events.push(s.state));
  await c.startCall();c.pause();contexts[0].defer=true;contexts[0].state='suspended';
  const oldResume=c.resume();
  assert.ok(releaseOld,'old resume must genuinely be waiting');
  await c.stop();await c.startCall();c.pause();
  assert.equal(tracks[1].enabled,false);
  const before=events.slice();
  releaseOld();
  assert.equal(await oldResume,false,'a previous call cannot resume a newer call');
  assert.equal(tracks[1].enabled,false,'stale resume must not turn a paused new microphone back on');
  assert.deepEqual(events,before,'stale resume must not emit a listening state');
  assert.equal(await c.resume(),true);
  assert.equal(tracks[1].enabled,true);
  // Hiding a page can explicitly pause while an AudioContext is resuming.
  // That pending promise must not turn on the same mic after the pause.
  contexts[1].defer=true;contexts[1].state='suspended';
  const pending=c.resume();
  c.pause();
  releaseOld();
  assert.equal(await pending,false);
  assert.equal(tracks[1].enabled,false);
  assert.equal(await c.resume(),true);
  await c.stop();
  console.log('Persistent call generation isolation PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
