/* A single microphone and audio graph for an entire Jarvis call. Each
 * detected utterance is encoded locally and sent to the existing private
 * transcription endpoint; only speech clips are sent. No background uploads,
 * no repeated getUserMedia/recognition permission requests between turns. */
const HazCallMic = (() => {
  const MAX_SEC=24, PRE_SEC=.60, SILENCE_SEC=.82, MIN_VOICE=.12;
  function wav(chunks, rate) {
    const n=chunks.reduce((s,c)=>s+c.length,0), mono=new Float32Array(n);let pos=0;
    for(const c of chunks){mono.set(c,pos);pos+=c.length}
    const wanted=16000, count=Math.floor(n*wanted/rate), buffer=new ArrayBuffer(44+count*2), v=new DataView(buffer);
    const word=(at,s)=>{for(let i=0;i<s.length;i++)v.setUint8(at+i,s.charCodeAt(i))};
    word(0,'RIFF');v.setUint32(4,36+count*2,true);word(8,'WAVE');word(12,'fmt ');v.setUint32(16,16,true);
    v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,wanted,true);v.setUint32(28,wanted*2,true);
    v.setUint16(32,2,true);v.setUint16(34,16,true);word(36,'data');v.setUint32(40,count*2,true);
    for(let i=0;i<count;i++){const a=Math.floor(i*rate/wanted),b=Math.max(a+1,Math.min(n,Math.floor((i+1)*rate/wanted)));let s=0;for(let j=a;j<b;j++)s+=mono[j]||0;const x=Math.max(-1,Math.min(1,s/(b-a)));v.setInt16(44+i*2,x<0?x*32768:x*32767,true)}
    return buffer;
  }
  function detector(rate, emit) {
    let pre=[],preN=0,clip=[],clipN=0,voiced=0,silence=0,active=false,noise=.0025;
    function clear(){pre=[];preN=0;clip=[];clipN=0;voiced=0;silence=0;active=false;}
    function push(input){
      const f=new Float32Array(input), size=f.length;if(!size)return;
      let power=0;for(const x of f)power+=x*x;
      const rms=Math.sqrt(power/size), threshold=Math.max(.005,Math.min(.032,noise*2.6)), voice=rms>(active?threshold*.75:threshold);
      if(!active){
        pre.push(f);preN+=size;
        while(pre.length>1&&preN-pre[0].length>=PRE_SEC*rate)preN-=pre.shift().length;
        if(voice){voiced+=size;silence=0}else{silence+=size;if(silence>=rate*.16)voiced=0;noise=Math.max(.001,Math.min(.022,noise*.96+rms*.04));}
        if(voiced>=MIN_VOICE*rate){active=true;clip=pre;clipN=preN;pre=[];preN=0;}
        return;
      }
      clip.push(f);clipN+=size;if(voice){voiced+=size;silence=0}else silence+=size;
      if(silence>=SILENCE_SEC*rate||clipN>=MAX_SEC*rate){
        const enough=voiced>=MIN_VOICE*rate&&clipN>rate*.3;
        const out=clip;clear();if(enough)emit(wav(out,rate));
      }
    }
    return {push,clear};
  }
  function supported(env=window){
    return !!(env.navigator?.mediaDevices?.getUserMedia&&(env.AudioContext||env.webkitAudioContext));
  }
  function create(env=window){
    let stream=null,ctx=null,src=null,proc=null,gain=null,det=null,enabled=false,running=false,epoch=0,abort=null;const pendingAudio=[];
    const cb={},state=(s,why)=>cb.state?.({state:s,reason:why});
    const clear=()=>det?.clear();
    const setTrack=v=>stream?.getAudioTracks().forEach(t=>{t.enabled=v});
    function pause(){enabled=false;clear();setTrack(false)}
    function cleanup(){pause();pendingAudio.length=0;if(abort){abort.abort();abort=null}try{proc?.disconnect();src?.disconnect();gain?.disconnect()}catch{};stream?.getTracks().forEach(t=>t.stop());stream=null;proc=null;src=null;gain=null;det=null;const old=ctx;ctx=null;old?.close?.().catch(()=>{});}
    // Keep recording while transcription is in flight. Completed utterances
    // are sent FIFO, one request at a time, so a follow-up is not lost in
    // the gap between speech recognition and a chart update.
    function submit(buffer,session){
      if(!running||!enabled||session!==epoch)return;
      if(pendingAudio.length>=8){state('busy','voice_queue_full');return;}
      pendingAudio.push({buffer,session});drain();
    }
    async function drain(){
      if(!running||!enabled||abort||!pendingAudio.length)return;
      const {buffer,session}=pendingAudio.shift();
      if(session!==epoch)return;
      state('transcribing');const ctl=abort=new AbortController();
      try{
        const response=await env.fetch('/api/scanner/ask/voice',{method:'POST',credentials:'same-origin',
          headers:{'Content-Type':'audio/wav','X-Hazway-Request':'1'},body:buffer,signal:ctl.signal});
        const j=response.ok?await response.json():{};
        if(!running||session!==epoch||ctl.signal.aborted)return;
        const text=typeof j.text==='string'?j.text.trim():'';
        if(j.ok&&text){cb.final?.({text});}
        else if(j.ok&&j.discarded){if(j.discarded==='unclear')state('unclear','speech_unclear');}
        else {pause();pendingAudio.length=0;state('retry',response.status===401?'sign_in':j.why||'broken');}
      }catch(e){if(running&&session===epoch&&!ctl.signal.aborted){pause();pendingAudio.length=0;state('retry','network')}}
      finally{if(abort===ctl){abort=null;if(running&&session===epoch&&enabled){if(pendingAudio.length)drain();else state('listening')}}}
    }
    async function startCall(){
      if(running)return resume();
      if(!supported(env))throw Object.assign(Error('This browser has no persistent mic'),{code:'unsupported'});
      const session=++epoch;running=true;
      const AC=env.AudioContext||env.webkitAudioContext;
      try{
        // Invoke both permission and audio activation from the initial tap.
        ctx=new AC();const activeContext=ctx,activation=ctx.resume().catch(()=>{});
        const granted=await env.navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1},video:false});
        if(!running||session!==epoch){granted.getTracks().forEach(t=>t.stop());return false}
        stream=granted;await activation;
        if(activeContext.state==='suspended')await activeContext.resume();
        if(!running||session!==epoch)return false;
        if(activeContext.state!=='running')throw Object.assign(Error('Audio input paused'),{code:'suspended'});
        src=ctx.createMediaStreamSource(stream);proc=ctx.createScriptProcessor(2048,1,1);gain=ctx.createGain();gain.gain.value=0;
        det=detector(ctx.sampleRate,b=>submit(b,session));proc.onaudioprocess=e=>{if(running&&enabled&&session===epoch)det.push(e.inputBuffer.getChannelData(0))};
        src.connect(proc);proc.connect(gain);gain.connect(ctx.destination);
        for(const t of stream.getAudioTracks())t.addEventListener?.('ended',()=>{if(running&&session===epoch){pause();state('ended','microphone_ended')}});
        return resume();
      }catch(e){if(session===epoch){running=false;cleanup();}throw e}
    }
    async function resume(){
      if(!running||!stream||!ctx)return false;
      if(!stream.getAudioTracks().some(t=>t.readyState!=='ended')){state('ended','microphone_ended');return false;}
      if(ctx.state!=='running'){try{await ctx.resume()}catch{}}
      if(!running||!ctx)return false;
      if(ctx.state!=='running'){state('ended','suspended');return false}
      if(!enabled){clear();enabled=true;setTrack(true);state('listening');}
      drain();return true;
    }
    async function stop(){running=false;epoch++;cleanup();state('idle','stopped');}
    return {startCall,resume,pause,stop,onFinal:f=>cb.final=f,onState:f=>cb.state=f,active:()=>running};
  }
  return {supported,create,detector,wav};
})();
if(typeof window!=='undefined')window.HazCallMic=HazCallMic;
if(typeof module!=='undefined')module.exports=HazCallMic;
