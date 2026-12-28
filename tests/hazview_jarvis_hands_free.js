// Synthetic browser Web Speech regression tests; no real mic or network.
const assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
 const local=fs.readFileSync('quant/local.js','utf8'),voice=fs.readFileSync('quant/voice.js','utf8'),jarvis=fs.readFileSync('quant/jarvis.js','utf8');
 for(const source of [local,voice,jarvis])new Function(source);
 let active,events=[],id=0,timers=new Map();
 class Recognition{constructor(){active=this}start(){this.onstart()}stop(){this.onend()}abort(){this.onend()}}
 class Audio{play(){return Promise.resolve()}pause(){}}
 const w={SpeechRecognition:Recognition},st={hqVoiceV3:'off'};
 const setT=(f,ms)=>{timers.set(++id,{f,ms});return id},clearT=i=>timers.delete(i);
 new Function('window','Audio','localStorage','setTimeout','clearTimeout',local)(w,Audio,st,setT,clearT);
 const d=w.hazLocal.use('dictation');d.onFinal(x=>events.push(x.text));
 const result=(text,isFinal)=>active.onresult({resultIndex:0,results:[Object.assign([{transcript:text}],{isFinal})]});
 await d.start();result('draw fib',false);active.onspeechend();active.onend();assert.deepEqual(events,['draw fib']);
 await d.start();result('cancelled',true);await d.stop();assert.deepEqual(events,['draw fib']);
 await d.start();result('draw trendline',true);active.onspeechend();assert.deepEqual(events,['draw fib','draw trendline']);timers.clear();
 let state={},sent=[],starts=0,speakDone;const nodes=new Map();
 const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',hidden:false,textContent:'',classList:{add(){},remove(){},contains(){return false},toggle(){}},blur(){},add(){}});return nodes.get(id)};
 const D={onPartial:f=>state.partial=f,onFinal:f=>state.final=f,onState:f=>state.state=f,async start(){starts++;state.state({state:'listening'})},async stop(){state.state({state:'idle',reason:'stopped'})}};
 const T={speak:()=>new Promise(r=>speakDone=r),async stop(){speakDone?.()}};
 const window={hazLocal:{use:k=>k==='tts'?T:D}},document={addEventListener(){}};
 const Jarvis={parse:t=>t==='draw trendline'?[{do:'mark'}]:null,async perform(s){sent.push(s[0].do);return {head:'Marked',lines:[]}}};
 const AI={busy:false,async send(t){sent.push(t);return {text:'Answer'}}},history={msgs:[]};
 const V=new Function('window','document','$','localStorage','cell','preload','innerWidth','view','Jarvis','AI','positionIntent','chartRequest','chat','uid','paintChat','saveChat','paintDock','setTimeout','clearTimeout','toast','submit','grow',voice+';return Voice')(window,document,$,{},()=>({tf:5}),()=>{},390,()=>{},Jarvis,AI,()=>[],()=>null,()=>history,()=>1,()=>{},()=>{},()=>{},setT,clearT,()=>{},()=>{},()=>{});
 await V.boot();await V.open();assert.equal(starts,1);state.partial({text:'why'});assert.equal(sent.length,0);
 state.final({text:'why is gold volatile'});state.final({text:'why is gold volatile'});await Promise.resolve();await Promise.resolve();
 assert.deepEqual(sent,['why is gold volatile']);assert.equal(starts,1);assert.ok(speakDone);
 speakDone();await Promise.resolve();await Promise.resolve();for(const [i,t] of [...timers])if(t.ms===350){timers.delete(i);t.f()}
 await Promise.resolve();assert.equal(starts,2);state.final({text:'draw trendline'});await Promise.resolve();await Promise.resolve();assert.deepEqual(sent,['why is gold volatile','mark']);
 // A natural-language request uses the same validated chart translation as typed Jarvis.
 await new Promise(r=>setImmediate(r));speakDone();await new Promise(r=>setImmediate(r));for(const [i,t] of [...timers])if(t.ms===350){timers.delete(i);t.f()}
 await new Promise(r=>setImmediate(r));
 Jarvis.translatePlan=async t=>t==='connect the recent swing peaks'?['draw trendline']:null;
 Jarvis.performVoiceCommands=async commands=>{sent.push(...commands);return 'Trendline drawn'};
 state.partial({text:'connect the recent'});assert.equal(sent.length,2);
 state.final({text:'connect the recent swing peaks'});await new Promise(r=>setImmediate(r));
 assert.deepEqual(sent,['why is gold volatile','mark','draw trendline']);assert.ok(history.msgs.some(m=>m.role==='u'&&m.text==='connect the recent swing peaks'));
 V.close();speakDone?.();
 console.log('Jarvis single utterance, auto-submit, no self-transcription, auto-resume, chart dispatch PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
