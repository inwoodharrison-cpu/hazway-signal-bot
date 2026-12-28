/* Shared real-time speech capture DSP. No network, no UI, no speech stored. */
(() => {
  const MAX_SEC=24, PRE_SEC=.78, SILENCE_SEC=.95, MIN_VOICE=.12;
  function flatten(chunks,n){
    const mono=new Float32Array(n);let pos=0;
    for(const c of chunks){const copy=c.subarray(0,Math.min(c.length,n-pos));mono.set(copy,pos);pos+=copy.length;if(pos>=n)break}
    return mono;
  }
  // Use a windowed-sinc low-pass filter before resampling. Speech recognition
  // should get the same PCM format independent of iOS's native sample rate.
  function encode(samples,rate){
    const wanted=16000, n=samples.length, count=Math.floor(n*wanted/rate), buffer=new ArrayBuffer(44+count*2), v=new DataView(buffer);
    const word=(at,s)=>{for(let i=0;i<s.length;i++)v.setUint8(at+i,s.charCodeAt(i))};
    word(0,'RIFF');v.setUint32(4,36+count*2,true);word(8,'WAVE');word(12,'fmt ');v.setUint32(16,16,true);
    v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,wanted,true);v.setUint32(28,wanted*2,true);
    v.setUint16(32,2,true);v.setUint16(34,16,true);word(36,'data');v.setUint32(40,count*2,true);
    let mean=0, peak=0,power=0,clipped=0;
    for(let i=0;i<n;i++){let x=Number.isFinite(samples[i])?samples[i]:0;mean+=x;peak=Math.max(peak,Math.abs(x));power+=x*x;if(Math.abs(x)>.985)clipped++}
    mean/=Math.max(1,n);const rms=Math.sqrt(power/Math.max(1,n));
    // Keep natural dynamics; only lift a quiet recording, never amplify clipping.
    const gain=rms<.045&&peak>0?Math.max(1,Math.min(3.5,.80/peak,.07/Math.max(rms,.005))):1;
    const frac=rate/wanted, radius=12, cutoff=Math.min(1,wanted/rate)*.91;
    // Cache polyphase taps. This costs little on the UI thread, not the audio thread.
    const phases=64,taps=Array.from({length:phases},(_,p)=>{
      const weights=new Float32Array(radius*2+1),off=p/phases;let sum=0;
      for(let j=-radius;j<=radius;j++){
        const t=j-off,s=Math.abs(t)<1e-8?cutoff:Math.sin(Math.PI*cutoff*t)/(Math.PI*t);
        const w=Math.abs(t)<=radius?.5+.5*Math.cos(Math.PI*t/radius):0;
        weights[j+radius]=s*w;sum+=s*w;
      }
      for(let j=0;j<weights.length;j++)weights[j]/=sum||1;
      return weights;
    });
    for(let i=0;i<count;i++){
      const x=i*frac,at=Math.floor(x),weights=taps[Math.min(phases-1,Math.floor((x-at)*phases))];let y=0;
      for(let j=-radius;j<=radius;j++){const k=Math.min(n-1,Math.max(0,at+j));y+=(samples[k]-mean)*weights[j+radius]}
      y=Number.isFinite(y)?Math.max(-1,Math.min(1,y*gain)):0;v.setInt16(44+i*2,y<0?y*32768:y*32767,true);
    }
    return {buffer,stats:{capture_rate:rate,seconds:Math.round(n/rate*100)/100,peak:Math.round(peak*1000)/1000,rms:Math.round(rms*1000)/1000,clipped_pct:Math.round(clipped/Math.max(1,n)*10000)/100,gain:Math.round(gain*100)/100}};
  }
  function wav(chunks,rate){return encode(flatten(chunks,chunks.reduce((n,c)=>n+c.length,0)),rate).buffer}
  function detector(rate,emit){
    let pre=[],preN=0,clip=[],clipN=0,voiced=0,silence=0,active=false,noise=.0025;
    function clear(){pre=[];preN=0;clip=[];clipN=0;voiced=0;silence=0;active=false}
    function push(input){
      const f=new Float32Array(input),size=f.length;if(!size)return;
      let power=0;for(const x of f)power+=x*x;
      const rms=Math.sqrt(power/size),threshold=Math.max(.0035,Math.min(.028,noise*2.8)),voice=rms>(active?threshold*.67:threshold);
      if(!active){
        pre.push(f);preN+=size;
        while(pre.length>1&&preN-pre[0].length>=PRE_SEC*rate)preN-=pre.shift().length;
        if(voice){voiced+=size;silence=0}else{silence+=size;if(silence>=rate*.20)voiced=0;noise=Math.max(.0008,Math.min(.018,noise*.96+rms*.04))}
        if(voiced>=MIN_VOICE*rate){active=true;clip=pre;clipN=preN;pre=[];preN=0}
        return;
      }
      clip.push(f);clipN+=size;if(voice){voiced+=size;silence=0}else silence+=size;
      if(silence>=SILENCE_SEC*rate||clipN>=MAX_SEC*rate){
        // Keep full slow consonants and natural pauses, but not a long tail of
        // silence that can cause a model to hallucinate words.
        const n=clipN-Math.max(0,silence-Math.round(rate*.38));
        const enough=voiced>=MIN_VOICE*rate&&n>rate*.3, samples=enough?flatten(clip,n):null;
        clear();if(samples)emit(samples);
      }
    }
    return {push,clear,active:()=>active||voiced>=MIN_VOICE*rate*.5};
  }
  const api={encode,wav,detector};globalThis.HazVoiceDSP=api;
  if(typeof module!=='undefined')module.exports=api;
})();
