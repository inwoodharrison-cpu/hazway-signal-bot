const assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
 const src=fs.readFileSync('quant/local.js','utf8');
 let audio=[],spoken=[],calls=[],fail=false,hold=false;
 class Audio {
  constructor(url){this.url=url;audio.push(this)}
  play(){this.played=true;if(!hold)setImmediate(()=>this.onended?.());return Promise.resolve()}
  pause(){this.paused=true}
 }
 const synth={getVoices:()=>[],cancel(){},speak(u){spoken.push(u.text);setImmediate(()=>u.onend?.())}};
 class Utterance{constructor(text){this.text=text}}
 const w={speechSynthesis:synth},storage={hqVoiceV3:'neural'};
 const fetch=async(url,o)=>{calls.push({url,body:JSON.parse(o.body),signal:o.signal});if(fail)throw Error('network');return new Response(new Blob(['test'],{type:'audio/mpeg'}),{headers:{'Content-Type':'audio/mpeg'}})};
 new Function('window','Audio','localStorage','speechSynthesis','SpeechSynthesisUtterance','fetch',src)(w,Audio,storage,synth,Utterance,fetch);
 const T=w.hazLocal.use('tts');
 await T.speak('A real answer.');assert.equal(calls[0].url,'/api/scanner/jarvis/tts');assert.equal(calls[0].body.text,'A real answer.');assert.equal(audio.length,1);assert.equal(audio[0].played,true);assert.equal(spoken.length,0);
 fail=true;await T.speak('Fallback still speaks the actual answer.');assert.deepEqual(spoken,['Fallback still speaks the actual answer.']);
 fail=false;hold=true;const pending=T.speak('Interrupt this response.');for(let i=0;i<100&&audio.length<2;i++)await new Promise(r=>setTimeout(r,5));assert.equal(audio.length,2);await T.stop();await pending;assert.equal(audio[1].paused,true);assert.equal(spoken.length,1);
 storage.hqVoiceV3='off';await T.speak('No playback');assert.equal(calls.length,3);
 console.log('PASS online neural voice uses actual response audio, device fallback speaks actual words, interruption cancels playback, silent mode');
})().catch(e=>{console.error(e);process.exitCode=1});
