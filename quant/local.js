// On the website there is no Ollama: questions go to the site's own Jarvis (owner sign-in needed).
// Share only the displayed public market-bar data, not the local settings,
// account, scripts' source or the private trading ledger.
// Read the confirmed candles only. Trend is a description, never a signal.
function chartBias(d,n){
 const rows=[];
 for(let i=Math.max(0,n-100);i<n;i++)if((Array.isArray(d.complete)?d.complete[i]===true:i<n-1)&&[d.t[i],d.c[i],d.h[i],d.l[i]].every(Number.isFinite))rows.push({t:d.t[i],c:d.c[i],h:d.h[i],l:d.l[i]});
 if(rows.length<20)return {direction:'unknown',reason:'Fewer than 20 confirmed candles on this timeframe.'};
 const avg=a=>a.reduce((s,b)=>s+b.c,0)/a.length, last=rows.at(-1),fast=avg(rows.slice(-10)),slow=avg(rows.slice(-20)),move=last.c-rows.at(-11).c;
 const atr=rows.slice(-14).reduce((s,b)=>s+b.h-b.l,0)/14;
 const high=[],low=[];
 for(let i=2;i<rows.length-2;i++){
  if(rows.slice(i-2,i+3).every((b,j)=>j===2||rows[i].h>b.h))high.push(rows[i].h);
  if(rows.slice(i-2,i+3).every((b,j)=>j===2||rows[i].l<b.l))low.push(rows[i].l);
 }
 const structure=high.length>=2&&low.length>=2?(high.at(-1)>high.at(-2)&&low.at(-1)>low.at(-2)?1:high.at(-1)<high.at(-2)&&low.at(-1)<low.at(-2)?-1:0):null;
 const momentum=fast-slow>atr*.12&&move>atr*.25?1:slow-fast>atr*.12&&move<-atr*.25?-1:0;
 const side=momentum&&(structure==null||structure===momentum)?momentum:0;
 const direction=side>0?'bullish':side<0?'bearish':'mixed';
 const reason=direction==='mixed'?'Recent momentum and confirmed swing structure are weak or disagree.':structure===side?(side>0?'Higher confirmed highs and lows, with rising short-term closes.':'Lower confirmed highs and lows, with falling short-term closes.'):(side>0?'Recent closes are rising, but there are not enough confirmed swing pairs to establish structure.':'Recent closes are falling, but there are not enough confirmed swing pairs to establish structure.');
 return {direction,reason,at:last.t,close:last.c};
}
function siteChartSnapshot(){
 try{
  const c=cell(),d=c.chart.d,n=Math.min(c.chart.n,d.t.length);
  if(n<1)return null;
  const bars=[];
  for(let i=Math.max(0,n-8);i<n;i++){
   const b=[d.t[i],d.o[i],d.h[i],d.l[i],d.c[i]];
   if(b.every(Number.isFinite))bars.push(b);
  }
  return {market:c.sym,timeframe:c.tf,replay:!!Rep.on,bars,bias:chartBias(d,n)};
 }catch{return null}
}
async function siteReply(input,o) {
 const list=typeof input==='string'?[{role:'user',content:input}]:input;
 const q=String(list.at(-1)?.content||'').slice(0,1200);
 const past=list.slice(0,-1).filter(m=>['user','assistant'].includes(m.role)&&!String(m.content).startsWith('You are HazView')).slice(-6)
   .map(m=>({role:m.role,text:String(m.content||'').slice(0,500)}));
 const r=await fetch('/api/scanner/ask',{method:'POST',signal:o.signal,credentials:'same-origin',headers:{'Content-Type':'application/json','x-hazway-request':'1'},body:JSON.stringify({q,past,chart:siteChartSnapshot(),voice:!!o.voice})});
 if(r.status===401)return {text:'Sign in on the Hazway Auto page first, then ask me again.'};
 if(!r.ok)throw Error('Jarvis did not answer. Try again.');
 const j=await r.json(),text=typeof j.text==='string'?j.text.trim():'';
 if(!j.ok||!text)return {text:j.why==='full'?'Voice chat is rate limited. Try again shortly.':j.why==='busy'?'Jarvis is still answering another request. Try again shortly.':'I could not get an answer from the AI service. I am still listening.'};
 if(Array.isArray(j.check)&&j.check.length){
  // Keep every sentence whose figures were verified; drop only the sentences that carry an unverified number.
  const bad=j.check.map(String),keep=text.split(/(?<=[.!?])\s+|\n+/).map(x=>x.trim()).filter(x=>x&&!bad.some(n=>x.includes(n)));
  const safe=keep.join(' ').replace(/\s*[-*]\s+/g,' ').trim();
  if(!safe)return {text:'I could not verify the figures in that answer against the chart or records, so I will not read them out. Ask me for a specific number and I will check it.'};
  const out=safe+' I left out figures I could not verify.';o.onText?.({text:out});return {text:out};
 }
 o.onText?.({text});return {text};
}
async function localChat(input,o={}) {
 if(!o.voice)return requestLocal(input,o);
 const ctl=new AbortController();
 const cancel=()=>ctl.abort();
 o.signal?.addEventListener('abort',cancel);
 let timer,deadline;
 const expiry=new Promise((_,reject)=>{
   const fail=()=>{reject(Error('Voice reply timed out. Check Ollama is running. In CMD try ollama run qwen3:8b "hello".'));cancel()};
   o.voice.reset=()=>{clearTimeout(timer);timer=setTimeout(fail,90000)};
   o.voice.reset();deadline=setTimeout(fail,180000);
   ctl.signal.addEventListener('abort',()=>reject(ctl.signal.reason));
 });
 try{return await Promise.race([requestLocal(input,{...o,signal:ctl.signal}),expiry])}
 finally{clearTimeout(timer);clearTimeout(deadline);o.signal?.removeEventListener('abort',cancel);o.voice.reset=()=>{}}
}
async function requestLocal(input,o) {
 if(!['127.0.0.1','localhost'].includes(location.hostname))return siteReply(input,o);
 const messages=typeof input==='string'?[{role:'user',content:input}]:input.map(m=>({...m}));
 if(messages.length>1&&messages[0].content.startsWith('You are HazView'))messages[0].role='system';
 const defs=o.tools?.map(t=>({type:'function',function:{name:t.name,description:t.description,parameters:t.inputSchema}}));
 for(let turn=0;turn<12;turn++){
  o.voice?.status('Waiting for Ollama');
  const r=await fetch('/chat',{method:'POST',signal:o.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({messages,tools:defs,think:!o.voice&&o.effort==='high',options:{num_ctx:16384,num_predict:o.voice?1024:o.effort==='low'?2048:6144,temperature:0.25}})});
  if(!r.ok)throw Error(await r.text());
  let buf='',text='',done=false,truncated=false,calls=[];
  const reader=r.body.pipeThrough(new TextDecoderStream()).getReader();
  while(true){
   const part=await reader.read();
   buf+=part.done?'\n':part.value;
   const lines=buf.split('\n');buf=lines.pop();
   for(const line of lines){
    if(!line.trim())continue;
    const p=JSON.parse(line);o.voice?.reset();
    if(p.error)throw Error(p.error);
    if(p.message?.content){text+=p.message.content;o.voice?.status(text.slice(0,180));o.onText?.({text})}
    calls.push(...(p.message?.tool_calls||[]));
    if(p.done){done=true;truncated=p.done_reason==='length'}
   }
   if(part.done||done)break;
  }
  if(!done)throw Error('Ollama disconnected before finishing.');
  if(!calls.length){
   if(!text.trim())throw Error('Empty reply. Try Auto mode or a shorter request.');
   return {text,truncated};
  }
  messages.push({role:'assistant',content:text,tool_calls:calls});
  for(const {function:f} of calls){
   o.signal?.throwIfAborted();
   const t=o.tools?.find(t=>t.name===f.name);
   if(!t)throw Error('Unsupported action: '+f.name);
   o.voice?.status('Running '+t.name.replaceAll('_',' '));let content;
   try{const result=await t.execute(typeof f.arguments==='string'?JSON.parse(f.arguments):f.arguments||{});
    content=typeof result==='string'?result:JSON.stringify(result??'Done');
   }catch(e){content='Action failed: '+e.message}
   messages.push({role:'tool',tool_name:f.name,content});
  }
 }
 throw Error('Reached 12 rounds of chart actions. Check the chart before continuing.');
}
localChat.limits=()=>({tools:true,images:false,webSearch:false});
const localServices={sample:localChat,downloads:{async save({filename,data}){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data]));a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}}};
// Real speech only. The optional online UK neural voice uses the existing
// Jarvis endpoint and falls back to device speech on timeout/autoplay failure.
let finishSpeech=null,remoteAudio=null,remoteAbort=null,speechEpoch=0;
localServices.tts={async speak(t){
 await this.stop();
 const epoch=speechEpoch,id=localStorage.hqVoiceV3??'studio';if(id==='off')return;
 if(id==='neural'){
  const ctl=remoteAbort=new AbortController(),expiry=setTimeout(()=>ctl.abort(),4000);
  let url=null;
  try{
   const words=String(t).trim().match(/[^.!?]+[.!?]*/g)||[String(t)];
   let short='';for(const w of words){if((short+w).length>400)break;short+=w}
   if(!short)short=t.slice(0,397)+'…';
   const response=await fetch('/api/scanner/jarvis/tts',{method:'POST',credentials:'same-origin',
    headers:{'Content-Type':'application/json','X-Hazway-Request':'1'},body:JSON.stringify({text:short}),signal:ctl.signal});
   if(epoch!==speechEpoch)return;
   if(!response.ok||!response.headers.get('content-type')?.includes('audio/'))throw Error('Neural voice unavailable');
   const blob=await response.blob();if(epoch!==speechEpoch)return;
   clearTimeout(expiry);url=URL.createObjectURL(blob);
   const audio=remoteAudio=new Audio(url);
   const played=await new Promise(resolve=>{
    let timer;const finish=(ok)=>{clearTimeout(timer);audio.onended=null;audio.onerror=null;if(finishSpeech===cancel)finishSpeech=null;resolve(ok)};
    const cancel=()=>finish(true);finishSpeech=cancel;
    audio.onended=()=>finish(true);audio.onerror=()=>finish(false);
    timer=setTimeout(()=>{audio.pause();finish(false)},Math.max(12000,short.length*130));
    Promise.resolve(audio.play()).catch(()=>finish(false));
   });
   if(epoch!==speechEpoch||played)return;
  }catch{}finally{clearTimeout(expiry);if(url)URL.revokeObjectURL(url);if(remoteAbort===ctl)remoteAbort=null;if(epoch===speechEpoch)remoteAudio=null}
 }
 if(epoch!==speechEpoch||!window.speechSynthesis)return;
 await new Promise(resolve=>{
  let timer,u=null;
  const finish=()=>{clearTimeout(timer);if(u){u.onend=null;u.onerror=null}if(finishSpeech===finish)finishSpeech=null;resolve()};
  finishSpeech=finish;
  u=new SpeechSynthesisUtterance(t);
  const voices=speechSynthesis.getVoices().filter(v=>/^en/i.test(v.lang));
  const score=v=>(/natural|neural|premium|enhanced/i.test(v.name)?5:0)+(/en[-_]GB/i.test(v.lang)?4:0);
  const v=voices.find(v=>v.voiceURI===id)||voices.sort((a,b)=>score(b)-score(a))[0];
  if(v)u.voice=v;u.lang=v?.lang||'en-GB';u.rate=1.04;u.pitch=.98;
  u.onend=finish;u.onerror=finish;timer=setTimeout(()=>{speechSynthesis.cancel();finish()},Math.max(12000,t.length*130));
  speechSynthesis.speak(u);
 });
},async stop(){speechEpoch++;remoteAbort?.abort();remoteAbort=null;remoteAudio?.pause();remoteAudio=null;window.speechSynthesis?.cancel();finishSpeech?.()}};
const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Recognition){
 const cb={};let active=null;
 function end(turn,reason){
  if(active!==turn)return;
  active=null;clearTimeout(turn.silence);clearTimeout(turn.limit);clearTimeout(turn.watchdog);
  const text=turn.words.map(x=>x?.text||'').join(' ').replace(/\s+/g,' ').trim();
  // Safari may end with a useful interim transcript but no final event.
  // Do not submit if recognition failed or the user explicitly cancelled.
  if(!turn.discard&&reason==='ended'&&text)cb.final?.({text});
  cb.state?.({state:'idle',reason});turn.resolve();
 }
 function seal(turn){
  if(active!==turn||turn.sealing)return;turn.sealing=true;clearTimeout(turn.silence);
  try{turn.rec.stop()}catch{}
  turn.watchdog=setTimeout(()=>{try{turn.rec.abort()}catch{}end(turn,turn.discard?'stopped':turn.error||'ended')},1800);
 }
 localServices.dictation={
  onPartial:f=>cb.partial=f,onFinal:f=>cb.final=f,onState:f=>cb.state=f,
  async start(){
   if(active)throw Object.assign(Error('Microphone still active'),{code:'busy'});
   const rec=new Recognition();rec.lang='en-GB';rec.interimResults=true;rec.continuous=false;
   let resolve;const done=new Promise(r=>resolve=r);
   const turn=active={rec,words:[],done,resolve,discard:false,sealing:false};
   rec.onresult=e=>{
    if(active!==turn||turn.discard)return;
    for(let i=e.resultIndex;i<e.results.length;i++){const r=e.results[i];turn.words[i]={text:r[0].transcript,final:r.isFinal}}
    turn.words.length=e.results.length;
    cb.partial?.({text:turn.words.map(x=>x?.text||'').join(' ').trim()});
    clearTimeout(turn.silence);turn.silence=setTimeout(()=>seal(turn),1900);   // a short breath mid-sentence must not split one request into two
   };
   rec.onstart=()=>{if(active===turn)cb.state?.({state:'listening'})};
   rec.onspeechend=()=>seal(turn);
   rec.onerror=e=>{if(active!==turn)return;turn.error=e.error==='no-speech'?'ended':e.error==='not-allowed'||e.error==='service-not-allowed'?'not_granted':e.error||'error';seal(turn)};
   rec.onend=()=>end(turn,turn.discard?'stopped':turn.error||'ended');
   try{rec.start();turn.limit=setTimeout(()=>seal(turn),45000)}catch(e){turn.discard=true;end(turn,'error');throw e}
  },
  async stop(){const turn=active;if(!turn)return;turn.discard=true;seal(turn);await turn.done}
 };
}
if(window.HazCallMic?.supported())localServices.callMic=window.HazCallMic.create();
window.hazLocal={use:key=>localServices[key]};
