/* Shared real-time speech capture DSP. No network, no UI, no speech stored. */
(() => {
  const MAX_SEC=24, PRE_SEC=.78, SILENCE_SEC=.95, MIN_VOICE=.12;
  function flatten(chunks,n){
    const mono=new Float32Array(n);let pos=0;
    for(const c of chunks){const copy=c.subarray(0,Math.min(c.length,n-pos));mono.set(copy,pos);pos+=copy.length;if(pos>=n)break}
    return mono;
  }
  // Conservative spectral subtraction for steady fans, road/engine rumble,
  // hiss and room tone. Estimate the spectrum from the quietest windows in
  // this utterance, including pre-roll and tail; never train on stored speech.
  // Preserve a gain floor and skip clean/ambiguous clips entirely.
  const FRAME=512,HOP=256,WIN=Float64Array.from({length:FRAME},(_,i)=>.5-.5*Math.cos(2*Math.PI*i/(FRAME-1)));
  function fft(re,im,inverse=false){
    const n=re.length;
    for(let i=1,j=0;i<n;i++){let b=n>>1;for(;j&b;b>>=1)j^=b;j^=b;if(i<j){[re[i],re[j]]=[re[j],re[i]];[im[i],im[j]]=[im[j],im[i]]}}
    for(let len=2;len<=n;len<<=1){const angle=(inverse?2:-2)*Math.PI/len,cr=Math.cos(angle),ci=Math.sin(angle);
      for(let k=0;k<n;k+=len){let wr=1,wi=0;for(let j=0;j<len/2;j++){const a=k+j,b=a+len/2,r=wr*re[b]-wi*im[b],v=wr*im[b]+wi*re[b];re[b]=re[a]-r;im[b]=im[a]-v;re[a]+=r;im[a]+=v;const w=wr*cr-wi*ci;wi=wr*ci+wi*cr;wr=w}}}
    if(inverse)for(let i=0;i<n;i++){re[i]/=n;im[i]/=n}
  }
  function isolate(samples){
    if(samples.length<FRAME*4)return {samples,applied:false,floor:0};
    const frames=[];
    for(let at=0;at+FRAME<=samples.length;at+=HOP){let p=0;for(let i=0;i<FRAME;i++)p+=samples[at+i]**2;frames.push({at,rms:Math.sqrt(p/FRAME)})}
    const sorted=frames.slice().sort((a,b)=>a.rms-b.rms),floor=sorted[Math.floor(sorted.length*.20)].rms,upper=sorted[Math.floor(sorted.length*.90)].rms;
    // The lower quantile should be non-trivial real room tone and speech
    // should be separable from it. Do not distort a clean acoustic capture.
    if(floor<.004||upper<floor*1.15)return {samples,applied:false,floor};
    const quiet=sorted.slice(0,Math.max(4,Math.floor(sorted.length*.20))),noise=new Float64Array(FRAME),re=new Float64Array(FRAME),im=new Float64Array(FRAME);
    const transform=at=>{for(let i=0;i<FRAME;i++){re[i]=(samples[at+i]||0)*WIN[i];im[i]=0}fft(re,im)};
    for(const f of quiet){transform(f.at);for(let i=0;i<FRAME;i++)noise[i]+=(re[i]**2+im[i]**2)/quiet.length}
    const out=new Float32Array(samples.length),weight=new Float32Array(samples.length),smooth=new Float64Array(FRAME).fill(1);
    for(let at=-HOP;at<samples.length;at+=HOP){
      transform(at);
      for(let i=0;i<FRAME;i++){
        const p=re[i]**2+im[i]**2;
        // 12 dB max attenuation: leave consonants and uncertain harmonics.
        const g=Math.max(.25,Math.sqrt(Math.max(0,1-1.35*noise[i]/Math.max(1e-12,p))));
        smooth[i]=.42*smooth[i]+.58*g;re[i]*=smooth[i];im[i]*=smooth[i];
      }
      fft(re,im,true);
      for(let i=0;i<FRAME;i++){const k=at+i;if(k>=0&&k<samples.length){out[k]+=re[i]*WIN[i];weight[k]+=WIN[i]**2}}
    }
    for(let i=0;i<out.length;i++)out[i]=weight[i]>1e-6?out[i]/weight[i]:samples[i];
    return {samples:out,applied:true,floor};
  }
  // Use a windowed-sinc low-pass filter before resampling. Speech recognition
  // should get the same PCM format independent of iOS's native sample rate.
  function encode(samples,rate,{reduceNoise=true}={}){
    const wanted=16000, n=samples.length, count=Math.floor(n*wanted/rate), buffer=new ArrayBuffer(44+count*2), v=new DataView(buffer);
    const word=(at,s)=>{for(let i=0;i<s.length;i++)v.setUint8(at+i,s.charCodeAt(i))};
    word(0,'RIFF');v.setUint32(4,36+count*2,true);word(8,'WAVE');word(12,'fmt ');v.setUint32(16,16,true);
    v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,wanted,true);v.setUint32(28,wanted*2,true);
    v.setUint16(32,2,true);v.setUint16(34,16,true);word(36,'data');v.setUint32(40,count*2,true);
    let mean=0, peak=0,power=0,clipped=0;
    for(let i=0;i<n;i++){let x=Number.isFinite(samples[i])?samples[i]:0;mean+=x;peak=Math.max(peak,Math.abs(x));power+=x*x;if(Math.abs(x)>.985)clipped++}
    mean/=Math.max(1,n);const rms=Math.sqrt(power/Math.max(1,n));
    // Keep natural dynamics; only lift a quiet recording, never amplify clipping.
    let gain=rms<.045&&peak>0?Math.max(1,Math.min(3.5,.80/peak,.07/Math.max(rms,.005))):1;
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
    const mono=new Float32Array(count);
    for(let i=0;i<count;i++){
      const x=i*frac,at=Math.floor(x),weights=taps[Math.min(phases-1,Math.floor((x-at)*phases))];let y=0;
      for(let j=-radius;j<=radius;j++){const k=Math.min(n-1,Math.max(0,at+j));y+=(samples[k]-mean)*weights[j+radius]}
      mono[i]=Number.isFinite(y)?y:0;
    }
    const filtered=reduceNoise?isolate(mono):{samples:mono,applied:false,floor:0};let filteredPower=0,filteredPeak=0;
    for(const y of filtered.samples){filteredPower+=y*y;filteredPeak=Math.max(filteredPeak,Math.abs(y))}
    const filteredRms=Math.sqrt(filteredPower/Math.max(1,count));
    if(filtered.applied&&filteredPeak>0&&filteredRms<.045)gain=Math.max(1,Math.min(3.5,.8/filteredPeak,.07/Math.max(filteredRms,.005)));
    for(let i=0;i<count;i++){const y=Math.max(-1,Math.min(1,filtered.samples[i]*gain));v.setInt16(44+i*2,y<0?y*32768:y*32767,true)}
    return {buffer,stats:{noise_reduced:filtered.applied,noise_floor:Math.round(filtered.floor*1000)/1000,output_rms:Math.round(filteredRms*1000)/1000,capture_rate:rate,seconds:Math.round(n/rate*100)/100,peak:Math.round(peak*1000)/1000,rms:Math.round(rms*1000)/1000,clipped_pct:Math.round(clipped/Math.max(1,n)*10000)/100,gain:Math.round(gain*100)/100}};
  }
  function wav(chunks,rate){return encode(flatten(chunks,chunks.reduce((n,c)=>n+c.length,0)),rate).buffer}
  function detector(rate,emit){
    let pre=[],preN=0,clip=[],clipN=0,voiced=0,silence=0,active=false,noise=.0025,energy=[],historyFrames=0;
    function clear(){pre=[];preN=0;clip=[];clipN=0;voiced=0;silence=0;active=false}
    function push(input){
      const f=new Float32Array(input),size=f.length;if(!size)return;
      let power=0;for(const x of f)power+=x*x;
      const rms=Math.sqrt(power/size);
      // Track the low-energy floor even when room noise exceeds the old
      // fixed ceiling. Once sustained noise becomes the floor, it no longer
      // holds the voice gate open. Pre-roll retains the leading syllables.
      energy.push(rms);const maxHistory=Math.max(8,Math.round(rate*1.8/size));if(energy.length>maxHistory)energy.shift();
      if(++historyFrames%5===0&&energy.length>=8){
        const sorted=energy.slice().sort((a,b)=>a-b),floor=sorted[Math.floor(sorted.length*.20)];
        const stable=sorted[Math.floor(sorted.length*.80)]<Math.max(.004,floor*1.22);
        const speed=floor<noise?.30:!active||stable?.28:.025;
        noise=Math.max(.0008,Math.min(.25,noise+(floor-noise)*speed));
      }
      const threshold=Math.max(.0035,noise*(active?1.22:1.47)+.0015),voice=rms>threshold;
      if(!active){
        pre.push(f);preN+=size;
        while(pre.length>1&&preN-pre[0].length>=PRE_SEC*rate)preN-=pre.shift().length;
        if(voice){voiced+=size;silence=0}else{silence+=size;if(silence>=rate*.20)voiced=0;noise=Math.max(.0008,Math.min(.25,noise*.96+rms*.04))}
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
    return {push,clear,active:()=>active};
  }
  const api={encode,wav,detector,isolate};globalThis.HazVoiceDSP=api;
  if(typeof module!=='undefined')module.exports=api;
})();
