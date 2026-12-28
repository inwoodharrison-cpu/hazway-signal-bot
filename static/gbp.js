/* Money display only. Do not re-denominate stored account, price or R values. */
(function(root,factory){
 const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.HazwayGBP=api;
})(typeof self!=='undefined'?self:this,function(){
 const quotes=new Map();
 const code=c=>c==='GBp'?'GBp':String(c??'').toUpperCase();
 function convert(v,c,fx,now=Date.now()/1000){
  if(v==null||v===''||typeof v==='boolean'||!Number.isFinite(+v))return null;
  const k=code(c===undefined?'GBP':c);if(fx===undefined)fx=quotes.get(k);
  if(k==='GBP')return {value:+v,estimated:false};
  if(k==='GBp')return {value:+v/100,estimated:false};
  if(!fx||code(fx.currency)!==k||fx.rate==null||!Number.isFinite(+fx.rate)||+fx.rate<=0||fx.expires_at==null||!Number.isFinite(+fx.expires_at)||now>+fx.expires_at||!Number.isFinite(+fx.as_of)||+fx.as_of>now+3)return null;
  const amount=+v*+fx.rate;return Number.isFinite(amount)?{value:amount,estimated:true}:null;
 }
 function format(v,c,d=2,signed=false){
  const x=convert(v,c);if(!x)return 'GBP unavailable';
  const digits=Number.isInteger(d)?Math.max(0,Math.min(8,d)):2;
  const f=new Intl.NumberFormat('en-GB',{style:'currency',currency:'GBP',maximumFractionDigits:digits,minimumFractionDigits:digits});
  return (x.estimated?'≈':'')+(signed&&x.value>0?'+':'')+f.format(x.value);
 }
 function update(fx){if(!fx||typeof fx!=='object')return;const k=code(fx.currency);if(fx.rate==null)quotes.delete(k);else quotes.set(k,fx);}
 return {convert,format,update};
});
