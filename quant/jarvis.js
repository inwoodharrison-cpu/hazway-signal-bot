/* Say it and it happens: marks on the chart from real structure, exact lines and zones, timeframe and
   market changes, and a chart read that names a trade only when the rules are met. Works with no AI. */
'use strict';
const Jarvis = (() => {
  const UP = '#089981', DN = '#f23645', BLUE = '#2962ff', AMBER = '#ffb300';
  const NAMES = { fvg: 'FVG', ifvg:'inverse FVG', ob: 'order block', demand: 'demand', supply: 'supply', sr: 'support/resistance', liq: 'liquidity', level: 'key level' };
  const MARKETS = { gold: 'XAUUSD', xauusd: 'XAUUSD', silver: 'XAGUSD', nasdaq: 'NAS100', nas100: 'NAS100', 's&p': 'SPX500', spx: 'SPX500', dow: 'US30', us30: 'US30', dax: 'GER40', oil: 'USOIL', bitcoin: 'BTCUSD', btc: 'BTCUSD', ethereum: 'ETHUSD', euro: 'EURUSD', eurusd: 'EURUSD', pound: 'GBPUSD', gbpusd: 'GBPUSD', yen: 'USDJPY' };
  const NUM = String.raw`(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)`;
  const num = s => +s.replace(/,/g, '');
  let lastMarks = null;      // so "do that on the 1 hour" knows what "that" was
  const ALL_TFS = [5, 15, 60, 240, 1440];
  /* What is kept up to date for each market, so broken levels go and new ones appear. */
  let LIVE = {}; try { LIVE = JSON.parse(localStorage.getItem('hzLive') || '{}'); } catch { }
  const keep = () => { try { localStorage.setItem('hzLive', JSON.stringify(LIVE)); } catch { } };

  /* ── what was asked ── */
  // Normalize common spoken variants, without changing literal prices.
  // Conservative speech-only corrections. Do not fuzzy-match arbitrary words
  // or numbers to actions. Known mishearings have exact, contextual mappings.
  function speechText(input) {
    return String(input||'').trim()
      .replace(/^(?:(?:hey|hi)[, ]+jarvis[, ]*)?(?:right|okay|ok|yeah|so|um|er|uh)[, ]+(?=\S)/i,'')
      .replace(/^(?:no[, ]+)?(?:i (?:actually )?(?:said|meant)|what i meant (?:was|is))[, ]+/i,'')
      .replace(/\b(?:fibber nachi|fibb|phib|fibonachi|fibbonacci|fib a nachi)\b/ig,'Fibonacci')
      .replace(/\b(?:f[ .-]+v[ .-]+g|eff vee gee)\b/ig,'FVG')
      .replace(/\b(?:r[ .-]+s[ .-]+[iI]|r s eye|are ess eye)\b/ig,'RSI')
      .replace(/\b(?:m[ .-]+a[ .-]+c[ .-]+d|mac dee|mac d)\b/ig,'MACD')
      .replace(/\b(?:s[ .-]+d[ .-]+p|ess dee pee)\b/ig,'SDP')
      .replace(/\b(?:has way|haz way)\b/ig,'Hazway')
      .replace(/\b(?:order ?blocs?|older blocks?|orderblock)s?\b/ig,'order blocks')
      .replace(/\b(?:trend-line|trendline)s?\b/ig,'trend lines')
      .replace(/\b(?:supporting resistance|support in resistance)\b/ig,'support and resistance')
      .replace(/\b(?:supply in demand|supply and the man)\b/ig,'supply and demand')
      .replace(/\balong and (?:a )?short\b/ig,'a long and short')
      .replace(/^(?:get rid of|remove|take off) (?:all )?(?:the )?(?:stuff|everything)(?: on (?:the |my )?chart)? (?:but|except|apart from) (?:the )?candles[.!?]*$/i,'clear the chart')
      .replace(/^(?:take|remove|get) (?:my|the) (?:indicator|study) (?:off|away)(?: (?:the |my )?(?:chart|graph))?[.!?]*$/i,'remove my indicator')
      .replace(/^(?:take|remove|get) (?:my|the) (?:indicator|study) off of (?:the |my )?chart[.!?]*$/i,'remove my indicator')
      .replace(/^put (?:the )?(RSI|MACD|EMA|VWAP|SDP|ATR|Bollinger bands|Supertrend) on(?: (?:the |my )?chart)?[.!?]*$/i,'add $1')
      .trim();
  }
  function wording(input) {
    return String(input).toLowerCase().replace(/[’‘]/g,"'").replace(/\s+/g,' ').trim()
      .replace(/^(?:hey|hi|okay|ok|yo)[, ]+(?:quant|jarvis)[, ]*/,'')
      .replace(/^(?:quant|jarvis)[, ]*/,'')
      .replace(/^please\s+/,'')
      .replace(/^(?:(?:can|could|will|would) you(?: please)?|i(?:'d| would) like you to|i want you to|would you mind)\s+/,'')
      .replace(/^(?:please|right|now|and|then)\s+/,'').replace(/\s+please[.!?]*$/,'')
      .replace(/\b(fibber nachi|fibb|phib|fibonachi|fibonacci retracement)\b/g,'fibonacci')
      .replace(/\b(order blocs?|order block zones?)\b/g,'order blocks')
      .replace(/\b(fair-value gaps?|value gaps?)\b/g,'fair value gaps')
      .replace(/\b(supports and resistances|support & resistance|support slash resistance)\b/g,'support and resistance')
      .replace(/\b(supply & demand|demand & supply)\b/g,'supply and demand')
      .replace(/\b(buy side liquidity|sell side liquidity)\b/g,'liquidity')
      .replace(/\b(xau[ /_-]*usd|x a u u s d)\b/g,'xauusd')
      .replace(/\b(one|two|four|five|fifteen|thirty)[ -](minutes?|hours?)\b/g,(_,n,u)=>n+' '+u.replace(/s$/,''))
      .replace(/^(?:take me|bring me|switch me|move me|send me) (?:over )?(?:to|onto)\s+/,'go to ')
      .replace(/^let(?:'s| us) (?:look at|go to|switch to)\s+/,'go to ')
      .replace(/^(?:pull up|open up|bring up|get up)\s+/,'show ')
      .replace(/^show me\s+/,'show ')
      .replace(/^(?:look at|go onto|switch over to)\s+/,'go to ')
      .replace(/^(?:put|change) (?:me|this|it) (?:over )?(?:on|to|onto)\s+/,'go to ')
      .replace(/\b(?:draw me|sketch|outline|map out|annotate|point out)\b/g,'mark')
      .replace(/[.!?]+$/,'').trim();
  }
  function fenced(q) {
    if(/^(?:open|show|view) (?:the )?(?:position list|trade log|paper account|open positions|current positions)$/.test(q))return false;
    // Never extract a chart action from negated, informational, or broker
    // instructions. Chart analysis may describe an idea but cannot execute it.
    if (/\b(?:don't|do not|never|without|rather than|instead of)\s+(?:draw|mark|plot|clear|delete|remove|buy|sell|trade|place|execute|switch|change|add)\b/.test(q)) return true;
    if (/\b(?:place|execute|submit|open|close|cancel|modify)\b.{0,35}\b(?:real-money|real money|live|broker|mt5|market order|limit order|stop order)\b/.test(q)) return true;
    if (/\b(?:and then|then|and)\s+(?:buy|sell|enter)\s+(?:gold|xauusd|silver|nasdaq|bitcoin|at \d|now|the market)\b/.test(q)) return true;
    if (/\b(?:place|execute|submit|open|close|cancel|modify|move|set|change)\b.{0,35}\b(?:real|live|broker|mt5|market order|limit order|stop order|order|position|trade|stop loss|take profit)\b/.test(q) && !/\b(?:draw|mark|show|plot|paper|analysis|analyse|analyze)\b/.test(q)) return true;
    if (/^(?:buy|sell|enter|long|short)\b/.test(q)&&! /^(?:buy|sell) or (?:wait|sell|buy)$/.test(q)&&! /^(?:long and short|long or short)$/.test(q)) return true;
    if (/^(?:why|how|when|who|is|are|does|did|explain|tell me|what|i wonder|i was wondering|i was thinking|i don't want|i do not want)\b/.test(q)&&! /^(?:what (?:do|can) you see|is there an? (?:setup|trade|entry|position))\b/.test(q)) return true;
    if (/^(?:can|could|would|will) (?:i|we|you)\b/.test(q)) return true;
    if (/\b(?:would it|does it|is it) (?:be |possible |actually )?(?:work|possible|safe|good)\b/.test(q))return true;
    return false;
  }

  function timeframe(q) {
    let m;
    const take = (mins, hit) => ({ tf: mins, rest: q.replace(new RegExp(`(?:(?:switch|change|go|move|flip)(?: the| this| my)?(?: chart| time ?frame| time ?zone)? (?:to |on |into )?|(?:on|to|in|at|for) )?(?:the |a )?${hit}(?: time ?frame| time ?zone| chart| candles?)?`), ' ').replace(/\s+/g, ' ').trim() });
    if ((m = /\b(\d{1,3}) ?-?(minutes?|mins?|m|hours?|hrs?|h)\b/.exec(q))) return take(+m[1] * (m[2][0] === 'h' ? 60 : 1), m[0]);
    if ((m = /\b([mh])(\d{1,2})\b/.exec(q))) return take(+m[2] * (m[1] === 'h' ? 60 : 1), m[0]);
    const words = { 'one minute': 1, 'five minute': 5, 'fifteen minute': 15, 'thirty minute': 30, 'one hour': 60, 'two hour': 120, 'four hour': 240, hourly: 60, daily: 1440, weekly: 10080, monthly: 43200, '1d': 1440, '1w': 10080, 'the day': 1440 };
    for (const [w, v] of Object.entries(words)) if (new RegExp(`\\b${w}\\b`).test(q)) return take(v, w);
    return { tf: null, rest: q };
  }

  function parse(input) {
    let q = wording(input);
    if (!q || q.length > 220 || fenced(q)) return null;
    const steps = [];
    let market = null;
    const mk = /\b(?:on |to |for )?(gold|xauusd|silver|nasdaq|nas100|s&p|spx|dow|us30|dax|oil|bitcoin|btc|ethereum|eurusd|euro|gbpusd|pound|yen)\b/.exec(q);
    if (mk) { market = MARKETS[mk[1]]; }
    if (market) steps.push({ do: 'market', sym: market });
    const bare = mk ? q.replace(mk[0], ' ').replace(/\s+/g, ' ').trim() : q;
    let { tf, rest } = timeframe(bare);
    let tfs = null;
    const every = /\b(?:on |across )?(?:all|every|each)(?: the| of the)? time ?frames?\b|\b(?:multi|multiple)[ -]?time ?frames?\b|\bmtf\b|\bon all of them\b/.exec(rest);
    if (every) { tfs = [...ALL_TFS]; rest = rest.replace(every[0], ' ').replace(/\s+/g, ' ').trim(); }
    else if (tf) {
      const more = [tf]; let next = timeframe(rest);
      while (next.tf) { more.push(next.tf); rest = next.rest; next = timeframe(rest); }
      if (more.length > 1) { tfs = [...new Set(more)].sort((a, b) => a - b); tf = null; rest = rest.replace(/\b(and|plus)\b\s*$|^\s*(and|plus)\b/g, '').replace(/\s+(and|,)\s+(?=$)/, '').trim(); }
    }
    if (tf) steps.push({ do: 'tf', tf });
    let r = rest.replace(/\b(the |a )?(chart|graph)\b/g, m => /analy/.test(rest) ? m : '').replace(/\s+/g, ' ').trim();
    const only = !r || /^(switch|change|go|show|now|do|put|view)(?:(?: it| this| that| me| on| to| at| the| in| please))*$/.test(r);
    if ((tf || market) && only) return steps;

    if (/^(do|redo|run|show)( me)? (it|this|that|the same|them)( again)?( on| there| here)?$|^same( again| thing)?$/.test(r)) return lastMarks ? [...steps, lastMarks] : null;

    if (/\banaly[sz](e|is)\b|\bbreak (it|this|the chart) down\b|^what (do|can) you see\b|\b(any|is there an?) (setup|trade|entry|position)\b|^(should i|do i) (buy|sell|enter)\b|\bgive me an? (position|trade|setup|entry)\b|^(buy|sell) or (wait|sell|buy)\b/.test(q)) return [...steps, { do: 'analyse', tfs }];

    let m = new RegExp(`(?:zone|box|rectangle|area|range)\\D{0,24}?${NUM} ?(?:to|-|–|and|until) ?${NUM}(?:.*?(?:called|labell?ed|label(?: it)?|named?|as) (.+))?`).exec(q);
    if (m && /\b(draw|mark|put|add|highlight|plot|show)\b|^(?:zone|box|rectangle)\b/.test(q)) return [...steps.filter(s => s.do === 'market'), { do: 'zone', a: num(m[1]), b: num(m[2]), text: (m[3] || '').trim() }];
    m = new RegExp(`(?:(line|level|support|resistance|target|stop|entry))(?: line| level)? (?:at |on |of )?${NUM}(?:.*?(?:called|labell?ed|label(?: it)?|named?|as) (.+))?$`).exec(q) || new RegExp(`(?:draw|mark|put)(?: a| me a)? (line) .*?${NUM}(?:.*?(?:called|labell?ed|label(?: it)?|named?|as) (.+))?$`).exec(q);
    if (m && (/\b(draw|mark|put|add|highlight|plot|show)\b/.test(q)||/^(?:line|level)\b/.test(q)) && !/alert/.test(q)) return [...steps.filter(s => s.do === 'market'), { do: 'line', p: num(m[2]), text: (m[3] || (m[1] === 'line' || m[1] === 'level' ? '' : m[1])).trim() }];

    if (/^(why|what|how|when|is|are|does|did|explain|tell me)\b/.test(r)) return null;
    if (/\bindicator\b/.test(r)) return null;
    if (/\b(?:last|latest|first|selected|specific) (?:drawing|zone|line|mark)\b/.test(r)&&/\b(?:clear|remove|delete|hide|wipe)\b/.test(r)) return null;
    const clearing = /\b(clear|remove|delete|hide|get rid of|take off|wipe)\b/.test(r);
    const kinds = [], add = k => kinds.includes(k) || kinds.push(k);
    let side = 0;
    if (/\border ?blocks?\b|\bobs?\b/.test(r)) {add('ob');if(/\bbullish\b/.test(r)&&!/\bbearish\b/.test(r))side=1;else if(/\bbearish\b/.test(r)&&!/\bbullish\b/.test(r))side=-1;}
    if (/\b(?:ifvgs?|inverse fair value gaps?|inverted fair value gaps?)\b/.test(r))add('ifvg');
    else if (/\bfvgs?\b|\bfair value( gaps?)?\b|\bimbalances?\b/.test(r)) add('fvg');
    if (/\b(?:bos|breaks? of (?:market )?structure)\b/.test(r))add('bos');
    if (/\b(?:choch|change of character|market structure shifts?|mss)\b/.test(r))add('choch');
    if (/\b(?:market structure|price structure)\b/.test(r)&&!kinds.some(k=>k==='bos'||k==='choch')){add('bos');add('choch')}
    if (/\b(?:higher highs?|higher lows?|lower highs?|lower lows?|swing (?:highs?|lows?|points?)|hh hl|lh ll)\b/.test(r))add('swings');
    if (/\b(?:premium and discount|premium discount|equilibrium|dealing range)\b/.test(r))add('equilibrium');
    if (/\b(?:liquidity sweeps?|stop hunts?|swept liquidity|liquidity grabs?)\b/.test(r))add('sweep');
    if (/\bsupply\b|\bdemand\b/.test(r)) { add('sd'); if (!/\bdemand\b/.test(r)) side = -1; else if (!/\bsupply\b/.test(r)) side = 1; }
    if (/\bsupport\b|\bresistance\b|\bs ?(&|and|\/) ?r\b|\bsr\b/.test(r)) { add('sr'); if (!/\bresistance\b|&|\br\b/.test(r)) side = 1; else if (!/\bsupport\b|&|\bs\b/.test(r)) side = -1; }
    if (!kinds.includes('sweep')&&/\bliquidity\b|\bequal (highs?|lows?)\b/.test(r)) add('liq');
    if (/\bkey levels?\b|\b(previous|prior|yesterday'?s?) (day|high|low)|\bpd[hl]\b|\basian? (range|session|high|low)|\bsession levels?\b|\bweekly (high|low)/.test(r)) add('session');
    if (/\btrend ?lines?\b/.test(r)) add('trend');
    if (/\bfib(s|onacci)?\b/.test(r)) add('fib');
    if (kinds.filter(k=>k==='sd'||k==='sr').length>1)side=0;
    if (!kinds.length && /\bzones?\b|^mark (it|this|them|everything)?( up)?$|\bmark ?up\b|\bmark (the )?(levels?|everything)\b/.test(r)) kinds.push('ob', 'sd', 'sr', 'fvg');
    const jargon = /\b(zones?|marks?|markings?|levels?|lines?|everything you (drew|marked)|your drawings?|them)\b/;
    if (!kinds.length && tfs && /\b(mark|draw|show)\b/.test(r)) kinds.push('ob', 'sd', 'sr', 'fvg');
    if (clearing && (kinds.length || jargon.test(r)) && !/\bindicators?\b|\bmy drawings\b|\balerts?\b|bot|\bprofile\b|watch ?list/.test(r)) return [...steps, { do: 'clear', kinds: /everything|all|zones?|mark/.test(r) || !kinds.length ? null : kinds }];
    if (kinds.length && !clearing && (/\b(mark|draw|show|find|add|put|plot|give|highlight|where|get|label)\b/.test(r) || r.split(' ').length <= 6)) {
      const n = /\b(?:top |best |strongest )?(\d) (?:strongest |best )?(?:zones?|order|fvg|support|demand|supply)/.exec(r);
      const step = { do: 'mark', kinds, side, tfs, also: /\b(also|as well|too|keep|add)\b/.test(r), near:/\b(?:nearest|closest)\b/.test(r), each: n ? +n[1] : /\ball\b|\bevery\b/.test(r) ? 8 : kinds.length > 1 || tfs ? 3 : 2 };
      return [...steps, step];
    }
    return null;
  }

  /* ── doing it ── */
  async function candles(tf) {
    const c = cell(), want = tf || c.tf, d = await series(c.sym, want);
    let n = d.t.length;
    if (Rep.on) { const base=want===c.tf?d:await series(c.sym,c.tf), now = base.t[nOf(c.tf,base) - 1] + c.tf * 60; while (n && d.t[n - 1] + want * 60 > now + 1) n--; n = Math.min(d.t.length, n + 1); }
    return { c, tf: want, d: n === d.t.length ? d : { t: d.t.slice(0, n), o: d.o.slice(0, n), h: d.h.slice(0, n), l: d.l.slice(0, n), c: d.c.slice(0, n), ...(Array.isArray(d.complete)?{complete:d.complete.slice(0,n).map((v,i)=>v&&i<n-1)}:{}) } };
  }
  const mine = (sym, tag) => Draw.list(sym).filter(s => s.by === 'jv' && (!tag || tag.includes(s.tag)));
  const wipe = (sym, tags) => { for (const s of [...mine(sym, tags)]) Draw.delete(s); };
  const price = (sym, v) => v.toFixed(MK[sym].dg);
  const ahead = (d, tf, k) => d.t[d.t.length - 1] + tf * 60 * k;
  function box(sym, d, tf, t0, z, text, color, tag, extra) {
    const dg = MK[sym].dg;
    Draw.add(sym, 'rect', [{ t: t0, p: +z.hi.toFixed(dg) }, { t: ahead(d, tf, 30), p: +z.lo.toFixed(dg) }], { color, width: 1, fillA: .06 + .035 * (z.strength || 3), text, by: 'jv', tag, ...extra });
  }
  const line = (sym, t, p, text, color, tag, dash, extra) => Draw.add(sym, 'hray', [{ t, p: +p.toFixed(MK[sym].dg) }], { color, width: 1, text, by: 'jv', tag, dash, ...extra });
  const tagOf = z => z.kind === 'demand' || z.kind === 'supply' ? 'sd' : z.kind;

  function title(z) {
    const dir = z.side > 0 ? 'Bullish' : 'Bearish';
    const base = z.kind === 'ob' ? `${dir} order block` : z.kind === 'fvg' ? `${dir} FVG` : z.kind === 'ifvg' ? `${dir} inverse FVG` : z.kind === 'demand' ? 'Demand' : z.kind === 'supply' ? 'Supply' : z.kind === 'sr' ? (z.side > 0 ? 'Support' : 'Resistance') : z.kind === 'liq' ? `${z.side > 0 ? 'Sell-side' : 'Buy-side'} liquidity` : z.name;
    const tfs = [...(z.tfs || [z.tf])].sort((a, b) => b - a).map(tfName).join(' + ');
    return `${base} ${tfs}${z.agree?.length ? ` (${z.agree.map(k => NAMES[k]).join(', ')})` : ''}  ${z.strength}/5`;
  }

  /* The zones on one or several timeframes, joined up. The candle data that each came from is returned too. */
  async function survey(kinds, each, tfs) {
    const sets = [], data = {};
    // Start independent requests together. Keep the requested timeframe
    // order for zone ranking, irrespective of response order.
    const origin=cell(), symbol=origin.sym, frame=origin.tf;
    const batches=await Promise.all([...new Set(tfs)].map(tf=>candles(tf).catch(()=>null)));
    if(cell()!==origin || origin.sym!==symbol || origin.tf!==frame)return null;
    for (const x of batches) {
      if(!x)continue;
      const tf=x.tf;
      if (Marks.confirmedEnd(x.d) < 59) continue;
      data[tf] = x.d;
      sets.push({ tf, zones: Marks.best(x.d, kinds, Math.max(each, 3)), d: x.d });
    }
    const base = data[tfs.find(t => data[t])]; if (!base) throw new Error('There is not enough price history to mark yet');
    const atr = Marks.atrSeries(base), last = base.c[base.c.length - 1];
    const a = atr[base.c.length - 1];
    for (const s of sets) if (s.d !== base) s.zones = s.zones.filter(z => z.hi - z.lo <= 12 * a);     // too tall to be any use on this chart
    return { zones: Marks.correlate(sets, last, each, .15 * a), data, base, last };
  }

  async function mark(step, quiet,canContinue=()=>true) {
    const c = cell(), sym = c.sym, own = c.tf, tfs = step.tfs || [own], done = [];
    const zoneKinds = step.kinds.filter(k => ['ob', 'fvg', 'ifvg', 'sd', 'sr', 'liq'].includes(k));
    const draws = [];                                   // work everything out first, then swap old for new in one go
    if (zoneKinds.length) {
      const result=await survey(zoneKinds, step.near?8:step.each, tfs);
      if(!result || !canContinue())return {head:"Interrupted",lines:[]};
      let {zones,data,last}=result;
      if (step.side) zones = zones.filter(z => z.side === step.side);
      if(step.near){const distance=z=>last<z.lo?z.lo-last:last>z.hi?last-z.hi:0;zones=zones.sort((a,b)=>distance(a)-distance(b)).slice(0,1)}
      for (const z of zones) {
        const d = data[z.tf], text = title(z), col = z.side > 0 ? UP : DN;
        draws.push(z.lo === z.hi ? () => line(sym, d.t[z.i], z.lo, text, AMBER, tagOf(z), 'dash') : () => box(sym, d, z.tf, d.t[z.i], z, text, col, tagOf(z)));
        done.push(`${text}: ${z.lo === z.hi ? price(sym, z.lo) : `${price(sym, z.lo)} to ${price(sym, z.hi)}`}`);
      }
    }
    const { d, tf } = await candles(tfs[0]), atr = Marks.atrSeries(d), end = Marks.confirmedEnd(d);
    if(end<30)throw Error("Not enough confirmed candles to draw.");
    if(step.kinds.some(k=>['bos','choch'].includes(k)))for(const z of Marks.structure(d,end).filter(z=>step.kinds.includes(z.kind)).slice(-8)){
      const text=(z.kind==='bos'?'BOS':'CHoCH')+(z.side>0?' up':' down');
      draws.push(()=>Draw.add(sym,'trend',[{t:d.t[z.i],p:z.p},{t:d.t[z.born],p:z.p}],{color:z.side>0?UP:DN,dash:'dash',width:1,text,by:'jv',tag:z.kind}));done.push(text+' '+price(sym,z.p));
    }
    if(step.kinds.includes('sweep'))for(const z of Marks.sweeps(d,end).slice(0,6)){
      const text=(z.side<0?'Buy-side':'Sell-side')+' sweep';
      draws.push(()=>Draw.add(sym,'trend',[{t:d.t[z.i],p:z.p},{t:d.t[z.born],p:z.p}],{color:AMBER,width:1,dash:'dash',text,by:'jv',tag:'sweep'}));done.push(text+' '+price(sym,z.p));
    }
    if(step.kinds.includes('swings')){
      const all=Marks.swings(d,end).slice(-10),prior={};
      for(const z of all){const label=prior[z.top]===undefined?z.top?'High':'Low':z.top?(z.p>prior[z.top]?'HH':'LH'):(z.p>prior[z.top]?'HL':'LL');prior[z.top]=z.p;
        draws.push(()=>Draw.add(sym,'text',[{t:d.t[z.i],p:z.p}],{color:BLUE,text:label,by:'jv',tag:'swings'}));done.push(label+' '+price(sym,z.p));}
    }
    if(step.kinds.includes('equilibrium')){
      const leg=Marks.swingLeg(d,end),lo=Math.min(leg.a.p,leg.b.p),hi=Math.max(leg.a.p,leg.b.p),mid=(lo+hi)/2,t=d.t[Math.min(leg.a.i,leg.b.i)];
      if(hi>lo){draws.push(()=>box(sym,d,tf,t,{lo:mid,hi},'Premium',DN,'equilibrium'),()=>box(sym,d,tf,t,{lo,hi:mid},'Discount',UP,'equilibrium'),()=>line(sym,t,mid,'Equilibrium 50%',AMBER,'equilibrium','dash'));done.push('Equilibrium '+price(sym,mid))}
    }
    if (step.kinds.includes('session')) for (const z of Marks.sessions(d, end)) {
      const after = z.name.startsWith('Asia') ? Math.max(z.i + 1, end - 1) : z.i + 1;
      if (Marks.closedThrough(d, after, end, z.side, z.lo, z.hi)) continue;          // already broken
      draws.push(() => line(sym, d.t[z.i], z.level, z.name, BLUE, 'session', undefined, { brk: -z.side, born: d.t[end] })); done.push(`${z.name}: ${price(sym, z.level)}`);
    }
    if (step.kinds.includes('trend')) for (const t of tfs) {
      const x = await candles(t), a = Marks.atrSeries(x.d);
      if(Marks.confirmedEnd(x.d)<30)continue;
      for (const z of Marks.trendlines(x.d, Marks.confirmedEnd(x.d), a)) {
        const text = `${z.side > 0 ? 'Rising' : 'Falling'} trend line ${tfName(t)}`;
        draws.push(() => Draw.add(sym, 'trend', [{ t: x.d.t[z.a.i], p: z.a.p }, { t: x.d.t[z.b.i], p: z.b.p }], { color: z.side > 0 ? UP : DN, width: 2, extR: true, text, by: 'jv', tag: 'trend' }));
        done.push(`${text} from ${price(sym, z.a.p)} through ${price(sym, z.b.p)}`);
      }
    }
    if (step.kinds.includes('fib')) { const leg = Marks.swingLeg(d, end); draws.push(() => Draw.add(sym, 'fib', [{ t: d.t[leg.a.i], p: leg.a.p }, { t: d.t[leg.b.i], p: leg.b.p }], { color: AMBER, width: 1, by: 'jv', tag: 'fib' })); done.push(`Fibonacci on the swing ${price(sym, leg.a.p)} to ${price(sym, leg.b.p)}`); }
    // Replace only the requested kind; sequential chart commands never erase unrelated drawings.
    if(!canContinue() || cell()!==c || c.sym!==sym || c.tf!==own)return {head:"Interrupted",lines:[]};
    wipe(sym, step.kinds); draws.forEach(f => f());
    lastMarks = step;
    if (!quiet) { LIVE[sym] = { step: { ...step, tfs, also: true }, seen: d.t[end], n: mine(sym, step.kinds).length }; keep(); }
    const head = `${MK[sym].name}, ${tfs.map(tfName).join(' + ')}`;
    return done.length ? { head: `Marked on ${head}`, lines: done } : { head, lines: [`Nothing on ${tfs.map(tfName).join(' or ')} meets the rules for that right now, so nothing was drawn.`] };
  }

  const higher = tf => tf < 15 ? 60 : tf < 60 ? 240 : tf < 240 ? 1440 : 10080;
  function trend(d) {
    const n = Marks.confirmedEnd(d); if (n < 60) return 0;
    let e = d.c[0], was = e; for (let i = 1; i <= n; i++) { e += (d.c[i] - e) * 2 / 51; if (i === n - 10) was = e; }
    return d.c[n] > e && e > was ? 1 : d.c[n] < e && e < was ? -1 : 0;
  }
  const word = t => t > 0 ? 'up' : t < 0 ? 'down' : 'sideways';

  /* The read. A trade is named only when price has just turned at a level, the bigger picture does not
     disagree, and the next level leaves at least 1.5 times the risk. Otherwise: wait, and for what. */
  function decide(d, zones, big) {
    const end = Marks.confirmedEnd(d), atr = Marks.atrSeries(d)[end], o = d.o[end], c = d.c[end];
    if (end<2 || !Number.isFinite(atr) || atr<=0) return {wait:true,why:['insufficient confirmed movement to measure risk']};
    const low3 = Math.min(d.l[end], d.l[end - 1], d.l[end - 2]), high3 = Math.max(d.h[end], d.h[end - 1], d.h[end - 2]);
    const why = [];
    for (const side of [1, -1]) {
      const at = zones.filter(z => z.side === side && z.kind !== 'liq' && (side > 0 ? low3 <= z.hi && low3 >= z.lo - .3 * atr : high3 >= z.lo && high3 <= z.hi + .3 * atr)).sort((a, b) => (b.strength || b.score) - (a.strength || a.score))[0];
      if (!at) continue;
      const turned = side > 0 ? c > o && c > at.hi : c < o && c < at.lo;
      if (!turned) { why.push(`price is at the ${NAMES[at.kind]} but no ${side > 0 ? 'bullish' : 'bearish'} candle has closed away from it yet`); continue; }
      if (big === -side) { why.push(`there is a turn here, but the bigger trend is ${word(big)}, against it`); continue; }
      const entry = c, stop = side > 0 ? Math.min(at.lo, low3) - .25 * atr : Math.max(at.hi, high3) + .25 * atr, risk = Math.abs(entry - stop);
      if (!(risk>0) || !Number.isFinite(risk)) continue;
      const next = zones.filter(z => z.side === -side && (side > 0 ? z.lo > entry : z.hi < entry)).map(z => side > 0 ? z.lo : z.hi).sort((a, b) => side * (a - b))[0];
      const target = next ?? entry + side * 2 * risk, rr = Math.abs(target - entry) / risk;
      if (risk > 3 * atr) { why.push('the stop would have to be too far away'); continue; }
      if (rr < 1.5) { why.push(`the next level is too close: only ${rr.toFixed(1)} times the risk`); continue; }
      return { side, entry, stop, target, rr, at };
    }
    const sup = zones.filter(z => z.side > 0).sort((a, b) => b.hi - a.hi)[0], res = zones.filter(z => z.side < 0).sort((a, b) => a.lo - b.lo)[0];
    return { wait: true, why: why.length ? why : ['price is between levels, so there is nothing to react to'], sup, res };
  }

  async function analyse(step = {}, quiet,canContinue=()=>true) {
    const c = cell(), sym = c.sym, tf = c.tf;
    const bigTf = higher(tf), tfs = step.tfs || [...new Set([tf, bigTf, higher(bigTf)])].filter(t => t <= 10080);
    if (typeof TV !== 'undefined' && TV.refreshAnalysis) {
      await TV.refreshAnalysis(sym,[...new Set([...tfs,tf,bigTf])]);
      if(!canContinue() || cell()!==c || c.sym!==sym || c.tf!==tf)return {head:"Interrupted",lines:[]};
    }
    const result=await survey(['ob', 'sd', 'sr', 'fvg'], 3, tfs);
    if(!result || !canContinue())return {head:"Interrupted",lines:[]};
    const {zones,data}=result;
    const d = data[tf] || (await candles(tf)).d, end = Marks.confirmedEnd(d);
    const higherData = data[bigTf] || (await candles(bigTf)).d;
    if (end<60 || Marks.confirmedEnd(higherData)<60) throw Error('More confirmed candles are needed for both trends.');
    const big = trend(higherData);
    const checked = [tf,bigTf].filter((v,i,a)=>a.indexOf(v)===i);
    const delayed = !Rep.on && typeof HZFeed !== 'undefined' && checked.some(t=>{
      const seriesData=t===tf?d:higherData;
      const close=HZFeed.end(seriesData.t[Marks.confirmedEnd(seriesData)],t,tfName(t));
      return Date.now()/1000 > HZFeed.end(close,t,tfName(t))+30;
    });
    const marks = Marks.sessions(d, end).filter(z => /Previous day|Asia/.test(z.name) && !Marks.closedThrough(d, z.name.startsWith('Asia') ? end - 1 : z.i + 1, end, z.side, z.lo, z.hi));
    if(!canContinue() || cell()!==c || c.sym!==sym || c.tf!==tf)return {head:"Interrupted",lines:[]};
    wipe(sym,['ob','sd','sr','fvg','session','trade']);
    for (const z of zones) { const x = data[z.tf]; box(sym, x, z.tf, x.t[z.i], z, title(z), z.side > 0 ? UP : DN, tagOf(z)); }
    for (const z of marks) line(sym, d.t[z.i], z.level, z.name, BLUE, 'session', 'dot', { brk: -z.side, born: d.t[end] });
    const v = delayed ? {wait:true,why:['confirmed data is overdue on the chart or higher timeframe']} : decide(d, zones, big), p = x => price(sym, x);
    const lines = [`Trend: ${word(trend(d))} on ${tfName(tf)}, ${word(big)} on ${tfName(bigTf)}. Levels from ${Object.keys(data).map(Number).map(tfName).join(', ')}.`];
    lines.push(`${Rep.on?'Replay · ':''}Confirmed ${tfName(tf)} bar opened ${new Date(d.t[end]*1000).toISOString().slice(0,16).replace('T',' ')} UTC. Close ${p(d.c[end])}.`);
    let head;
    if (v.wait) {
      head = 'Wait. No confirmed setup';
      lines.push(`Why: ${v.why.join('; ')}.`);
      if (v.sup) lines.push(`Buy only if price reaches ${p(v.sup.lo)} to ${p(v.sup.hi)} (${v.sup.strength}/5) and a candle closes back above it.`);
      if (v.res) lines.push(`Sell only if price reaches ${p(v.res.lo)} to ${p(v.res.hi)} (${v.res.strength}/5) and a candle closes back below it.`);
    } else {
      head = `${v.side > 0 ? 'Buy' : 'Sell'} setup at the ${NAMES[v.at.kind]}`;
      const t2 = ahead(d, tf, 24), dg = MK[sym].dg;
      Draw.add(sym, v.side > 0 ? 'long' : 'short', [{ t: d.t[end], p: +v.entry.toFixed(dg) }, { t: t2, p: +v.stop.toFixed(dg) }, { t: t2, p: +v.target.toFixed(dg) }], { by: 'jv', tag: 'trade', born: d.t[end] });
      lines.push(`Entry ${p(v.entry)}, stop ${p(v.stop)}, target ${p(v.target)} (${v.rr.toFixed(1)} times the risk). Level strength ${v.at.strength}/5.`, `The last closed candle turned away from the level. If price closes back through ${p(v.stop)}, the idea is wrong.`);
    }
    lines.push('This is a rules-based read, not a tested edge or advice. Nothing has been placed.');
    lastMarks = { do: 'analyse', tfs: step.tfs };
    if (!quiet) { const step = { do: 'mark', kinds: ['ob', 'sd', 'sr', 'fvg'], side: 0, each: 3, tfs, also: true }; LIVE[sym] = { step, seen: d.t[end], n: mine(sym, step.kinds).length }; keep(); }
    return { head: `${MK[sym].name} ${tfName(tf)}: ${head}`, lines };
  }

  /* Each time a candle closes: rework the marks, and take away any exact line or zone that has been closed through. */
  let tending = false;
  async function tend() {
    if (tending || document.hidden || !cell()) return; tending = true;
    try {
      const sym = cell().sym, live = LIVE[sym]; if (!Draw.list(sym).some(s => s.by === 'jv') && !live?.step) return;
      const tf = Math.min(...(live?.step?.tfs || [cell().tf])), { d } = await candles(tf), end = Marks.confirmedEnd(d);if(end<0)return;
      for (const s of [...mine(sym, ['manual'])]) {
        if (!s.brk) continue;
        let k = end; while (k >= 0 && d.t[k] + tf * 60 > s.born) k--;             // only candles that closed after it was drawn
        const ps = s.pts.map(p => p.p);
        if (Marks.closedThrough(d, k + 1, end, -s.brk, Math.min(...ps), Math.max(...ps))) { toast(`Broken and removed: ${s.text || 'line'}`); Draw.delete(s); }
      }
      for (const t of [...mine(sym, ['trade'])]) {                               // a setup is over once price closes past its stop or target
        const [, stop, target] = t.pts, long = t.kind === 'long';
        for (let k = end; k >= 0 && d.t[k] > t.born; k--) if (long ? d.c[k] < stop.p || d.h[k] >= target.p : d.c[k] > stop.p || d.l[k] <= target.p) { toast('Setup finished and removed from the chart'); Draw.delete(t); break; }
      }
      if (live?.step && live.seen !== d.t[end] && cell().sym === sym) {
        if (live.n && !mine(sym).length) { delete LIVE[sym]; keep(); return; }      // the person removed them all
        const chat0 = lastMarks; await mark(live.step, true); lastMarks = chat0; live.seen = d.t[end]; live.n = mine(sym, live.step.kinds).length; keep();
      }
    } catch (e) { console.warn('jarvis', e.message); } finally { tending = false; }
  }
  setInterval(() => { if (document.querySelector('#boot') == null) tend(); }, 5000);

  async function manual(step,canContinue=()=>true) {
    const { c, d } = await candles(), sym = c.sym, last = d.c[d.c.length - 1], p = x => price(sym, x);
    if(!canContinue())return {head:'Interrupted',lines:[]};
    const near = v => Math.abs(v / last - 1) < .4;
    if (step.do === 'line') {
      if (!near(step.p)) return { head: 'Not drawn', lines: [`${p(step.p)} is a long way from the ${MK[sym].name} price (${p(last)}). Check the number or the market.`] };
      const text = step.text ? step.text[0].toUpperCase() + step.text.slice(1) : '';
      Draw.add(sym, 'hline', [{ t: d.t[d.t.length - 1], p: step.p }], { color: AMBER, width: 1, text, by: 'jv', tag: 'manual', brk: step.p >= last ? 1 : -1, born: d.t[d.t.length - 1] });
      return { head: 'Drawn', lines: [`${text || 'Line'} at ${p(step.p)}`] };
    }
    const lo = Math.min(step.a, step.b), hi = Math.max(step.a, step.b);
    if (!near(lo) || !near(hi)) return { head: 'Not drawn', lines: [`Those numbers are a long way from the ${MK[sym].name} price (${p(last)}). Check them.`] };
    const text = step.text ? step.text[0].toUpperCase() + step.text.slice(1) : `Zone ${p(lo)} to ${p(hi)}`;
    box(sym, d, c.tf, d.t[Math.max(0, d.t.length - 80)], { lo, hi }, text, lo > last ? DN : hi < last ? UP : AMBER, 'manual', lo > last ? { brk: 1, born: d.t[d.t.length - 1] } : hi < last ? { brk: -1, born: d.t[d.t.length - 1] } : {});
    return { head: 'Drawn', lines: [`${text}: ${p(lo)} to ${p(hi)}`] };
  }

  async function perform(steps,canContinue=()=>true) {
    if(typeof innerWidth!=='undefined'&&innerWidth<861&&typeof view==='function'&&steps.some(s=>['market','tf','mark','analyse','line','zone','clear'].includes(s.do)))view('chart');
    let out = null;
    for (const s of steps) {
      if(!canContinue())return {head:'Interrupted',lines:[]};
      if (s.do === 'market') { await setSym(s.sym,canContinue); out = { head: MK[s.sym].name, lines: [] }; }
      else if (s.do === 'tf') { await TV.ui.goTf(s.tf,canContinue); out = { head: tfName(s.tf), lines: [] }; }
      else if (s.do === 'mark') out = await mark(s,false,canContinue);
      else if (s.do === 'analyse') out = await analyse(s,false,canContinue);
      else if (s.do === 'clear') { const sym = cell().sym, n = mine(sym, s.kinds).length; wipe(sym, s.kinds); delete LIVE[sym]; keep(); out = { head: n ? `Removed ${n} of my markings` : 'There was nothing of mine to remove', lines: [] }; }
      else out = await manual(s,canContinue);
    }
    return out;
  }

  /* a small card over the chart, so the answer never covers what was drawn */
  function card(r) {
    let el = document.getElementById('jcard');
    if (!el) { el = document.createElement('div'); el.id = 'jcard'; el.setAttribute('role', 'status'); document.body.append(el); }
    el.innerHTML = `<div class="jh"><b>${esc(r.head)}</b><button aria-label="Close">×</button></div>${r.lines.length ? `<ul>${r.lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}`;
    el.hidden = false; el.querySelector('button').onclick = () => { el.hidden = true; };
    clearTimeout(card.t); if (!r.lines.length) card.t = setTimeout(() => { el.hidden = true; }, 2500);
  }

  let queue = Promise.resolve();
  function run(text, steps) {
    queue = queue.then(async () => {
      try {
        const r = await perform(steps);
        card(r);
        const ch = chat(); ch.msgs.push({ id: uid(), role: 'u', text }, { id: uid(), role: 'a', text: [r.head, ...r.lines].join('\n'), steps: [], cards: [] }); ch.at = Date.now(); if (ch.title === 'New chat') ch.title = text.slice(0, 42); saveChat(ch); paintChat();
      } catch (e) { console.warn('jarvis', e.message); card({ head: 'That did not work', lines: [e.message] }); }
    });
    return queue;
  }

  // Split explicit clauses before the single-command parser. Preserve prices
  // (2,350), zone endpoints ("2350 and 2360"), and coupled drawing terms
  // ("support and resistance", "long and short", "supply and demand").
  function splitCommands(input) {
    const q=String(input||'').trim().replace(/^(?:right|okay|ok)[, ]+(?=\w)/i,'');
    const verb='(?:please\\s+)?(?:draw|mark|plot|highlight|show|hide|clear|remove|delete|add|put|switch|change|go|move|take|bring|open|close|use|set|find|analyse|analyze|zoom|do|redo|run|pull|make|create|turn|select|sketch|outline|map|annotate|point|look|reset|buy|sell|enter|place|execute|submit|cancel|modify)';
    const separator=new RegExp('(?:\\s*[;\\n]+\\s*|\\s*(?:,\\s*)?\\b(?:and\\s+then|then|after that)\\b[,:]?\\s+|\\s+and\\s+(?='+verb+'\\b)|,\\s+(?='+verb+'\\b))','ig');
    return q.split(separator).map(p=>p.trim()).filter(Boolean);
  }
  function localClause(text,basic,fast) {
    if(fenced(wording(text)))return null;
    // Explicit TV UI actions take precedence for clear/remove indicator and
    // chart-only controls; a generic mark parser must not swallow them.
    if((window.TVBasicPriority?.(text)||/^(?:clear|remove|delete|hide|turn off)\b/i.test(wording(text)))&&basic?.(text,true))return {type:'basic',text};
    if(fast?.(text))return {type:'fast',text};
    const steps=parse(text);
    if(steps)return {type:'steps',text,steps};
    if(basic?.(text,true))return {type:'basic',text};
    return null;
  }
  async function planCompound(text,{fast,basic=window.TVBasic,context,signal}={}) {
    const parts=splitCommands(text);
    if(parts.length<2)return null;
    if(parts.length>12)return {error:'Too many chart actions in one request. Limit is 12.',plans:[]};
    if(parts.some(p=>fenced(wording(p))))return {error:'That includes a non-chart or order instruction. No chart changes were made.',plans:[]};
    const plans=parts.map(p=>localClause(p,basic,fast)),unknown=[];
    for(let i=0;i<plans.length;i++)if(!plans[i])unknown.push(i);
    if(unknown.length){
      // Ask once for all unresolved clauses, never re-translate or duplicate
      // already-understood actions. Only accept a clear ordered mapping.
      const phrases=unknown.map(i=>parts[i]).join(' then ');
      if(phrases.length>1200)return {error:'The unresolved actions are too long to translate safely. No chart changes were made.',plans:[]};
      const translated=await translatePlan(phrases,{context,fast,signal});
      if(!translated?.length||(unknown.length>1&&translated.length!==unknown.length))
        return {error:'I could not safely understand every chart action: '+unknown.map(i=>parts[i]).join('; ')+'. No chart changes were made.',plans:[]};
      const mapped=translated.map(p=>localClause(p,basic,fast));
      if(mapped.some(p=>!p))return {error:'I could not safely translate every chart action. No chart changes were made.',plans:[]};
      if(unknown.length===1)plans[unknown[0]]={type:'batch',text:parts[unknown[0]],plans:mapped};
      else unknown.forEach((i,k)=>plans[i]=mapped[k]);
    }
    return {plans};
  }
  async function executeCompound(plan,{runFast,basic=window.TVBasic,canContinue=()=>true}={}) {
    if(!plan||plan.error||!plan.plans?.length)throw new Error(plan?.error||'No chart actions were understood.');
    const flat=plan.plans.flatMap(p=>p.type==='batch'?p.plans:[p]);
    if(flat.some(p=>!p||fenced(wording(p.text))||p.type==='basic'&&!basic?.(p.text,true)||p.type==='fast'&&!runFast||!['steps','basic','fast'].includes(p.type)))
      throw new Error('One or more chart actions are unavailable. No chart changes were made.');
    const results=[];
    for(const p of flat){
      if(!canContinue()){results.push('Call ended or paused. Remaining actions were not run.');break;}
      try{
        let result;
        if(p.type==='steps'){const r=await perform(p.steps,canContinue);result=r?[r.head,...r.lines].join('\n'):null}
        else if(p.type==='fast')result=await runFast(p.text,canContinue);
        else{
          const ok=await basic(p.text,false,true);
          if(!ok)throw new Error('Chart did not accept the action.');
          result=typeof ok==='string'?ok:/^(?:draw|use)\b/i.test(p.text)?'Drawing tool selected; specify its points or tap the chart.':'Chart action: '+p.text;
        }
        results.push(result||('Chart action: '+p.text));
      }catch(e){
        results.push('Stopped at "'+p.text+'": '+e.message+'. Remaining actions were not run.');
        break;
      }
    }
    return results.join('\n');
  }
  function queueCompound(text,plan,basic){
    queue=queue.then(async()=>{
      try{
        const result=await executeCompound(plan,{basic});card({head:'Chart actions',lines:result.split('\n')});
        const ch=chat();ch.msgs.push({id:uid(),role:'u',text},{id:uid(),role:'a',text:result,steps:[],cards:[]});
        saveChat(ch);paintChat();
      }catch(e){card({head:'That did not work',lines:[e.message]})}
    });
  }

  /* Typed and voice paths validate the entire chain before any mutation. */
  function handle(text,dry,basic) {
    const parts=splitCommands(text);
    if(parts.length>1){
      if(parts.length>12)return false;
      const plans=parts.map(p=>localClause(p,basic));
      if(plans.some(p=>!p))return false;
      if(!dry)queueCompound(text,{plans},basic);
      return true;
    }
    if(fenced(wording(text)))return false;
    const p=localClause(text,basic);
    if(!p)return false;
    if(!dry){if(p.type==='steps')run(text,p.steps);else return basic(text)}
    return true;
  }

  /* Anything said in another way: Jarvis on the site puts it into words this page knows (owner sign-in). */
  async function translatePlan(text,{context,fast,signal}={}) {
    if (['127.0.0.1', 'localhost'].includes(location.hostname) && !window.HZ_TEST) return null;
    if (fenced(wording(text))) return null;
    try {
      const r=await fetch('/api/scanner/ask/chart',{method:'POST',credentials:'same-origin',signal,
        headers:{'Content-Type':'application/json','x-hazway-request':'1'},body:JSON.stringify({q:text.slice(0,1200),context})});
      const j=r.ok?await r.json():null;
      const got=j?.commands;
      // All translated commands must be understood before any chart change.
      if(!j?.ok||!Array.isArray(got)||!got.length||got.length>12||!got.every(c=>typeof c==='string'&&c.length<=160&&(!fenced(wording(c))&&(parse(c)||window.TVBasic?.(c,true)||fast?.(c)))))return null;
      const numeric = x => (x.match(/\b\d+(?:,\d{3})*(?:\.\d+)?\b/g)||[]).map(v=>v.replace(/,/g,''));
      const spokenNumbers = new Set(numeric(text));
      if (got.some(c=>/^(?:line|zone|alert me)\b/i.test(c)&&numeric(c).some(n=>!spokenNumbers.has(n))))return null;
      return got;
    } catch { return null; }
  }
  async function translate(text) {
    if(splitCommands(text).length>1){const p=await planCompound(text);if(!p||p.error)return false;queueCompound(text,p,window.TVBasic);return true;}
    const good=await translatePlan(text);if(!good)return false;
    for(const c of good)handle(c,false,window.TVBasic);
    return true;
  }
  async function performVoiceCommands(commands) {
    if(!Array.isArray(commands)||!commands.length||commands.length>12)throw new Error('One or more chart actions were not understood.');
    const plans=commands.map(c=>localClause(c,window.TVBasic));
    if(plans.some(p=>!p))throw new Error('One or more chart actions were not understood.');
    return executeCompound({plans});
  }

  return { speechText, splitCommands, classifyClause:(text,{basic=window.TVBasic,fast}={})=>localClause(text,basic,fast), planCompound, executeCompound, actionAllowed: text=>!fenced(wording(text)), translatePlan, performVoiceCommands, whenIdle: () => queue, stop: sym => { delete LIVE[sym]; keep(); }, parse, handle, translate, mark, analyse, decide, perform, tend, live: () => LIVE };
})();
