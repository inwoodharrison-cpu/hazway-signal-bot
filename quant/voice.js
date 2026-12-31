/* Voice call: commands run on the words as they arrive, with no trip to the AI. Only extended requests use the model. */
const Voice = (() => {
  const MARKETS = [['DXY', /\b(dxy|dollar index|the dollar)\b/], ['USDJPY', /\b(dollar[ -]?yen|usd[ /]?jpy|the yen)\b/], ['EURUSD', /\b(euro([ -]?dollar)?|eur[ /]?usd|fibre)\b/], ['GBPUSD', /\b(pound([ -]?dollar)?|gbp[ /]?usd|cable|sterling)\b/], ['NAS100', /\b(nas ?daq|nas(100| 100)?|us ?tech|nq)\b/], ['SPX500', /\b(s ?(&|and|n) ?p( ?500)?|spx(500)?|sp ?500)\b/], ['US30', /\b(dow( jones)?|us ?30)\b/], ['US2000', /\b(russell|us ?2000)\b/], ['GER40', /\b(dax|ger(many)? ?40|german index)\b/], ['UK100', /\b(footsie|ftse|uk ?100)\b/], ['XAGUSD', /\b(silver|xag(usd)?)\b/], ['XAUUSD', /\b(gold|xau(usd)?)\b/], ['USOIL', /\b(oil|crude|wti)\b/], ['BTCUSD', /\b(bit ?coin|btc)\b/], ['ETHUSD', /\b(ethereum|ether|eth)\b/]];
  const TF = [['1m', /\b(1|one)[ -]?(minute|min|m)\b/], ['5m', /\b(5|five)[ -]?(minutes?|mins?|m)\b/], ['15m', /\b(15|fifteen)[ -]?(minutes?|mins?|m)\b|\b(on|to) the (15|fifteen)\b(?! ?(ema|sma))/], ['30m', /\b(30|thirty)[ -]?(minutes?|mins?|m)\b/], ['4h', /\b(4|four|for)[ -]?(hours?|hr|h)\b/], ['1h', /(?<!\b(4|four|for)[ -])\b((1|one|an)[ -]?)?(hourly|hour|1h)\b/], ['1D', /\b(daily|(1|one) day|day chart)\b/], ['1W', /\b(weekly|(1|one) week|week chart)\b/]];
  const KIND = [['order_block', /\border ?blocks?\b|\bob'?s?\b/], ['fvg', /\b(fair ?value ?gaps?|fvgs?|imbalances?|gaps?)\b/], ['day_week,liquidity', /\b(key levels?|support( and |,? ?& ?)resistance|important levels|levels)\b(?! at)/], ['liquidity', /\b(liquidity|equal (highs?|lows?)|stops above|stops below)\b/], ['structure', /\b(market structure|structure|break of structure|bos)\b/], ['sessions', /\b(sessions?|asian? range|london open|new york open|kill ?zones?)\b/], ['swings', /\b(swing (highs?|lows?|points?)|highs and lows)\b/], ['day_week', /\b(previous day|yesterday'?s|last week'?s?) (high|low|levels?)\b/]];
  const WORDS = { order_block: 'order blocks', fvg: 'gaps', 'day_week,liquidity': 'key levels', liquidity: 'liquidity', structure: 'structure', sessions: 'sessions', swings: 'swing points', day_week: 'day and week levels' };
  const ASK = /\b(build|write|create|code|backtest|back test|strategy|why|how|what|should|explain|tell me|fix|make (me )?(a|an))\b/;
  const REMOVE = /\b(remove|delete|hide|clear|take (off|away)|get rid of|turn off)\b[^.]{0,24}$/;
  const num = s => +String(s).replace(/,/g, '');
  /* every command found in the words, in the order spoken */
  function parse(text) {
    const t = ' ' + text.toLowerCase().replace(/[.?!]+(\s|$)/g, ' ').replace(/\s+/g, ' ') + ' ', out = [], asking = ASK.test(t);
    const add = (re, fn) => { for (const m of t.matchAll(new RegExp(re.source, 'g'))) out.push({ at: m.index, ...fn(m, t.slice(0, m.index)) }); };
    for (const [k, re] of MARKETS) add(re, () => ({ kind: 'sym', arg: k, say: MK[k].name }));
    for (const [k, re] of TF) add(re, () => ({ kind: 'tf', arg: k, say: k }));
    add(/\b(heikin|heiken)[ -]?ashi\b/, () => ({ kind: 'style', arg: 'heikin', say: 'Heikin Ashi' })); add(/\bline chart\b/, () => ({ kind: 'style', arg: 'line', say: 'line chart' })); add(/\b(candle ?stick|candles( chart)?|candle chart)\b/, () => ({ kind: 'style', arg: 'candles', say: 'candles' })); add(/\bbar chart\b/, () => ({ kind: 'style', arg: 'bars', say: 'bars' })); add(/\barea chart\b/, () => ({ kind: 'style', arg: 'area', say: 'area chart' })); add(/\b(one|two|four|1|2|4) charts?\b/, m => ({ kind: 'layout', arg: { one: 1, two: 2, four: 4 }[m[1]] || +m[1], say: m[0] }));
    add(/\bzoom (right )?(in|out)\b/, m => ({ kind: 'zoom', arg: m[2], say: 'zoom ' + m[2] })); add(/\b(go|scroll|move) (back|left)\b/, () => ({ kind: 'scroll', arg: 1, say: 'back' })); add(/\b(go|scroll|move) (forward|right)\b/, () => ({ kind: 'scroll', arg: -1, say: 'forward' })); add(/\b(go to (now|the end|latest)|latest candles?|back to now)\b/, () => ({ kind: 'latest', say: 'latest candles' }));
    add(/\b(stop|end|exit|close) (the )?replay\b/, () => ({ kind: 'rend', say: 'replay off' })); add(/(?<!\b(stop|end|exit|close) (the )?)\breplay\b/, () => ({ kind: 'replay', say: 'replay' })); add(/\bpause\b/, () => ({ kind: 'pause', say: 'pause' })); add(/\b(press )?play\b/, () => ({ kind: 'play', say: 'play' })); add(/\bnext candle\b/, () => ({ kind: 'next', say: 'next candle' }));
    add(/\b(end|hang up)( the)? call\b|\bstop listening\b|\bhang up\b/, () => ({ kind: 'end', say: 'call ended' })); add(/\bundo\b( that)?/, () => ({ kind: 'undo', say: 'undone' }));
    add(/\b(clear|wipe|clean)( up)?( (the )?(chart|drawings?|everything|it all|all( of it| that)?))\b|\bremove (everything|it all|all( the)? (drawings|lines|that))\b/, () => ({ kind: 'clear', say: 'chart cleared' }));
    {
      for (const [k, re] of KIND) add(re, (m, before) => { const near = /\b(nearest|closest|next)\b[^,]{0,18}$/.test(before), side = /\b(sell|bearish|supply)\b[^,]{0,12}$/.test(before) ? 'dn' : /\b(buy|bullish|demand)\b[^,]{0,12}$/.test(before) ? 'up' : ''; return REMOVE.test(before) ? { kind: 'drop', arg: k, say: WORDS[k] + ' removed' } : { kind: 'find', arg: k, near, side, say: (near ? 'nearest ' : '') + WORDS[k] }; });
      add(/\bfib(onacci)?s?\b/, (m, b) => REMOVE.test(b) ? { kind: 'drop', arg: 'fib', say: 'fib removed' } : { kind: 'fib', say: 'fib' });
      add(/\b(?:(\d{1,3}) ?)?(ema|sma|moving average|rsi)(?: (\d{1,3}))?\b/, (m, b) => { const n = +(m[1] || m[3]) || (m[2] === 'rsi' ? 14 : 50), ty = m[2] === 'moving average' ? 'ema' : m[2]; return { kind: REMOVE.test(b) ? 'unind' : 'ind', arg: ty + n, ty, n, say: `${n} ${ty.toUpperCase()}${REMOVE.test(b) ? ' removed' : ''}` }; });
      add(/\b(?:line|level|mark)( it)? (?:at|on) (\d[\d,]*(?:\.\d+)?)/, m => ({ kind: 'level', arg: num(m[2]), say: 'level at ' + m[2], late: true }));
    }
    return { cmds: out.sort((a, b) => a.at - b.at), asking };
  }
  let last = [];
  const mark = q => { const before = new Set(S.draws); addDraws(q.map(x => ({ ...x, by: 'ai' }))); last.push(S.draws.filter(x => !before.has(x))); };
  async function run(c,canContinue=()=>true) {
    if(!canContinue())return;
    const ch = cell().chart, sym = cell().sym;
    if (c.kind === 'sym') return setSym(c.arg,canContinue);
    if (c.kind === 'tf') return setTf(c.arg,canContinue);
    if (c.kind === 'style') { if(TV?.ui?.chartType){TV.ui.chartType(c.arg);await drawCell(cell());return;}ch.type = c.arg; $('#ctype').value = c.arg; return ch.paint(); }
    if (c.kind === 'layout') return setLayout(c.arg);
    if (c.kind === 'zoom') return ch.zoom(c.arg === 'in' ? 1.6 : .62, ch.pw);
    if (c.kind === 'scroll') { ch.off -= c.arg * ch.pw / ch.w * .6; return ch.lim(); }
    if (c.kind === 'latest') { ch.off = 6; ch.pz = 1; ch.po = 0; return ch.paint(); }
    if (c.kind === 'replay') return Rep.on ? 0 : Rep.start(); if (c.kind === 'rend') return Rep.on ? Rep.stop() : 0; if (['pause','play','next'].includes(c.kind) && !Rep.on) throw Error('Bar replay is not active.'); if (c.kind === 'pause') return Rep.pause(); if (c.kind === 'play') return Rep.go(); if (c.kind === 'next') return Rep.step(1);
    if (c.kind === 'end') return close();
    if (c.kind === 'clear') { S.draws = S.draws.filter(d => (d.sym || GOLD) !== sym); ch.notes = []; return syncDraws(); }
    if (c.kind === 'undo') { const g = new Set(last.pop() || []); S.draws = S.draws.filter(d => !g.has(d)); return syncDraws(); }
    if (c.kind === 'drop') { const ks = c.arg.split(','); S.draws = S.draws.filter(d => (d.sym || GOLD) !== sym || !(ks.includes(d.what) || d.kind === c.arg)); return syncDraws(); }
    if (c.kind === 'level') { const p = priceNow(sym); if (Math.abs(c.arg / p - 1) > .4) throw new Error('that price is far from the chart'); return mark([{ kind: 'level', p1: c.arg, t1: ch.d.t[Math.max(0, ch.n - 120)], text: fp(c.arg), what: 'mine' }]); }
    const tf = cell().tf, d = await series(sym, tf), n = nOf(tf, d), dg = MK[sym].dg;
    if(!canContinue())return;
    if (c.kind === 'find') { const ks = c.arg.split(','); let q = Studies.find(d, tf, n, ks, 600, dg); if (c.side) q = q.filter(x => x.color === (c.side === 'up' ? '#3cc88f' : '#f0616d')); if (c.near) { const p = d.c[n - 1], far = x => x.p2 != null && p <= Math.max(x.p1, x.p2) && p >= Math.min(x.p1, x.p2) ? 0 : Math.min(Math.abs(x.p1 - p), Math.abs((x.p2 ?? x.p1) - p)); q = q.sort((a, b) => far(a) - far(b)).slice(0, 1); } if (!q.length) throw new Error('none found on this chart'); S.draws = S.draws.filter(x => (x.sym || GOLD) !== sym || !ks.includes(x.what)); mark(q); if (c.near) c.say += ` ${fp(q[0].p1)}${q[0].p2 != null ? ' to ' + fp(q[0].p2) : ''}`; return; }
    if (c.kind === 'fib') { const pv = Studies.pivots(d, Math.max(0, n - 200), n, 8), H = pv.filter(x => x.up).sort((a, b) => b.p - a.p)[0], L = pv.filter(x => !x.up).sort((a, b) => a.p - b.p)[0]; if (!H || !L) throw new Error('no clear swing to measure'); const [a, b] = H.i < L.i ? [H, L] : [L, H]; return mark([{ kind: 'fib', t1: d.t[a.i], p1: a.p, t2: d.t[b.i], p2: b.p, what: 'fib' }]); }
    const name = `${c.n} ${c.ty.toUpperCase()}`; let s = S.scripts.find(x => x.voice === c.arg);
    if (c.kind === 'unind') { if (s) detach(s); return; }
    if (!s) { s = newScript(name, c.ty === 'rsi' ? `//@version=6\nindicator("${name}")\nplot(ta.rsi(close, ${c.n}), "${name}", color=#b69cff)\nhline(70)\nhline(30)\n` : `//@version=6\nindicator("${name}", overlay=true)\nplot(ta.${c.ty}(close, ${c.n}), "${name}", color=${c.n >= 150 ? '#eaf2f5' : c.n >= 40 ? '#d7bb80' : '#6fd3e8'}, linewidth=2)\n`); s.voice = c.arg; }
    return attach(s);
  }
  let on = false, D = null, T = null, done = new Set(), chain = Promise.resolve(), idle = 0, used = 0, wasDictating = false, speakNext = false;
  const show = (id, v) => { $('#' + id).textContent = v; };
  /* called with the words so far, as often as they change */
  let generation=0,background=null;
  const extended=t=>/\b(build|write|code|create|backtest|back test|explain|why|optimise|optimize|debug|compare|pine script|strategy)\b/i.test(t);
  async function extraTask(text){
    if(AI.busy)return show('did','AI busy. Chart commands are ready.');
    const job=background={};
    show('did','Working in chat · chart ready');
    try{
      const reply=AI.send(text,[],'(Keep the summary under 16 words. Use tools for code.)',{status:()=>{}});
      job.ctl=AI.busy;
      const m=await reply;
      if(background===job&&on)show('did',m?.err?.slice(0,130)||'Done. See chat.');
    }catch(e){if(background===job)show('did',e.message)}
    finally{if(background===job)background=null}
  }
  async function special(text,kind,canContinue=()=>true){
    for(const cmd of parse(text).cmds)if(['sym','tf'].includes(cmd.kind))await run(cmd,canContinue);
    const c=cell(),{sym,tf}=c,d=await series(sym,tf),n=nOf(tf,d),dg=MK[sym].dg;
    if(!canContinue())return 'Interrupted';
    if(n<32)throw Error('Need at least 32 candles.');
    if(kind==='best'){
      const watch=async why=>{
        const result=await quickPlan([1,-1],generation,true);
        return 'No confirmed trade · '+why+'\nWatch only · '+result;
      };
      const avg=k=>d.c.slice(n-k,n).reduce((a,b)=>a+b,0)/k;
      const side=avg(10)>avg(30)?1:-1;
      if(Math.abs(avg(10)-avg(30))<Studies.atr(d,n)*.2||(d.c[n-1]-avg(30))*side<=0)return watch('mixed trend');
      const v=levelsFor(d,n,side,sym===GOLD,+sp(sym)||0,dg);
      if(!v)return watch('no trend-side swing within stop rules');
      const wall=Studies.pivots(d,Math.max(0,n-100),n,3).some(p=>p.up===(side>0)&&(p.p-d.c[n-1])*side>0&&(v[2]-p.p)*side>0);
      if(wall)return watch('opposing swing before TP1');
      return quickPlan([side],generation,true);
    }
    let q;
    if(kind==='zones')q=chartZones(text,d,n,dg);
    else{
      const get=()=>S.draws.slice().reverse().find(x=>x.kind==='fib'&&(x.sym||GOLD)===sym&&x.t2<=d.t[n-1]);
      if(!get())await run({kind:'fib'},canContinue);if(!canContinue())return 'Interrupted';
      const f=get();if(!f)throw Error('Draw a Fibonacci swing first.');
      const r=/78\.6|786/.test(text)?.786:/50%|0\.5\b/.test(text)?.5:.618;
      const at=k=>f.p2+(f.p1-f.p2)*k;
      q=[{kind:'zone',p1:at(.618),p2:at(.705),what:'pocket',t1:f.t2,color:'#f1bf56',text:'Golden pocket'},
         {kind:'level',what:'fibEntry',p1:at(r),t1:f.t2,color:'#ffd16a',text:'Fib entry '+(100*r).toFixed(1)+'% · '+at(r).toFixed(dg)}];
    }
    if(!q.length)return 'No qualifying level on these candles.';
    S.draws=S.draws.filter(x=>x.sym!==sym||!q.some(y=>y.what===x.what));
    if(!S.draws.some(x=>x.paperBox&&x.sym===sym&&x.quick===tf))c.chart.off=6;
    c.chart.pz=1;c.chart.po=0;mark(q.map(x=>({...x,studyTf:tf})));
    return q.map(x=>x.text).join(' · ');
  }
  const allowed=text=>typeof Jarvis==="undefined"||!Jarvis.actionAllowed||Jarvis.actionAllowed(text);
  async function typedFast(text,canContinue=()=>true){
    if(!canContinue()||!allowed(text))return "No chart changes made.";
    if(chartRequest(text))return special(text,chartRequest(text),canContinue);
    const sides=positionIntent(text),commands=parse(text).cmds;
    if(sides.length)return typedPlan(text,sides,canContinue);
    for(const c of commands){if(!canContinue())return 'Interrupted';await run(c,canContinue)}
    return commands.map(c=>c.say).join(' · ');
  }
  function fast(text){
    return allowed(text)&&(!!chartRequest(text)||!extended(text)&&(positionIntent(text).length||parse(text).cmds.some(c=>['find','fib','ind','level','zoom','latest','tf','sym'].includes(c.kind))));
  }
  function interrupt(){
    generation++;background?.ctl?.abort();background=null;
    T?.stop();
    
    
    show('did','Listening');
  }
  async function quickPlan(sides,token,typedOnly=false){
    const c=cell(),{sym,tf}=c,d=await series(sym,tf);
    if(token!==generation||(!typedOnly&&!on)||cell()!==c||c.tf!==tf||c.sym!==sym)return;
    const n=nOf(tf,d),dg=MK[sym].dg,lines=[],rows=[];
    S.draws=S.draws.filter(x=>!(x.quick===tf&&x.sym===sym));
    for(const side of sides){
      const name=side>0?'Long':'Short',color=side>0?'#44d9b2':'#ff8289';
      const values=levelsFor(d,n,side,sym===GOLD,+sp(sym)||0,dg);
      if(!values){rows.push(name+' · '+(n<32?'need 32 bars':sym===GOLD&&Studies.atr(d,n)*1.2>10?'stop above 100 pips':'no intact swing within 4 ATR'));continue}
      const labels=['Entry','SL','TP1','TP2'];
      rows.push(name+' · '+values.map((v,i)=>labels[i]+' '+v.toFixed(dg)).join('  '));
      values.forEach((v,i)=>lines.push({kind:'level',paperBox:name,quick:tf,t1:d.t[n-1],p1:v,color,dash:i!==0,text:name+' '+labels[i]+' '+v.toFixed(dg)}));
    }
    if(innerWidth<861)view('chart');
    await new Promise(resolve=>requestAnimationFrame(resolve));
    c.chart.off=Math.min(c.chart.pw*.55,lines.length>4?325:172)/c.chart.w;
    c.chart.boxCount=0;c.chart.pz=1;c.chart.po=0;
    if(lines.length)mark(lines);else syncDraws();
    await new Promise(resolve=>requestAnimationFrame(resolve));
    if(lines.length&&c.chart.boxCount!==lines.length/4)throw Error('Boxes not visible. Open Chart and press Long + Short.');
    const result=sym+' · '+tfName(tf)+' · Paper · '+(n?new Date(d.t[n-1]*1000).toISOString().slice(0,16).replace('T',' ')+' UTC':'No bars')+'\n'+rows.join('\n')+'\nWait for a touch and close back through entry.';
    if(typedOnly)return result;
    show('did',result);
    T?.speak(lines.length?'Levels marked. Wait for confirmation.':'No clean setup here.');
  }
  function hear(text, final) {
    if(!on||!text.trim())return;
    if(final&&window.TVCmd&&TVCmd(text)){done=new Set();show('heard',text.trim());show('did','Done');return}
    text=text.replace(/\balong and (?:a )?short\b/ig,'a long and short').replace(/\b(fibber nachi|fibb|phib)\b/ig,'fib');
    const halt=/^(?:hey |please )?(?:stop(?: speaking| talking| now)?|quiet|wait|hold on|cancel|shush|interrupt|shut up)[.!?, ]*$/i;
    if(halt.test(text.trim())&&(final||window.speechSynthesis?.speaking)){interrupt();return}
    if(chartRequest(text)){
      if(!final)return;
      interrupt();done=new Set();show('heard',text);
      chain=chain.then(()=>special(text,chartRequest(text))).then(r=>{show('did',r);if(on)T?.speak(/^No |no qualifying swing/.test(r)?'No clean setup here.':'Levels marked.')}).catch(e=>show('did',e.message));
      return;
    }
    if(extended(text)){if(final){done=new Set();extraTask(text)}return}
    const sides=positionIntent(text.trim());
    if(window.speechSynthesis?.speaking){
      if(!sides.length&&!parse(text).cmds.length&&!/^(hey quant|wait|hold on|show me|switch to|draw|mark)\b/i.test(text.trim()))return;
      interrupt();
    }
    show('heard', text.trim()); const { cmds, asking } = parse(text), count = {};
    if(background&&(cmds.length||sides.length))interrupt();
    if(sides.length){
      if(!final)return;
      interrupt();done=new Set();
      const token=generation;
      chain=chain.then(async()=>{
        for(const c of cmds)if(['sym','tf'].includes(c.kind)&&!done.has(c.kind+':'+c.arg+':0'))await run(c);
        await quickPlan(sides,token);
      }).catch(e=>show('did',e.message));
      return;
    }
    for (const c of cmds) { const k = `${c.kind}:${c.arg ?? ''}:${c.near ? 1 : 0}${c.side || ''}`; count[k] = (count[k] || 0) + 1; const key = k + ':' + count[k]; if (done.has(key) || c.late && !final) continue; done.add(key);
      chain = chain.then(async () => { try { loom(c.kind === 'sym' || c.kind === 'tf' ? 'read' : 'draw', true); await run(c); show('did', c.say.charAt(0).toUpperCase() + c.say.slice(1)); } catch (e) { show('did', `${c.say}: ${e.message}`); } finally { loom(c.kind === 'sym' || c.kind === 'tf' ? 'read' : 'draw', false); } }); }
    if(!final)return;
    done=new Set();
    if(!cmds.length)show('did','No action taken. Try “long and short”, “mark liquidity” or “show support and resistance”.');
  }
  async function typedPlan(text,sides,canContinue=()=>true){
    for(const c of parse(text).cmds)if(['sym','tf'].includes(c.kind))await run(c,canContinue);
    if(!canContinue())return 'Interrupted';
    return quickPlan(sides,generation,true);
  }
  let processing=false,starting=false,restart=null,callEpoch=0,chatMic=false,chatDraft='',keyboardFallback=false,C=null,persistentCall=false,acceptNext=false,pendingTurns=[],previousChartRequest='',spokenReplyId=null,replyCounter=0,turnCtl=null,voiceAI=null;const spokenReplies=new Map();
  // A live microphone must not execute words spoken by Jarvis itself.
  // Match only overlapped audio to the actual spoken reply, never discard
  // an ordinary later turn simply because it refers to the same chart.
  function replyEcho(text,reply){
    const norm=t=>String(t||'').toLowerCase().replace(/[^a-z0-9' ]/g,' ').replace(/\s+/g,' ').trim();
    const heard=norm(text),said=norm(reply);if(!heard||!said)return false;
    if((' '+said+' ').includes(' '+heard+' '))return true;
    const words=heard.split(' '),ref=new Set(said.split(' '));
    return words.length>=4&&words.filter(x=>ref.has(x)).length/words.length>=.85;
  }
  function chartContext(){
    const c=cell();
    return {market:c.sym,timeframe:c.tf,indicators:(c.scripts||[]).map(id=>S.scripts.find(s=>s.id===id)?.name).filter(Boolean).slice(0,12),previous:previousChartRequest,capabilities:window.TVVoiceCatalog?.()};
  }
  const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
  function resume(epoch=callEpoch,delay=350){
    clearTimeout(restart);
    if(!on||epoch!==callEpoch||processing||starting||document.hidden)return;
    restart=setTimeout(()=>{if(on&&epoch===callEpoch&&!processing&&!document.hidden)listen()},delay);
  }
  // Explicit one-clause chart controls are supported as well as drawings.
  // Reuse actual UI handlers, not the broad keyword parser on casual questions.
  const uiClause=text=>/^(?:please )?(?:(?:zoom (?:right )?(?:in|out))|(?:go|scroll|move) (?:back|left|forward|right)|(?:go to (?:now|the end|latest)|latest candles?|back to now)|(?:(?:show|use|switch to|change to|go to) (?:the )?)?(?:heikin[ -]?ashi|line chart|candle ?stick chart|candles(?: chart)?|candle chart|bar chart|area chart)|(?:(?:show|use|switch to|change to) )?(?:one|two|four|1|2|4) charts?|(?:pause|play|next candle)(?: replay)?|(?:end|hang up)(?: the)? call|hang up|stop listening)[.!? ]*$/i.test(text.trim())&&parse(text).cmds.length>0;
  const fastClause=text=>allowed(text)&&(uiClause(text)||positionIntent(text).length||['fib-entry','best'].includes(chartRequest(text))||(!Jarvis.parse(text)&&!!chartRequest(text)));
  function prepareNext(epoch){
    if(!persistentCall||!on||epoch!==callEpoch||document.hidden||keyboardFallback)return;
    acceptNext=true;
    // Chart actions do not wait for a spoken acknowledgement before
    // accepting the next command. Preserve FIFO if a slow chart action runs.
    C.resume().catch(()=>{acceptNext=false});
  }
  async function dispatchTurn(text,epoch,ctl){
    const current=()=>on&&epoch===callEpoch&&!document.hidden&&!ctl?.signal.aborted;
    text=Jarvis.speechText?.(text)||text.trim();
    if(!text)return {text:'',chart:false};
    if(/^(?:hey |please )?(?:stop(?: speaking| talking| now)?|quiet|wait|hold on|cancel|shush|interrupt|shut up)[.!?, ]*$/i.test(text)){interrupt();return {text:'Listening',chart:true};}
    // A direction question is an explanation of the actual visible market,
    // not a request to place an order, switch markets or draw a trade box.
    const biasTalk=!/^(?:what (?:does|is|are)|explain|define|how)\b/i.test(text)&&/\b(bullish|bearish|market bias|trend direction|uptrend|downtrend)\b/i.test(text)&&
      !/\b(draw|mark|plot|add|remove|clear|switch|change|place|buy|sell|enter|execute)\b/i.test(text)&&
      /\b(we|it|chart|market|looking|bias|trend direction|uptrend|downtrend)\b/i.test(text);
    if(biasTalk&&typeof siteChartSnapshot==='function'){
      const snap=siteChartSnapshot(),b=snap?.bias;
      if(b){
        const stale=!snap.replay&&Date.now()/1000-b.at>Math.max(180,snap.timeframe*60*3);
        const reply=b.direction==='unknown'?b.reason:('The '+snap.market+' '+tfName(snap.timeframe)+' '+(snap.replay?'replay chart':'chart')+' looks '+b.direction+' on confirmed candles. '+b.reason+(stale?' The last confirmed candle is not current.':'')+' This is a chart read, not a trade signal.');
        const ch=chat();ch.msgs.push({id:uid(),role:'u',text},{id:uid(),role:'a',text:reply,steps:[],cards:[]});saveChat(ch);paintChat();paintDock();
        return {text:reply,chart:false};
      }
    }
    let action=null;
    // Validate the entire utterance as a single ordered chart plan before
    // any local drawing/navigation shortcut can consume only its first clause.
    if(Jarvis.splitCommands?.(text)?.length>1){
      const plan=await Jarvis.planCompound(text,{fast:fastClause,context:chartContext(),signal:ctl?.signal});
      if(!current())return {text:'',chart:true};
      if(plan?.error)return {text:plan.error,chart:true};
      if(plan)action=()=>Jarvis.executeCompound(plan,{runFast:typedFast,canContinue:current});
    }else if(allowed(text)){
      if(Jarvis.classifyClause){
        const p=Jarvis.classifyClause(text,{fast:fastClause});
        if(p)action=()=>Jarvis.executeCompound({plans:[p]},{runFast:typedFast,canContinue:current});
      }else {
        const steps=Jarvis.parse?.(text);
        if(window.TVBasicPriority?.(text)&&Jarvis.performVoiceCommands)action=()=>Jarvis.performVoiceCommands([text]);
        else if(positionIntent(text).length||chartRequest(text))action=()=>typedFast(text);
        else if(steps)action=async()=>{const r=await Jarvis.perform(steps);return [r.head,...r.lines].join('\n')};
        else if(fast(text))action=()=>typedFast(text);
      }
      if(!action&&Jarvis.translatePlan){
        const plan=await Jarvis.translatePlan(text,{fast:fastClause,context:chartContext(),signal:ctl?.signal});
        if(!current())return {text:'',chart:true};
        if(plan){if(Jarvis.classifyClause){const mapped=plan.map(t=>Jarvis.classifyClause(t,{fast:fastClause}));if(mapped.every(Boolean))action=()=>Jarvis.executeCompound({plans:mapped},{runFast:typedFast,canContinue:current});}else action=()=>Jarvis.performVoiceCommands(plan);}
      }
    }
    if(action){
      prepareNext(epoch);
      const ch=chat(),msg={id:uid(),role:'a',text:'Updating chart…',steps:[],cards:[]};
      ch.msgs.push({id:uid(),role:'u',text},msg);paintChat();
      try{msg.text=await action()||'Chart updated.';if(!/^Stopped at|^No chart changes|did not work|^Nothing/.test(msg.text))lastDone=Date.now();if(current()&&!/^Stopped at|^No chart changes/.test(msg.text))previousChartRequest=text.slice(0,300);}catch(e){msg.text='That did not work: '+e.message}
      saveChat(ch);paintChat();paintDock();return {text:msg.text,chart:true};
    }
    // An explicit action that could not be translated gets a factual on-screen
    // status, not a spoken chatbot answer promising an unperformed change.
    if(allowed(text)&&/^(?:(?:please|right|now) )?(?:(?:can|could|would|will) you )?(?:draw|mark|plot|highlight|clear|remove|hide|add|switch|change|go to|open|close|zoom|enable|disable|lock|unlock|select|use)\b/i.test(text)){
      return {text:Date.now()-lastDone<20000?'I did not catch that last bit as a separate command, so I changed nothing. What I just did is still on the chart.':'No chart change was made. That action could not be matched to a chart control.',chart:true};
    }
    for(let i=0;AI.busy&&i<180&&current();i++)await wait(500);
    if(!current())return {text:'',chart:true};
    if(AI.busy)return {text:'Chat is still busy. Please try again.',chart:false};
    const reply=AI.send(text,[],'',{status:()=>{}}),owned=voiceAI=AI.busy;
    try{const msg=await reply;return {text:msg?.err||msg?.text||'See chat.',chart:false}}
    finally{if(voiceAI===owned)voiceAI=null}
  }
  async function finalTurn(text){
    text=String(text||'').trim();
    if(!on||!text||document.hidden)return;
    if(/^(?:please )?(?:hang up|end (?:the )?call|stop listening)[.!? ]*$/i.test(text)){close();return;}
    if(processing){
      if(!persistentCall)return;
      const correction=/^(?:no[, ]+|actually[, ]+|(?:stop(?: that| talking| speaking)?|wait|hold on|cancel(?: that)?|forget that|instead)(?:[,. ]+)|(?:do this instead|do that instead)[,. ]*)(.*)$/i.exec(text);
      const pureStop=/^(?:stop(?: now| that| talking| speaking)?|wait|hold on|cancel(?: that)?|forget that|quiet|interrupt)[.!? ]*$/i.test(text);
      const next=correction?.[1]?.replace(/^(?:actually|instead|now|just|please)[, ]+/i,'').trim();
      const localAction=!!(voiceAI&&Jarvis.classifyClause?.(text,{fast:fastClause}));
      if(correction||pureStop||localAction){
        pendingTurns=[];if(!pureStop&&(next||localAction))pendingTurns.unshift(next||text);
        if(voiceAI&&AI.busy===voiceAI)AI.stop?.();
        interrupt();turnCtl?.abort();
        C.resume().catch(()=>{});
      }else if(pendingTurns.length<8){pendingTurns.push(text);if(acceptNext)C.resume().catch(()=>{});}
      return;
    }
    const epoch=callEpoch,ctl=turnCtl=new AbortController();processing=true;acceptNext=persistentCall;clearTimeout(restart);clearTimeout(idle);
    $('#ctext').value='';const corrected=Jarvis.speechText?.(text)||text;show('heard',corrected!==text?text+' → '+corrected:text);show('cstate','Working');show('did','Working…');
    let quick=false;
    try{
      const result=await Promise.race([dispatchTurn(text,epoch,ctl),new Promise(resolve=>ctl.signal.addEventListener('abort',()=>resolve(null),{once:true}))]);
      if(!on||epoch!==callEpoch||ctl.signal.aborted||!result)return;
      quick=!!result.chart;
      show('did',result.text);
      if(!quick){
        // Never cut off an instruction begun while Jarvis was thinking.
        // A follow-up takes priority over reading the preceding answer aloud.
        if(persistentCall&&C?.hasPending){
          for(let i=0;i<100&&on&&epoch===callEpoch&&!pendingTurns.length&&C.hasPending();i++)await wait(50);
        }
        if(!on||epoch!==callEpoch)return;
        if(!pendingTurns.length&&!(persistentCall&&C?.hasPending?.())){
          const reply=result.text?.replace(/[*_#`]/g,'').slice(0,800);
          const interruptible=!!(persistentCall&&C?.canInterrupt?.()&&reply&&reply!=='Listening');
          acceptNext=interruptible;
          if(persistentCall&&!interruptible)C?.pause(true);
          const replyId=interruptible?++replyCounter:null;
          if(interruptible){spokenReplyId=replyId;spokenReplies.set(replyId,reply);while(spokenReplies.size>6)spokenReplies.delete(spokenReplies.keys().next().value);C.setReplying(replyId)}
          show('cstate',interruptible?'Replying · listening':'Replying');
          try{if(reply&&reply!=='Listening')await T?.speak(reply)}
          finally{if(epoch===callEpoch&&spokenReplyId===replyId){spokenReplyId=null;C?.setReplying?.(null)}}
        }
      }
    }catch(e){if(on&&epoch===callEpoch)show('did',e.message)}
    finally{
      if(epoch===callEpoch){
        processing=false;acceptNext=false;
        if(on){
          const next=pendingTurns.shift();
          if(next){finalTurn(next);}
          else if((persistentCall||D)&&!keyboardFallback){show('cstate','Listening again…');resume(epoch,quick?0:persistentCall?120:350);}
          else typed('Use your keyboard mic');
        }
      }
    }
  }
  async function listen(){
    if(!on||processing||starting||document.hidden||(!persistentCall&&!D))return false;
    starting=true;keyboardFallback=false;const epoch=callEpoch;let again=false;
    try{
      const ok=persistentCall?await C.resume():await D.start();
      if(ok===false){
        // A deliberate tab pause may cancel an outstanding async resume.
        // Keep the call open; retry only after the page becomes visible.
        if(persistentCall&&C?.active?.()&&!keyboardFallback){again=true;return false;}
        throw Object.assign(Error('Microphone interrupted'),{code:'interrupted'});
      }
      if(on&&callEpoch===epoch&&!document.hidden){show('cstate','Listening');$('#call').classList.remove('off');$('#ctext').hidden=true}
    }catch(e){if(on&&epoch===callEpoch&&!document.hidden)typed(e.code==='not_granted'?'The microphone was not allowed':'Microphone interrupted. Tap to retry.')}
    finally{if(epoch===callEpoch){starting=false;if(again&&!document.hidden&&!keyboardFallback)resume(epoch,120)}}
    return true;
  }
  function callDetails(expand){
    const panel=$('#call'),details=$('#callDetails'),button=$('#callExpand');
    if(!panel||!details||!button)return;
    panel.dataset.expanded=String(!!expand);details.hidden=!expand;
    button.setAttribute?.('aria-expanded',String(!!expand));button.setAttribute?.('aria-label',expand?'Hide call details':'Show call details');
    $('#cstate')?.setAttribute?.('aria-expanded',String(!!expand));
    if(expand&&$('#callFeed'))$('#callFeed').textContent='Chart: '+($('#lstat b')?.textContent||'Connecting');
  }
  function compactCall(){return innerWidth<861||(innerWidth<1001&&window.matchMedia?.('(pointer: coarse)').matches)}
  function typed(why){keyboardFallback=true;callDetails(true);$('#call').classList.add('off');show('cstate',why);$('#ctext').hidden=false;}
  async function startPersistent(epoch){
    persistentCall=true;starting=true;keyboardFallback=false;$('#ctext').hidden=true;show('cstate','Connecting microphone');
    try{
      const ok=await C.startCall();
      if(!on||epoch!==callEpoch)return;
      if(!ok)throw Error('Microphone interrupted');
      show('cstate','Listening');$('#call').classList.remove('off');
    }catch(e){
      if(!on||epoch!==callEpoch)return;
      persistentCall=false;
      // If permission was explicitly refused, do not surprise the user with
      // another microphone prompt. Older browsers can still use native speech.
      if(e.name==='NotAllowedError'||e.name==='PermissionDeniedError')typed('Microphone permission denied. Tap to retry.');
      else if(D){starting=false;listen()}else typed('Microphone unavailable. Tap to retry.');
    }finally{if(epoch===callEpoch)starting=false}
  }
  /* Message-box dictation: tap the mic by the box, watch the words appear while the level bar moves, then press Send yourself. */
  let boxOn=false,boxBase='',boxCtx=null,boxStream=null,boxRaf=0;
  const boxSay=()=>document.querySelector('#say');
  function boxSet(partial){const t=boxSay();if(!t)return;t.value=(boxBase+' '+(partial||'')).trim();t.dispatchEvent(new Event('input',{bubbles:true}));t.scrollTop=t.scrollHeight}
  function boxStatus(msg){const b=document.querySelector('#dict');if(b){b.title=msg;b.setAttribute('aria-label',msg)}const l=document.querySelector('#dictState');if(l)l.textContent=msg}
  async function boxMeter(){
    try{
      boxStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
      boxCtx=new (window.AudioContext||window.webkitAudioContext)();const an=boxCtx.createAnalyser();an.fftSize=512;boxCtx.createMediaStreamSource(boxStream).connect(an);
      const buf=new Uint8Array(an.fftSize),bar=document.querySelector('#dictLevel');
      const tick=()=>{if(!boxOn)return;an.getByteTimeDomainData(buf);let m=0;for(const v of buf)m=Math.max(m,Math.abs(v-128));if(bar)bar.style.width=Math.min(100,m*1.6)+'%';boxRaf=requestAnimationFrame(tick)};tick();
    }catch{}
  }
  function boxStop(){
    boxOn=false;cancelAnimationFrame(boxRaf);try{boxStream?.getTracks().forEach(x=>x.stop())}catch{}try{boxCtx?.close()}catch{}boxStream=boxCtx=null;
    D?.stop().catch(()=>{});document.querySelector('#dictWrap')?.classList.remove('on');document.querySelector('#dict')?.classList.remove('on');
    const bar=document.querySelector('#dictLevel');if(bar)bar.style.width='0';boxStatus('');
  }
  async function boxStart(){
    if(boxOn){boxStop();return}
    if(on)close();
    const t=boxSay();boxBase=t?t.value.trim():'';boxOn=true;
    document.querySelector('#dictWrap')?.classList.add('on');document.querySelector('#dict')?.classList.add('on');boxStatus('Starting microphone…');
    try{await D.start()}catch(e){boxStop();toast(e.code==='busy'?'Microphone still busy. Try again.':'Could not start the microphone');return}
    boxMeter();t?.focus();
  }
  function boxButton(){
    const mic=document.querySelector('#mic');if(!mic||document.querySelector('#dict'))return;
    const w=document.createElement('span');w.id='dictWrap';w.innerHTML='<button id="dict" class="ic" type="button" aria-label="Dictate into the message box"><svg viewBox="0 0 20 20" width="18" aria-hidden="true"><path d="M3 10h2M7 6v8M11 3v14M15 7v6M18 10h-1" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg></button><span id="dictMeter" aria-hidden="true"><i id="dictLevel"></i></span><small id="dictState" aria-live="polite"></small>';
    mic.parentNode.insertBefore(w,mic);w.querySelector('#dict').onclick=boxStart;
    const send=document.querySelector('#send');if(send)send.addEventListener('click',()=>{if(boxOn)boxStop()},true);
    boxSay()?.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&boxOn)boxStop()},true);
  }
  let nativeFails=0,lastDone=0;
  const browserEars=()=>!!D&&localStorage.hqEars!=='clips'&&nativeFails<2;
  async function open(){
    if(on)return;
    // A user-started embedded call ends the Scanner's older mic session.
    if(window.parent&&window.parent!==window){try{window.parent.postMessage({type:'hazway-voice-start'},location.origin)}catch{}}
    on=true;const epoch=++callEpoch;processing=false;acceptNext=false;pendingTurns=[];spokenReplyId=null;spokenReplies.clear();previousChartRequest='';starting=false;done=new Set();used=0;keyboardFallback=false;
    $('#call').hidden=false;callDetails(false);$('#callBtn').textContent='On call';$('#ctext').value='';last=[];
    const mic=$('#mic');if(mic){mic.setAttribute?.('aria-label','End Jarvis call');mic.classList.add('on')}
    show('heard','');show('did','Speak naturally. I will reply, then listen again.');preload(cell().tf);if(innerWidth<861)view('chart');
    if(chatMic){chatMic=false;D?.stop().catch(()=>{})}
    if(!on||epoch!==callEpoch)return;
    // Calling from either microphone button opens the same session. Request
    // the persistent mic on the original tap, never after the spoken reply.
    // Chrome's own speech recognition is free and has no usage limit, so it is the main ears. The recorded-clip service (rate limited) is the fallback.
    if(C&&!browserEars()){startPersistent(epoch);return;}
    persistentCall=false;
    if(D){$('#ctext').hidden=true;show('cstate','Starting');listen()}else typed('Use your keyboard mic');
  }
  function close(){
    on=false;turnCtl?.abort();if(voiceAI&&AI.busy===voiceAI)AI.stop?.();callEpoch++;processing=false;acceptNext=false;pendingTurns=[];spokenReplyId=null;spokenReplies.clear();C?.setReplying?.(null);starting=false;clearTimeout(restart);clearTimeout(idle);
    interrupt();$('#vstop').hidden=false;$('#call').hidden=true;callDetails(false);$('#callBtn').textContent='Call';
    const mic=$('#mic');if(mic){mic.setAttribute?.('aria-label','Start Jarvis call');mic.classList.remove('on')}
    C?.stop().catch(()=>{});D?.stop().catch(()=>{});T?.stop().catch(()=>{});persistentCall=false;$('#ctext').blur();
  }
  async function boot(){
    // Only a same-origin parent can ask its existing child call to stop.
    window.addEventListener?.('message',e=>{if(window.parent&&window.parent!==window&&e.source===window.parent&&e.origin===location.origin&&e.data?.type==='hazway-voice-stop'&&on)close()});
    $('#callExpand').onclick=()=>callDetails($('#call').dataset.expanded!=='true');
    if($('#callRange'))$('#callRange').onclick=e=>{e.stopPropagation();pop(e.currentTarget,Array.from(document.querySelectorAll('#foot [data-r]'),b=>[b.textContent,()=>b.click()]));};
    if($('#callDate'))$('#callDate').onclick=()=>$('#goDate')?.click();
    $('#callBtn').onclick=()=>on?close():open();$('#cend').onclick=close;$('#vstop').onclick=()=>{pendingTurns=[];if(voiceAI&&AI.busy===voiceAI)AI.stop?.();turnCtl?.abort();interrupt();T?.stop().catch(()=>{})};
    document.addEventListener('keydown',e=>{if(on&&e.key==='Escape')interrupt()});
    $('#bothNow').onclick=()=>{T?.stop();typedPlan('long and short',[1,-1]).then(r=>{if(on)show('did',r);else toast(r.split('\n').slice(1,3).join(' · '))}).catch(e=>toast(e.message))};
    const choice=$('#vchoice');
    function refreshVoices(){choice.length=4;for(const v of window.speechSynthesis?.getVoices()||[])if(/^en/i.test(v.lang))choice.add(new Option(v.name,v.voiceURI));choice.value=localStorage.hqVoiceV3??'studio'}
    refreshVoices();window.speechSynthesis?.addEventListener('voiceschanged',refreshVoices);
    choice.onchange=()=>{localStorage.hqVoiceV3=choice.value;T?.stop()};
    // iOS keyboard mic fallback: send one completed phrase after silence.
    $('#ctext').oninput=()=>{clearTimeout(idle);idle=setTimeout(()=>{const t=$('#ctext').value.trim();if(t)finalTurn(t)},1400)};
    $('#ctext').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(idle);finalTurn($('#ctext').value)}};
    try{T=await window.hazLocal?.use('tts')||null}catch{}
    try{D=await window.hazLocal?.use('dictation')||null}catch{}
    try{const p=await window.hazLocal?.use('callMic');if(typeof p?.startCall==='function')C=p}catch{}
    if(!D&&!C){$('#ctext').hidden=false;return}
    const mic=$('#mic');mic.hidden=false;mic.setAttribute?.('aria-label','Start Jarvis call');
    // The microphone in the chat composer also starts a flowing call instead
    // of one-off dictation; this was the other path requiring repeated taps.
    mic.onclick=()=>on?close():open();
    try{if(D)boxButton()}catch{}
    if(D){
      D.onPartial(({text})=>{if(boxOn){boxSet(text);return}if(on&&!persistentCall&&!processing)show('heard',text)});
      D.onFinal(({text})=>{if(boxOn){boxBase=(boxBase+' '+text).trim();boxSet('');return}if(on&&!persistentCall){nativeFails=0;finalTurn(text)}});
      D.onState(({state,reason})=>{
        if(boxOn){
          if(state==='listening'){boxStatus('Listening… speak, then tap Send')}
          else if(state==='idle'){
            if(reason==='not_granted'){boxStop();toast('The microphone was not allowed')}
            else if(reason==='stopped'){}
            else setTimeout(()=>{if(boxOn)D.start().catch(()=>{boxStop();toast('Microphone paused. Tap the mic to go again.')})},150);
          }
          return;
        }
        wasDictating=state==='listening';if(!on||persistentCall)return;
        if(state==='idle'&&!processing){
          if(reason==='ended')resume();
          else if(reason!=='stopped'&&reason!=='not_granted'&&C&&++nativeFails>=2){startPersistent(callEpoch)}
          else if(reason!=='stopped')typed(reason==='not_granted'?'The microphone was not allowed':'Microphone paused. Tap to retry.');
        }
      });
    }
    if(C){
      const nr=$('#voiceNoiseReduction');if(nr){nr.checked=localStorage.hqNoiseReduction!=='off';C.setNoiseReduction?.(nr.checked);nr.onchange=()=>{localStorage.hqNoiseReduction=nr.checked?'on':'off';C.setNoiseReduction?.(nr.checked)}}
      C.onSpeech?.(({replyId})=>{
        if(on&&persistentCall&&replyId!==null&&replyId===spokenReplyId){
          // The track has native echo cancellation. Stop the output as soon
          // as incoming speech begins, while preserving the whole utterance.
          T?.stop();show('cstate','Listening · interrupted reply');
        }
      });
      C.onFinal(({text,quality})=>{if(on&&persistentCall){
        if(quality?.replyId!=null&&replyEcho(text,spokenReplies.get(quality.replyId))){
          show('did','Listening for your next instruction.');return;
        }
if(quality&&$('#voiceQualityText'))show('voiceQualityText',quality.path+' · '+quality.recogniser+' · '+quality.seconds+'s · mic peak '+Math.round(quality.peak*100)+'%'+(quality.noise_reduced?' · noise reduced':''));finalTurn(text)}});
      C.onState(({state,reason})=>{
        if(!on||!persistentCall)return;
        if(state==='recovering')show('cstate','Reconnecting voice service…');
        else if(state==='listening')show('cstate',spokenReplyId!=null?'Replying · listening':processing?'Updating chart · listening':'Listening');
        else if(state==='transcribing')show('cstate',processing?'Updating · understanding next':'Understanding · listening');
        else if(state==='busy')show('did','Several voice instructions are queued.');
        else if(state==='unclear'){show('did','I could not hear that clearly enough. Still listening.');show('cstate','Speech unclear · listening');const q=C.quality?.();if(q&&$('#voiceQualityText'))show('voiceQualityText',q.path+' · '+(q.recogniser||'Whisper')+' · '+(q.seconds||0)+'s · mic peak '+Math.round((q.peak||0)*100)+'%'+(q.noise_reduced?' · noise reduced':''));}
        else if(state==='retry'){
          if(['sign_in','key','off'].includes(reason)){typed('Voice transcription unavailable. Sign in or use the keyboard.');return}
          if(reason==='full'&&D&&nativeFails<2&&localStorage.hqEars!=='clips'){
            // The recorded-clip service is rate limited. Do not make the person wait: hand the call to the browser's own listening, which has no limit.
            show('did','Switching to your browser\'s own listening.');persistentCall=false;C.stop().catch(()=>{});starting=false;listen();return;
          }
          show('cstate',reason==='full'?'Voice service busy. Retrying in '+Math.ceil((C.retryMs?.()||60000)/1000)+'s.':'Retrying microphone…');
          resume(callEpoch,reason==='full'?(C.retryMs?.()||60000):1800);
        }else if(state==='ended')typed('Microphone interrupted by the device. Tap to reconnect.');
      });
      document.addEventListener('visibilitychange',()=>{
        if(!on||!persistentCall)return;
        if(document.hidden){C.pause();pendingTurns=[];turnCtl?.abort();if(voiceAI&&AI.busy===voiceAI)AI.stop?.();spokenReplyId=null;C.setReplying?.(null);T?.stop();clearTimeout(restart)}
        else if(!processing&&!keyboardFallback)resume();
      });
    }
    $('#cstate').onclick=()=>{
      if(!$('#call').classList.contains('off')){callDetails($('#call').dataset.expanded!=='true');return;}
      if(C){C.stop().catch(()=>{});startPersistent(callEpoch)}
      else listen();
    };

  }
  return {boot,open,close,parse,hear,typedPlan,fast,fastClause,typedFast,finalTurn};
})();
