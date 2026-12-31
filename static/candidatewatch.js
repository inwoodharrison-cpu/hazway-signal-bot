// Shared interpretation of registry receipts. Registration is not evidence of a recent check.
(function(root){
  function status(g,c,now=Date.now()/1000,live=true,paused=false){
    if(!c?.watch_eligible)return 'unregistered';
    if(paused)return 'paused';
    const w=g?.watch_receipt,age=now-Number(w?.checkpoint),at=c.last_check?.at,tf=c.tf;
    if(!live||!(g?.count>0)||w?.available!==g.count||!(age>=0&&age<=180)||w.errors!==0||
       !Number.isFinite(at)||!Number.isFinite(tf)||tf<=0||at>now||now-at>tf*60+180)return 'registered';
    return 'active';
  }
  function registry(g,now=Date.now()/1000,live=true,paused=false){
    if(paused)return 'paused';
    const rows=Array.isArray(g?.candidates)?g.candidates:[],n=rows.filter(c=>status(g,c,now,live)==='active').length;
    return n>0&&n===rows.length&&rows.length===g.count?'active':n>0?'partial':'registered';
  }
  function label(value){
    return ({active:'Active paper watch',paused:'Scanner paused',unregistered:'Not registered',partial:'Partial paper watch · awaiting fresh scan',registered:'Registered · awaiting fresh scan'})[value]||'Registered · awaiting fresh scan';
  }
  function forwardLabel(c){
    const f=c?.forward;
    if(f?.state!=='recorded')return 'Forward evidence awaiting recorded data';
    const n=Number.isInteger(f.entered)?f.entered:0,nobs=Number.isInteger(f.observed)?f.observed:0;
    if(!n)return 'Forward '+f.target_pips+'p: 0 entries · '+nobs+' observations';
    const resolved=Number.isInteger(f.resolved)?f.resolved:0,hits=Number.isInteger(f.tp1_hits)?f.tp1_hits:0,
      days=Number.isInteger(f.resolved_utc_days)?f.resolved_utc_days:0;
    return 'Forward '+f.target_pips+'p: '+resolved+'/'+n+' resolved · TP1 '+hits+'/'+n+
      (Number.isFinite(f.stressed_R)?' · '+(f.stressed_R>=0?'+':'')+f.stressed_R.toFixed(2)+'R stressed':' · R not resolved')+
      ' · '+days+' resolved day'+(days===1?'':'s');
  }
  root.HazwayCandidateWatch={status,registry,label,forwardLabel};
})(globalThis);
