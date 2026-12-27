// On the website there is no Ollama: questions go to the site's own Jarvis (owner sign-in needed).
async function siteReply(input,o) {
 const list=typeof input==='string'?[{content:input}]:input, q=String(list[list.length-1].content).slice(-400);
 const r=await fetch('/api/scanner/ask',{method:'POST',signal:o.signal,credentials:'same-origin',headers:{'Content-Type':'application/json','x-hazway-request':'1'},body:JSON.stringify({q})});
 if(r.status===401)return {text:'Sign in on the Hazway Auto page first, then ask me again. Chart commands and voice work without signing in.'};
 if(!r.ok)throw Error('Jarvis did not answer. Try again.');
 const text=(await r.json()).answer||'I have no answer for that.';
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
 if(messages.length>1&&messages[0].content.startsWith('You are Hazway Quant'))messages[0].role='system';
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
const recordings=[new Audio('yes.wav'),new Audio('none.wav')];
localServices.tts={async speak(t){
 const id=localStorage.hqVoiceV3??'studio';if(id==='off')return;
 if(id==='studio'||!window.speechSynthesis){
  const clip=recordings[Number(t.startsWith('No '))];clip.currentTime=0;await clip.play().catch(()=>{});return;
 }
 const u=new SpeechSynthesisUtterance(t);
const voices=speechSynthesis.getVoices().filter(v=>/^en/i.test(v.lang));
const score=v=>(/natural|neural|premium|enhanced/i.test(v.name)?5:0)+(/en[-_]GB/i.test(v.lang)?4:0);
const v=voices.find(v=>v.voiceURI===id)||voices.sort((a,b)=>score(b)-score(a))[0];
if(v)u.voice=v;u.lang=v?.lang||'en-GB';u.rate=1.04;u.pitch=.98;
speechSynthesis.cancel();speechSynthesis.speak(u)},async stop(){recordings.forEach(a=>a.pause());window.speechSynthesis?.cancel()}};
const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Recognition){
 const rec=new Recognition(),cb={};rec.lang='en-GB';rec.interimResults=rec.continuous=true;
 let stopped=false;
 rec.onresult=e=>{for(let i=e.resultIndex;i<e.results.length;i++){const r=e.results[i];cb[r.isFinal?'final':'partial']?.({text:r[0].transcript})}};
 rec.onstart=()=>cb.state?.({state:'listening'});
 rec.onend=()=>cb.state?.({state:'idle',reason:stopped?'stopped':'ended'});
 localServices.dictation={onPartial:f=>cb.partial=f,onFinal:f=>cb.final=f,onState:f=>cb.state=f,async start(){stopped=false;rec.start()},async stop(){stopped=true;rec.stop()}};
}
window.hazLocal={use:key=>localServices[key]};
