/* Bounded, genuine OANDA midpoint observations. No provider call or synthetic samples. */
(function(root,factory){const a=factory();if(typeof module==='object'&&module.exports)module.exports=a;else root.HazwayTelemetry=a})(typeof self!=='undefined'?self:this,function(){
 "use strict";
 function accept(q,now,last){
  return !!(q&&q.sym==='XAUUSD'&&q.source==='OANDA'&&typeof q.price==='number'&&Number.isFinite(q.price)&&q.price>0&&typeof q.timestamp==='number'&&Number.isFinite(q.timestamp)&&now-q.timestamp>=-3&&now-q.timestamp<=15&&(!last||q.timestamp>last.timestamp));
 }
 function fresh(q,now){return !!(q&&Number.isFinite(q.timestamp)&&now-q.timestamp>=-3&&now-q.timestamp<=15)}
 function path(samples){
  const a=samples.map(x=>x.price).filter(Number.isFinite);if(a.length<2)return '';
  const lo=Math.min(...a),hi=Math.max(...a),d=hi-lo;
  return a.map((v,i)=>(i? 'L':'M')+(100*i/(a.length-1)).toFixed(2)+','+(d?3+22*(hi-v)/d:14).toFixed(2)).join(' ');
 }
 function fraction(n,d){return Number.isFinite(n)&&Number.isFinite(d)&&d>0?Math.max(0,Math.min(100,100*n/d)):0}
 return {accept,fresh,path,fraction};
});
