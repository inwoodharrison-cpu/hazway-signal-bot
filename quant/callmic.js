/* A single microphone and audio graph for an entire Jarvis call. Each
 * detected utterance is encoded locally and sent to the existing private
 * transcription endpoint; only speech clips are sent. No background uploads,
 * no repeated getUserMedia/recognition permission requests between turns. */
const HazCallMic = (() => {
  const DSP=globalThis.HazVoiceDSP||(typeof require==='function'?require('./voice-dsp.js'):null);
  const {wav}=DSP;
  // Keep the historical detector export for compatibility.
  function detector(rate,emit){return DSP.detector(rate,samples=>emit(DSP.encode(samples,rate).buffer))}
  function supported(env=window){
    return !!(env.navigator?.mediaDevices?.getUserMedia&&(env.AudioContext||env.webkitAudioContext));
  }
  function create(env=window){
    let retryMs=60000,stream=null,ctx=null,src=null,proc=null,gain=null,det=null,enabled=false,running=false,epoch=0,abort=null,capture=0,path="none",lastQuality=null,watchdog=null,lastHeartbeat=0,speaking=false,reduceNoise=true,replyId=null,clipReplyId=null,echoCancellation=true;const pendingAudio=[];
    const cb={},state=(s,why)=>cb.state?.({state:s,reason:why});
    const clear=()=>det?.clear();
    const setCapture=v=>{capture++;speaking=false;clipReplyId=null;if(proc?.port){lastHeartbeat=Date.now();proc.port.postMessage({type:'capture',enabled:v,generation:capture});}else clear();};
    function speechState(active){
      if(active&&!speaking){clipReplyId=replyId;cb.speech?.({replyId:clipReplyId})}
      if(!active&&speaking)clipReplyId=null;
      speaking=active;
    }
    function stopWatchdog(){if(watchdog!==null){clearInterval(watchdog);watchdog=null}}
    function useLegacy(session){
      if(!ctx||!running||session!==epoch)return;
      try{src?.disconnect();proc?.disconnect();}catch{}
      stopWatchdog();
      proc=ctx.createScriptProcessor(2048,1,1);path='legacy-capture';
      det=DSP.detector(ctx.sampleRate,samples=>{const b=DSP.encode(samples,ctx.sampleRate,{reduceNoise});submit(b.buffer,session,b.stats)});
      proc.onaudioprocess=e=>{if(running&&enabled&&session===epoch){det.push(e.inputBuffer.getChannelData(0));speechState(det.active())}};
      src.connect(proc);proc.connect(gain);
    }
    const setTrack=v=>stream?.getAudioTracks().forEach(t=>{t.enabled=v});
    function pause(keepDevice=false){
      enabled=false;setCapture(false);
      if(!keepDevice){setTrack(false);pendingAudio.length=0;const old=abort;abort=null;old?.abort();}
    }
    function cleanup(){replyId=null;clipReplyId=null;pause();stopWatchdog();pendingAudio.length=0;if(abort){abort.abort();abort=null}try{proc?.disconnect();src?.disconnect();gain?.disconnect()}catch{};stream?.getTracks().forEach(t=>t.stop());stream=null;proc=null;src=null;gain=null;det=null;const old=ctx;ctx=null;old?.close?.().catch(()=>{});}
    // Keep recording while transcription is in flight. Completed utterances
    // are sent FIFO, one request at a time, so a follow-up is not lost in
    // the gap between speech recognition and a chart update.
    function submit(buffer,session,quality){
      if(!running||!enabled||session!==epoch)return;
      if(pendingAudio.length>=8){state('busy','voice_queue_full');return;}
      quality={...quality,replyId:clipReplyId};lastQuality={...quality,path};pendingAudio.push({buffer,session,quality});drain();
    }
    async function drain(){
      if(!running||!enabled||abort||!pendingAudio.length)return;
      const {buffer,session,quality}=pendingAudio.shift();
      if(session!==epoch)return;
      state('transcribing');const ctl=abort=new AbortController();
      // A lost network response must not swallow a spoken instruction. Retry
      // the same audio once on transient failures, never dispatch twice.
      const live=()=>running&&enabled&&session===epoch&&abort===ctl&&!ctl.signal.aborted;
      const timeout=setTimeout(()=>{if(live()){pause();state('retry','timeout')}},16000);
      try{
        let response,j;
        for(let attempt=0;attempt<2&&live();attempt++){
          try{
            response=await env.fetch('/api/scanner/ask/voice',{method:'POST',credentials:'same-origin',
              headers:{'Content-Type':'audio/wav','X-Hazway-Request':'1','X-Hazway-Voice-Quality':'2'},body:buffer,signal:ctl.signal});
            if(!live())return;
            j=await response.json().catch(()=>({}));
            if(response.status<500&&j.why!=='broken'||response.ok&&j.ok)break;
          }catch(e){if(!live())return;if(attempt===1)throw e;}
          if(attempt===0){state('recovering','network');await new Promise(r=>setTimeout(r,300))}
        }
        if(!live())return;
        const text=typeof j?.text==='string'?j.text.trim():'';
        if(j?.ok&&text){lastQuality={...quality,path,recogniser:j.recogniser||'Whisper',agreement:j.agreement||'single'};cb.final?.({text,quality:lastQuality});}
        else if(j?.ok&&j.discarded){lastQuality={...quality,path,recogniser:j.recogniser||'Whisper',discarded:j.discarded};if(j.discarded==='unclear')state('unclear','speech_unclear');}
        else {pause();retryMs=j?.why==='full'&&j.wait?Math.max(3000,Math.min(60000,j.wait*1000)):60000;state('retry',response?.status===401?'sign_in':j?.why||'broken');}
      }catch(e){if(live()){pause();state('retry','network')}}
      finally{clearTimeout(timeout);if(abort===ctl){abort=null;if(running&&session===epoch&&enabled){if(pendingAudio.length)drain();else state('listening')}}}
    }

    async function startCall(){
      if(running)return resume();
      if(!supported(env))throw Object.assign(Error('This browser has no persistent mic'),{code:'unsupported'});
      const session=++epoch;running=true;
      const AC=env.AudioContext||env.webkitAudioContext;
      try{
        // Invoke both permission and audio activation from the initial tap.
        ctx=new AC();const activeContext=ctx,activation=ctx.resume().catch(()=>{});
        const deviceAudio={echoCancellation:true,noiseSuppression:true,autoGainControl:false,channelCount:1};
        // Prefer native voice isolation only on platforms that actually expose
        // it; this is an ideal constraint and never blocks microphone access.
        if(env.navigator.mediaDevices.getSupportedConstraints?.()?.voiceIsolation)deviceAudio.voiceIsolation={ideal:true};
        const granted=await env.navigator.mediaDevices.getUserMedia({audio:deviceAudio,video:false});
        if(!running||session!==epoch){granted.getTracks().forEach(t=>t.stop());return false}
        stream=granted;
        const micSettings=stream.getAudioTracks()[0]?.getSettings?.()||{};
        echoCancellation=micSettings.echoCancellation!==false;
        await activation;
        if(!running||session!==epoch||ctx!==activeContext)return false;
        if(activeContext.state==='suspended')await activeContext.resume();
        if(!running||session!==epoch||ctx!==activeContext)return false;
        if(activeContext.state!=='running')throw Object.assign(Error('Audio input paused'),{code:'suspended'});
        src=ctx.createMediaStreamSource(stream);gain=ctx.createGain();gain.gain.value=0;
        // AudioWorklet collects PCM even while chart rendering or Pine
        // execution blocks JavaScript. ScriptProcessor is legacy fallback only.
        if(ctx.audioWorklet&&env.AudioWorkletNode){
          try{
            await ctx.audioWorklet.addModule('/quant/voice-worklet.js');
            if(!running||session!==epoch)return false;
            proc=new env.AudioWorkletNode(ctx,'hazway-voice-capture',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1],channelCount:1,channelCountMode:'explicit'});
            path='audio-worklet';
            proc.port.onmessage=({data})=>{
              if(!running||!enabled||session!==epoch||data?.generation!==capture)return;
              if(data.type==='speech'){speechState(!!data.active);return;}
              if(data.type==='heartbeat'){lastHeartbeat=Date.now();return;}
              if(data.type!=='utterance')return;
              const b=DSP.encode(data.samples,data.rate,{reduceNoise});submit(b.buffer,session,b.stats);
            };
            proc.onprocessorerror=()=>{if(running&&session===epoch&&path==='audio-worklet'){try{useLegacy(session)}catch{state('ended','capture_failed')}}};
            watchdog=setInterval(()=>{if(running&&enabled&&session===epoch&&path==='audio-worklet'&&Date.now()-lastHeartbeat>4200){try{useLegacy(session)}catch{state('ended','capture_failed')}}},1500);
          }catch{proc=null;stopWatchdog();}
        }
        if(!proc){
          if(!running||session!==epoch)return false;
          useLegacy(session);
        }else{src.connect(proc);proc.connect(gain);}
        gain.connect(ctx.destination);
        for(const t of stream.getAudioTracks())t.addEventListener?.('ended',()=>{if(running&&session===epoch){pause();state('ended','microphone_ended')}});
        return resume();
      }catch(e){if(session===epoch){running=false;cleanup();}throw e}
    }
    async function resume(){
      if(!running||!stream||!ctx)return false;
      const session=epoch,activeContext=ctx,activeStream=stream,resumeCapture=capture;
      const current=()=>running&&epoch===session&&ctx===activeContext&&stream===activeStream;
      if(!activeStream.getAudioTracks().some(t=>t.readyState!=='ended')){state('ended','microphone_ended');return false;}
      if(activeContext.state!=='running'){try{await activeContext.resume()}catch{}}
      // Safari/mobile resume may settle after hang-up, a new call, or an
      // explicit pause. A stale promise must never switch another mic on.
      if(!current())return false;
      if(capture!==resumeCapture)return enabled;
      if(!activeStream.getAudioTracks().some(t=>t.readyState!=='ended')){state('ended','microphone_ended');return false;}
      if(activeContext.state!=='running'){state('ended','suspended');return false}
      if(!enabled){enabled=true;setTrack(true);setCapture(true);state('listening');}
      drain();return true;
    }
    async function stop(){running=false;epoch++;cleanup();state('idle','stopped');}
    return {retryMs:()=>retryMs,startCall,resume,pause,stop,onFinal:f=>cb.final=f,onState:f=>cb.state=f,onSpeech:f=>cb.speech=f,setReplying:id=>{replyId=id},canInterrupt:()=>echoCancellation,active:()=>running,hasPending:()=>speaking||!!abort||pendingAudio.length>0,setNoiseReduction:v=>{reduceNoise=!!v},quality:()=>lastQuality?{...lastQuality}: {path}};
  }
  return {supported,create,detector,wav};
})();
if(typeof window!=='undefined')window.HazCallMic=HazCallMic;
if(typeof module!=='undefined')module.exports=HazCallMic;
