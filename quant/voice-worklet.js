/* AudioWorklet runs on the audio render thread, not the busy chart/UI thread.
 * Only completed utterances (one transferable buffer each) cross to the UI. */
import './voice-dsp.js';
class HazwayVoiceProcessor extends AudioWorkletProcessor {
  constructor(){
    super();this.on=false;this.generation=0;this.frame=new Float32Array(Math.max(128,Math.round(sampleRate/50)));this.used=0;this.frames=0;this.speaking=false;
    this.det=globalThis.HazVoiceDSP.detector(sampleRate,samples=>{
      if(this.on)this.port.postMessage({type:'utterance',samples,rate:sampleRate,generation:this.generation},[samples.buffer]);
    });
    this.port.onmessage=({data})=>{
      if(data?.type==='capture'){this.on=!!data.enabled;this.generation=data.generation;this.used=0;this.speaking=false;this.det.clear()}
    };
  }
  process(inputs,outputs){
    // Fill output with silence. The microphone is never monitored through speakers.
    for(const output of outputs)for(const channel of output)channel.fill(0);
    if(!this.on)return true;
    const input=inputs[0]?.[0];if(!input?.length)return true;
    this.frames+=input.length;if(this.frames>=sampleRate){this.frames=0;this.port.postMessage({type:'heartbeat',generation:this.generation})}
    for(let i=0;i<input.length;){
      const n=Math.min(input.length-i,this.frame.length-this.used);
      this.frame.set(input.subarray(i,i+n),this.used);i+=n;this.used+=n;
      if(this.used===this.frame.length){this.det.push(this.frame);this.used=0;const now=this.det.active();if(now!==this.speaking){this.speaking=now;this.port.postMessage({type:"speech",active:now,generation:this.generation})}}
    }
    return true;
  }
}
registerProcessor('hazway-voice-capture',HazwayVoiceProcessor);
