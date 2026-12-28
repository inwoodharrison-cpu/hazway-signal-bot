/* Lot-size calculator: hypothetical risk only, no execution. Inputs are
   manual broker specifications or a clearly labelled standard gold example. */
const CoachLots = (() => {
 const C=CoachCore;
 const defaults=()=>({preset:'gold',symbol:'XAUUSD',equity:'',riskPct:'',stopMode:'pips',distance:'',pipSize:'.1',entry:'',stop:'',method:'contract',accountCcy:'GBP',profitCcy:'USD',fx:'',fxNote:'',fxAt:null,contract:'100',min:'.01',step:'.01',max:'',spread:'.3',slippage:'0',commission:'0',tickSize:'',tickLoss:'',verified:false});
 let v=defaults(),opened=false,fxTimer=null,autoFXTried=false,symbolDirty=false;
 const opts=(arr,value)=>arr.map(([k,label])=>'<option value="'+k+'"'+(k===value?' selected':'')+'>'+label+'</option>').join('');
 const fmt=(x,d=2)=>C.finite(x)?Number(x).toLocaleString('en-GB',{maximumFractionDigits:d,minimumFractionDigits:d}):'—';
 const vol=x=>C.finite(x)?Number(x).toLocaleString('en-GB',{maximumFractionDigits:8,minimumFractionDigits:2}):'—';
 const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
 const money=x=>'£'+fmt(x);
 const field=(k,label,extra='')=>'<label class="cc-field">'+label+'<input data-lot="'+k+'" type="number" inputmode="decimal" step="any" value="'+esc(v[k])+'" '+extra+'></label>';
 const select=(k,label,arr)=>'<label class="cc-field">'+label+'<select data-lot="'+k+'">'+opts(arr,v[k])+'</select></label>';
 const ccys=[['GBP','GBP (£)'],['USD','USD ($)'],['USC','US cents (USC)'],['EUR','EUR (€)'],['JPY','JPY (¥)'],['AUD','AUD'],['CAD','CAD'],['CHF','CHF'],['OTHER','Other (enter conversion)']];
 // A broker's volume rules, conversion, tick values and costs belong to
 // one symbol. Keep them for the same market, never silently borrow gold's
 // example for another instrument or carry another instrument's settings.
 function resetMarket(sym,preset){
  clearTimeout(fxTimer);autoFXTried=false;symbolDirty=false;
  const account={equity:v.equity,riskPct:v.riskPct,accountCcy:'GBP'};
  v={...defaults(),...account};
  if(preset==='custom')v={...v,preset:'custom',symbol:sym,pipSize:'',contract:'',min:'',step:'',profitCcy:'OTHER',fx:'',spread:'',verified:false};
 }
 function selectMarket(x){
  if(opened)return;
  opened=true;if(x?.sym&&x.sym!=='XAUUSD')resetMarket(x.sym,'custom');
  else if(x&&C.finite(x.spread))v.spread=String(x.spread);
 }
 function fromPlan(d){
  if(symbolDirty||v.symbol!==d.sym)resetMarket(d.sym,d.sym==='XAUUSD'?'gold':'custom');
  // Same-symbol custom and gold setups retain their entered specs, even if
  // incomplete. A blank spec is not permission to fill in an example.
  v={...v,stopMode:'prices',entry:d.entry,stop:d.stop,spread:d.spread,equity:d.account||v.equity,riskPct:d.riskPct||v.riskPct};
  opened=true;
 }
 function html(x){
  selectMarket(x);v.accountCcy='GBP';if(v.fxAt&&Date.now()/1000-v.fxAt>900){v.fx='';v.fxAt=null;v.fxNote='Chart FX snapshot expired. Refresh or enter an assumption.';}const same=v.accountCcy===v.profitCcy&&v.accountCcy!=='OTHER',tick=v.method==='tick';
  return '<div class="cc-intro"><h3>Lot size calculator</h3><p>Enter your account equity, risk and stop. The result rounds down to an available lot size using the broker inputs below. No order is placed.</p></div>'+
   '<div class="cc-grid">'+(v.preset==='gold'?'<div class="cc-wide">'+select('preset','Instrument',[['gold','Gold (XAUUSD)'],['custom','Custom symbol']])+'</div>':select('preset','Instrument',[['gold','Gold (XAUUSD)'],['custom','Custom symbol']])+'<label class="cc-field">Symbol<input data-lot="symbol" maxlength="20" value="'+esc(v.symbol)+'"></label>')+
   '<div class="cc-field">Account currency <b>GBP (£)</b><small>All cash and profit shown in pounds</small></div>'+field('equity','Account equity (£)','min="0" placeholder="e.g. 1000"')+field('riskPct','Risk per trade (%)','min="0" max="100" placeholder="Enter your risk"')+
   select('stopMode','Stop input',[['pips','Pips'],['price','Price distance'],['prices','Entry + SL']])+
   (v.stopMode==='prices'?field('entry','Entry price','min="0"')+field('stop','Stop-loss price','min="0"'):field('distance',v.stopMode==='pips'?'Stop (number of pips)':'Stop distance (price units)','min="0"'))+
   (v.stopMode==='pips'?field('pipSize','Price value of 1 pip','min="0"'):'')+'</div>'+
   (v.stopMode==='pips'&&v.preset==='gold'?'<p class="cc-caption">Hazway uses $0.10 per gold pip; some brokers count $0.01. A $10 move is 100 Hazway pips or 1,000 smaller pips. Confirm your convention.</p><div class="cc-actions cc-pip-actions"><button type="button" class="sec" data-pip=".1">Hazway $0.10</button><button type="button" class="sec" data-pip=".01">Smaller $0.01</button></div>':'')+
   (!tick?'<div class="cc-grid">'+(v.preset==='gold'?'<div class="cc-field">Market quote currency <b>USD</b><small>Gold price only, not your account</small></div>':select('profitCcy','Market settlement currency',ccys))+(same?'<div class="cc-field">FX conversion <b>1.000000</b><small>Same currency</small></div>':field('fx',v.profitCcy==='OTHER'?'GBP per settlement currency':'GBP per '+esc(v.profitCcy),'min="0" placeholder="Enter conversion"'))+'</div>':'')+
   (!tick&&!same&&((v.accountCcy==='GBP'&&v.profitCcy==='USD')||(v.accountCcy==='USD'&&v.profitCcy==='GBP'))?'<button class="sec cc-action" id="lotUseFx" type="button">Use latest GBP/USD chart price</button>':'')+
   '<p id="lotFxNote" class="cc-caption">'+esc(v.fxNote)+'</p><div id="lotResult" aria-live="polite"></div>'+
   '<details class="cc-detail" id="lotSpecs"><summary>Broker specifications &amp; costs</summary><p class="note">'+(v.preset==='gold'?'Standard gold example: 100 troy oz per lot and 0.01 minimum. Volume increment is an assumption until checked. <a href="https://www.vantagemarkets.com/media/vantage-precious-metals-trading-symbols-spreads-and-contract-details/" target="_blank" rel="noopener noreferrer">Vantage published specification</a>. ':'Enter this specific instrument’s broker settings; gold assumptions are not applied. ')+'For your exact symbol, in MT5 open Market Watch → Specification; use the broker values.</p>'+
   '<div class="cc-grid">'+select('method','Value calculation',[['contract','Linear contract × FX conversion'],['tick','MT5 loss tick value (£)']])+
   (tick?field('tickSize','Trade tick size','min="0"')+field('tickLoss','Loss tick value per lot (£)','min="0"'):field('contract','Contract units per lot','min="0"'))+
   field('min','Minimum lot','min="0"')+field('step','Volume increment','min="0"')+field('max','Maximum lot (optional)','min="0"')+
   field('spread','Extra spread (price units)','min="0"')+field('slippage','Slippage buffer (price units)','min="0"')+field('commission','Round-trip commission per lot (£)','min="0"')+'</div>'+
   '<p class="note">For executable entry and stop quotes, do not count the spread twice. The default gold spread is only a chart estimate, not your current broker spread. Enter actual costs or zero if not applicable.</p><label class="cc-check"><input type="checkbox" data-lot="verified"'+(v.verified?' checked':'')+'> I checked these contract and volume inputs in my broker specification.</label></details>'+
   '<p class="note">An estimate, not a guarantee: gaps, execution, commission, financing and currency conversion can change the loss. This does not test available margin or broker approval. Real trading is not enabled by the calculator.</p>';
 }
 function bind(root,rerender){
  const q=s=>root.querySelector(s);
  function read(){root.querySelectorAll('[data-lot]').forEach(n=>{v[n.dataset.lot]=n.type==='checkbox'?n.checked:n.value});}
  function calculate(){
   const same=v.accountCcy===v.profitCcy&&v.accountCcy!=='OTHER',p=symbolDirty||!v.symbol.trim()?{ok:false,error:'Confirm the custom symbol and enter its broker specifications.'}:C.lotSize({...v,fx:same?1:v.fx}),box=q('#lotResult'),mini=q('#lotMini');if(mini)mini.textContent=p.ok?(p.belowMinimum?'0.00 lots · below minimum':vol(p.lots)+' lots · £'+fmt(p.risk)+' est. loss'):'— lots · enter risk and stop';
   if(!p.ok){box.innerHTML='<div class="lot-answer lot-empty"><small>Estimated size</small><b>— lots</b><p>'+esc(p.error)+'</p></div>';return}
   const spec=v.verified?'Broker values entered and checked by you.':'Example / unverified broker settings. Open specifications to check them.';
   box.innerHTML='<div class="lot-answer '+(p.belowMinimum?'lot-no':'')+'"><small>Estimated size within your risk budget</small><b>'+vol(p.lots)+' <span>lots</span></b>'+
    (p.belowMinimum?'<p><strong>Below the broker minimum.</strong> Do not round up; '+vol(+v.min)+' lot would exceed your risk budget.</p>':'<p>Rounded down using the entered increment. '+esc(spec)+'</p>')+
    '<div class="lot-figures"><div><small>Risk budget</small><strong>'+money(p.budget)+'</strong></div><div><small>Estimated loss at stop</small><strong>'+money(p.risk)+' · '+fmt(p.riskPct,2)+'%</strong></div><div><small>Risk at minimum lot</small><strong>'+money(p.minRisk)+' · '+fmt(p.minRiskPct,2)+'%</strong></div><div><small>Stop + cost distance</small><strong>'+fmt(p.effective,4)+'</strong></div></div>'+
    '<p class="cc-caption">Raw calculated size '+vol(p.raw)+' lots. '+esc(spec)+'</p></div>';
  }
  root.oninput=e=>{
   if(!e.target.matches('[data-lot]'))return;
   if(e.target.dataset.lot==='symbol'&&e.target.value!==v.symbol)symbolDirty=true;
   if(e.target.dataset.lot==='fx'){v.fxNote='Manual FX assumption.';v.fxAt=null;clearTimeout(fxTimer);}
   if(['contract','min','step','max','tickSize','tickLoss','symbol'].includes(e.target.dataset.lot)){v.verified=false;const c=q('[data-lot=verified]');if(c)c.checked=false;}
   read();q('#lotFxNote').textContent=v.fxNote;calculate();
  };
  root.onchange=e=>{
   const k=e.target.dataset.lot;if(!k)return;read();
   if(k==='preset'){resetMarket(v.preset==='gold'?'XAUUSD':'',v.preset);rerender();return;}
   if(k==='symbol'&&symbolDirty){resetMarket(v.symbol.trim(),'custom');rerender();return;}
   if(['accountCcy','profitCcy'].includes(k)){v.fx='';v.fxAt=null;v.fxNote='';clearTimeout(fxTimer);rerender();return;}
   if(k==='method'){v.verified=false;rerender();q('#lotSpecs').open=true;return;}
   if(k==='stopMode'){rerender();return;}
   calculate();
  };
  root.querySelectorAll('[data-pip]').forEach(b=>b.onclick=()=>{read();v.pipSize=b.dataset.pip;q('[data-lot=pipSize]').value=v.pipSize;calculate();});
  q('#lotUseFx')?.addEventListener('click',async()=>{
   const button=q('#lotUseFx'),account=v.accountCcy,profit=v.profitCcy,priorFx=v.fx;button.disabled=true;q('#lotFxNote').textContent='Loading the latest chart snapshot…';
   try{const res=await fetch('/quant/quotes',{cache:'no-store',credentials:'same-origin'});if(!res.ok)throw Error('FX quote unavailable.');const data=await res.json(),a=data.GBPUSD,age=Date.now()/1000-Number(a?.time);
    if(!C.finite(a?.price)||+a.price<=0||!C.finite(a?.time)||age>900||age<-60)throw Error('No recent GBP/USD chart quote. Enter an exchange-rate assumption manually.');
    if(!button.isConnected||v.accountCcy!==account||v.profitCcy!==profit||v.fx!==priorFx)return;
    v.fx=String(account==='GBP'?1/+a.price:+a.price);v.fxAt=+a.time;v.fxNote='GBP/USD chart snapshot '+new Date(+a.time*1000).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Europe/London'})+' UK; indicative, not broker FX.';
    q('[data-lot=fx]').value=Number(v.fx).toFixed(8);v.fx=q('[data-lot=fx]').value;q('#lotFxNote').textContent=v.fxNote;calculate();
    clearTimeout(fxTimer);const stamp=v.fxAt;fxTimer=setTimeout(()=>{if(v.fxAt!==stamp)return;v.fx='';v.fxAt=null;v.fxNote='Chart FX snapshot expired. Refresh or enter an assumption.';const current=document.querySelector('#coach [data-lot=fx]');if(current){current.value='';const note=document.querySelector('#coach #lotFxNote'),result=document.querySelector('#coach #lotResult');if(note)note.textContent=v.fxNote;const mini=document.querySelector('#lotMini');if(mini)mini.textContent='— lots · FX expired';if(result)result.innerHTML='<div class="lot-answer lot-empty"><small>Estimated size</small><b>— lots</b><p>Chart FX expired. Refresh or enter an assumption.</p></div>';}},Math.max(10,(901-age)*1000));
   }catch(e){if(button.isConnected)q('#lotFxNote').textContent=e.message;}finally{if(button.isConnected)button.disabled=false;}
  });
  calculate();
  if(!autoFXTried&&v.fx===''&&q('#lotUseFx')){autoFXTried=true;q('#lotUseFx').click();}
 }
 return {html,bind,fromPlan};
})();
