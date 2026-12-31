/* A quiet, read-only overview of the last completed scan. Not a trading engine.
   Every value comes from the scanner payload; a shortlist score is not a probability. */
(function(root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.HazwayOverview = api;
})(typeof self !== 'undefined' ? self : this, function() {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const finite = n => n != null && Number.isFinite(Number(n));
  const rr = n => finite(n) ? (Number(n) > 0 ? '+' : '') + Number(n).toFixed(2) + 'R' : '—';
  const gbp = n => finite(n) ? new Intl.NumberFormat('en-GB',{style:'currency',currency:'GBP'}).format(Number(n)) : '—';
  const paperCash = (r,p) => finite(r)&&finite(p.per_r)?gbp(+r*+p.per_r):'—';
  const num = n => finite(n) ? Number(n).toLocaleString('en-GB') : '—';
  const ageText = age => age == null ? 'Unknown' : age < 60 ? Math.floor(age) + 's ago' : Math.floor(age / 60) + 'm ago';
  const feeds = {stream:'Streaming',poll:'Polled',delayed:'Delayed',shut:'Market closed',stale:'Stale price',missing:'No price'};
  function status(d, now, offline = false) {
    const age = finite(d.ts) && Number(d.ts) > 0 ? Math.max(0, now - Number(d.ts)) : null;
    const late = age == null || age > Math.max(90, 2 * (Number(d.every) || 60) + 15);
    const focus = d.gold_mode ? (d.markets || []).find(m => m.s === 'XAUUSD') : null;
    const feed = focus?.feed;
    const realEnabled = !!(d.auto_live && d.rules?.live);
    const mode = realEnabled ? 'Real-money permission on' : 'Real-money orders off';
    let name = 'Watching', tone = 'ok', reason = 'Last completed scan; waiting for a valid entry.';
    if (offline) { name = 'Disconnected'; tone = 'warn'; reason = 'Showing the last received snapshot. Reconnecting automatically.'; }
    else if (!d.ready || d.error || late) { name = 'Scan delayed'; tone = 'warn'; reason = 'Last completed scan is out of date. Do not treat these results as current.'; }
    else if (d.kill?.on || d.paused) { name = 'Paused'; tone = 'warn'; reason = 'New entries are paused.'; }
    else if (!d.news?.ok) { name = 'News check pending'; tone = 'warn'; reason = 'New entries are blocked until the calendar is verified.'; }
    else if (feed === 'shut' || (d.gold_mode && d.gold?.shut)) { name = 'Market closed'; tone = 'neutral'; reason = d.gold?.shut || 'Gold is not tradeable on its feed.'; }
    else if (d.gold_mode && (!feed || !['stream','poll'].includes(feed))) { name = 'Price feed issue'; tone = 'warn'; reason = 'Gold price is missing, stale or delayed.'; }
    else if (!d.session?.open) { name = 'Outside main session'; tone = 'neutral'; reason = 'Strategies may have their own trading hours.'; }
    else if ((d.verdicts || []).some(v => v.pass)) { name = 'Setup cleared checks'; reason = 'A setup passed the last scan; this does not mean an order filled.'; }
    else if ((d.paper_open || []).length) { name = 'Monitoring open paper trade'; reason = 'No new setup cleared the latest scan.'; }
    return {name,tone,reason,age,late,mode,feed:focus ? feeds[feed] || 'Unknown' : d.gold_mode ? 'Unknown' : (finite(d.feed?.stream) ? num(d.feed.stream) + ' streaming' : 'Unknown'),realEnabled};
  }
  function signalCoverage(d, now, offline) {
    const c=d.signal_coverage;
    if(offline || !c || !['armed','unarmed'].includes(c.state) ||
       !Number.isFinite(c.sampled_at) || now-c.sampled_at<0 || now-c.sampled_at>180 ||
       !Number.isInteger(c.armed) || c.armed<0 || !Number.isInteger(c.detected) || c.detected<0 ||
       !['ASIA','LONDON','OVERLAP','NEW YORK'].includes(c.session)) return 'Signal Bot coverage not currently measured';
    if(c.armed===0) return 'Signal Bot · '+c.session+' · no armed strategies; Gold Auto is separate'+(c.policy?.reason?' · '+c.policy.reason:'')+' · All-session research continues independently';
    return 'Signal Bot · '+c.session+' · '+c.armed+' armed · '+c.detected+' detected; Gold Auto is separate';
  }
  function renderParts(d, now, offline) {
    const s = status(d,now,offline), p = d.paper || {}, r = d.risk || {};
    const cards = [...(d.longs || []), ...(d.shorts || [])].sort((a,b) => Number(!!b.verdict?.pass)-Number(!!a.verdict?.pass) || (b.score||0)-(a.score||0)).slice(0,6);
    const gold = d.gold, strategies = (gold?.core || []);
    const pending = d.private && !d.auto && (d.ideas || []).length;
    const item = c => {
      const v=c.verdict || {}, tone = v.pass ? 'up' : 'mute';
      return '<button class="ovCandidate" data-card="'+esc(c.s)+'" type="button"><span><b>'+esc(c.s)+' <em class="'+(c.side==='BUY'?'up':'dn')+'">'+esc(c.side)+'</em></b><small>'+esc(v.why || c.wait || 'No entry result')+'</small></span><span><b class="'+tone+'">'+(v.pass?'Passed':'Held')+'</b><small>Rank '+num(c.score)+'</small></span></button>';
    };
    const strategy = c => '<li><div><b>'+esc(String(c.name||'').replace(/^Gold /,''))+'</b><small>'+esc(c.wait || 'No observation yet')+'</small></div><span>'+((c.open||[]).length ? '<b>'+esc(c.open.length)+' open</b><small>Paper</small>' : '<small>'+num(c.n)+' closed</small>')+'</span></li>';
    const summary = '<div class="ovHero"><div><span class="ovEyebrow">'+(d.gold_mode?'XAUUSD · GOLD DESK':'MULTI-MARKET DESK')+'</span><h1><i class="ovDot '+s.tone+'" aria-hidden="true"></i>'+esc(s.name)+'</h1><p>'+esc(s.reason)+'</p></div><div class="ovMeta"><span><small>Price feed</small><b>'+esc(s.feed)+'</b></span><span><small>Last scan</small><b>'+esc(ageText(s.age))+'</b></span><span><small>Execution</small><b>'+esc(s.mode)+'</b></span></div><div class="ovLinks"><a href="/scanner#workspace-chart" data-tab="workspace-chart" class="btn ovPrimary">Open HazView ↗</a><button type="button" data-tab="auto" class="btn">Trade details</button>'+(pending?'<button type="button" data-tab="auto" class="btn">'+num(pending)+' awaiting approval</button>':'')+'</div></div>'+
      '<div class="ovKpis"><div><small>Paper balance</small><b>'+(finite(p.balance)?'£'+Number(p.balance).toLocaleString('en-GB',{maximumFractionDigits:2,minimumFractionDigits:2}):'—')+'</b></div><div><small>Paper closed today</small><b>'+paperCash(d.today_r,p)+'</b><small>'+rr(d.today_r)+'</small></div><div><small>Open paper</small><b>'+num(r.open ?? d.paper_open?.length)+'</b></div><div><small>Paper open P&L</small><b class="'+(Number(p.open_r)>0?'up':Number(p.open_r)<0?'dn':'')+'">'+paperCash(p.open_r,p)+'</b><small>'+rr(p.open_r)+'</small></div></div>';
    const details = '<div class="ovGrid"><section class="box ovSection"><div class="ovTitle"><h2>Latest scan</h2><span>'+num(d.count?.scored)+' markets</span></div><p class="ovNote">Screening rank is not a win rate. Held setups are not trade calls.</p><p class="ovNote">'+esc(signalCoverage(d,now,offline))+'</p>'+(cards.length?cards.map(item).join(''):'<p class="empty">No shortlisted markets in this scan.</p>')+'<button class="ovText" type="button" data-tab="markets">All market checks →</button></section>'+
      '<section class="box ovSection"><div class="ovTitle"><h2>'+(gold?'Gold strategies':'Strategy lab')+'</h2><span>Paper evidence</span></div>'+(gold?'<ul class="ovStrategies">'+strategies.map(strategy).join('')+'</ul><p class="ovNote">Strategy observations, not entry calls.'+(gold.entry_research?' '+num(gold.entry_research.closed)+' research combinations closed; not actual trades.':'')+'</p>':'<p class="empty">Review the separate strategy research and testing results.</p>')+'<a class="ovText" style="display:inline-flex;align-items:center;margin-right:18px" href="/scanner#workspace-coach" data-tab="workspace-coach">Trading coach →</a><a class="ovText" style="display:inline-flex;align-items:center;margin-right:18px" href="/scanner#workspace-lots" data-tab="workspace-lots">Lot size →</a><button class="ovText" type="button" data-tab="lab">Research and results →</button></section></div>';
    return {summary,details};
  }
  function render(d,now,offline){const p=renderParts(d,now,offline);return p.summary+p.details;}
  return {status,render,renderParts,signalCoverage};
});
