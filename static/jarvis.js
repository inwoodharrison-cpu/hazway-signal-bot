/* Jarvis / Talk to Hazway. Wake-word listening, instant screen actions, neural speech.
   Parser is shared with Node tests. Runtime talks only to this page and its own server. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.HazwayJarvis = api;
})(typeof self !== "undefined" ? self : this, function () {
  const WAKE_RE = /\b(?:hey |ok |okay )?(?:jarvis|jarvish|hazway|hasway|has way|haz way)\b/i;
  const NAMES = {
    XAUUSD: "gold|xau|xauusd", XAGUSD: "silver|xag|xagusd", USOIL: "oil|crude|wti|us oil|usoil",
    UKOIL: "brent|uk oil|ukoil", NATGAS: "natural gas|nat gas|natgas", COPPER: "copper",
    NAS100: "nasdaq|nas|nas100|us100|ustec", US30: "dow|dow jones|us30|wall street",
    SPX500: "s and p|sp500|spx|us500|spx500", US2000: "russell|us2000", GER40: "dax|germany|ger40|de40",
    UK100: "ftse|uk100", BTCUSD: "bitcoin|btc|btcusd", ETHUSD: "ethereum|eth|ether|ethusd",
    SOLUSD: "solana|sol", XRPUSD: "ripple|xrp", GBPUSD: "cable|pound|pound dollar|sterling|gbpusd",
    EURUSD: "euro|euro dollar|eurusd", USDJPY: "yen|dollar yen|usdjpy", GBPJPY: "pound yen|gbpjpy",
    AUDUSD: "aussie|audusd", NZDUSD: "kiwi|nzdusd", USDCAD: "loonie|usdcad",
  };
  const TF_WORDS = [
    [1, /\b(?:1|one)[ -]?(?:m|min|mins|minute|minutes)\b/],
    [5, /\b(?:5|five)[ -]?(?:m|min|mins|minute|minutes)\b/],
    [15, /\b(?:15|fifteen)[ -]?(?:m|min|mins|minute|minutes)\b/],
    [30, /\b(?:30|thirty)[ -]?(?:m|min|mins|minute|minutes)\b/],
    [60, /\b(?:1|one)[ -]?(?:h|hr|hour|hours)\b|\bhourly\b|\b1h\b/],
    [240, /\b(?:4|four)[ -]?(?:h|hr|hour|hours)\b|\b4h\b/],
    [1440, /\b(?:1|one)[ -]?(?:d|day|daily)\b|\bdaily\b|\b1d\b/],
  ];
  const LIVE_BLOCK = /\b(?:go live|enable live|turn on live|real money|real account|scanner[ _]?live|scanner[ _]?auto[ _]?live|auto live|live trading on|enable real|switch live on)\b/i;
  const ORDER_BLOCK = /\b(?:buy|sell|close|place|open)\b.{0,24}\b(?:trade|order|position|gold|bitcoin|eurusd)\b|\b(?:buy|sell) (?:gold|bitcoin|btc|eurusd|nasdaq)\b/i;
  const PREWARM = ["Welcome, Haz. Listening.", "Gold.", "Bitcoin.", "Strategy.", "News.", "Trades."];

  const clean = (text) => String(text || "").toLowerCase().replace(/['']/g, "").replace(/&/g, " and ").replace(/[^a-z0-9+/ ]+/g, " ").replace(/\s+/g, " ").trim();
  const tfName = (tf) => ({ 1: "1 minute", 5: "5 minute", 15: "15 minute", 30: "30 minute", 60: "1 hour", 240: "4 hour", 1440: "1 day" }[tf] || "chart");
  const nice = (sym) => ({ XAUUSD: "Gold", BTCUSD: "Bitcoin", ETHUSD: "Ethereum", NAS100: "Nasdaq", US30: "Dow", SPX500: "S and P", USOIL: "oil" }[sym] || sym);

  function wake(text) {
    const q = clean(text), m = WAKE_RE.exec(q);
    if (!m) return { hit: false, rest: q, name: null, only: false };
    const name = m[0].replace(/^(?:hey|ok|okay) /, "").trim();
    const rest = (q.slice(0, m.index) + " " + q.slice(m.index + m[0].length)).replace(/\s+/g, " ").trim();
    return { hit: true, rest, name, only: !rest };
  }

  function market(q, symbols) {
    q = clean(q);
    const pool = (symbols && symbols.length ? symbols : Object.keys(NAMES)).map((s) => String(s).toUpperCase());
    const flat = q.replace(/\b([a-z]{3}) ?\/ ?([a-z]{3})\b/g, "$1$2");
    const two = flat.replace(/\b([a-z]{3}) ([a-z]{3})\b/g, "$1$2");
    for (const s of pool) if (new RegExp("\\b" + s.toLowerCase() + "\\b").test(flat) || new RegExp("\\b" + s.toLowerCase() + "\\b").test(two)) return s;
    let hit = null, best = 0;
    for (const [sym, aliases] of Object.entries(NAMES)) {
      if (symbols && symbols.length && !pool.includes(sym) && sym !== "XAUUSD") continue;
      for (const w of aliases.split("|")) if (w.length > best && new RegExp("\\b" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b").test(q)) { hit = sym; best = w.length; }
    }
    return hit;
  }

  function timeframe(q) {
    q = clean(q);
    for (const [minutes, pat] of TF_WORDS) if (pat.test(q)) return minutes;
    return null;
  }

  function chartTf(sym, asked) {
    asked = asked ? +asked : null;
    const gold = String(sym || "").toUpperCase() === "XAUUSD";
    if (asked === 1 || asked === 5) return [gold ? 5 : 15, asked];
    if ([15, 30, 60, 240, 1440].includes(asked)) return [asked, asked];
    if (asked) return [60, asked];
    return [gold ? 5 : 60, null];
  }

  function parse(text, symbols) {
    const heard = wake(text);
    const q = heard.hit ? heard.rest : clean(text);
    const out = { q, raw: clean(text), wake: heard.hit, wake_only: heard.only, do: "unknown", say: "" };
    if (heard.only) return Object.assign(out, { do: "greet", say: "Welcome, Haz. Listening." });
    if (!q) return Object.assign(out, { do: "unknown", say: "I didn't catch that." });
    if (LIVE_BLOCK.test(q)) return Object.assign(out, { do: "block", say: "Real-money trading stays locked." });
    const visualTrades=q.match(/^(?:(?:please|can you|could you|would you|will you) )?(?:show(?: me)?|display|open(?: up)?|pull up|bring up|take me to|go to|view) (?:the |my |our |all (?:the )?)?(?:(?:today s|todays|today|past|previous|recent|closed|open|paper|gold|xauusd) ){0,4}(?:trades|trade history|trade book|trade log|positions)(?: (?:weve|we ve|we have|we) (?:made|taken|opened|closed)| today| so far)?(?: please)?$/);
    if(visualTrades){
      const qualifiers=q.replace(/^(?:(?:please|can you|could you|would you|will you) )?(?:show(?: me)?|display|open(?: up)?|pull up|bring up|take me to|go to|view) /,'').split(/\b(?:trades|trade history|trade book|trade log|positions)\b/)[0];
      const day=/\b(?:today|todays)\b|today s/.test(q),closed=/\bclosed\b/.test(qualifiers),opened=/\bopen\b/.test(qualifiers)||/^open (?:paper )?(?:trades|positions)$/.test(q);
      const gold=/\b(?:gold|xauusd)\b/.test(qualifiers);
      const scope=(gold?"gold-":"")+(day?(closed?"today-closed":opened?"today-open":"today"):closed?"closed":opened?"open":"all");
      return Object.assign(out,{do:"trades",visual:true,scope,go:"results",say:"Showing paper trade records."});
    }
    const explicitNav=q.match(/^(?:(?:please|can you|could you|would you|will you) )?(?:open(?: up)?|show(?: me)?|display|view|go to|take me to|switch to|pull up|bring up) (?:the |my |our )?(?:hazway )?(scanner desk|scanner flow|3d brain|gold signal bot|published signal calls|strategy league|strategy competition|missed opportunities|missed setups|skipped trades|rejected setups|weekly review|external signal research|external research|hazview screener|market screener|chart jarvis|bots and agents|all agents|risk settings|trade history review|technical bias|market analysis)(?: please)?$/);
    if(explicitNav){
      const map={"scanner desk":"live","scanner flow":"flow","3d brain":"brain","gold signal bot":"workspace-gold","published signal calls":"workspace-gold","strategy league":"workspace-competition","strategy competition":"workspace-competition","missed opportunities":"workspace-skipped","missed setups":"workspace-skipped","skipped trades":"workspace-skipped","rejected setups":"workspace-skipped","weekly review":"workspace-review","external signal research":"workspace-external","external research":"workspace-external","hazview screener":"workspace-screener","market screener":"workspace-screener","chart jarvis":"workspace-jarvis","bots and agents":"bots","all agents":"bots","risk settings":"settings","trade history review":"results","technical bias":"trade-room","market analysis":"trade-room"};
      return Object.assign(out,{do:"nav",go:map[explicitNav[1]],focus:/technical bias|market analysis/.test(explicitNav[1])?"analysis":undefined,say:"Opening "+explicitNav[1]+"."});
    }
    const workspaceMatch=q.match(/^(?:(?:please|can you|could you|would you) )?(?:open(?: up)?|show(?: me)?|go to|take me to|switch to|pull up|bring up) (?:the )?(?:hazway )?(trade room|gold trade room|workspace|all apps|core|command cent(?:re|er)|strategy os|os|hazview|order flow|market replay|trading coach|lot calculator|training centre|trading groups)(?: please)?$/);
    if(workspaceMatch){
      const map={"trade room":"trade-room","gold trade room":"trade-room","workspace":"workspace","all apps":"workspace","core":"workspace-command","command centre":"workspace-command","command center":"workspace-command","strategy os":"workspace-os","os":"workspace-os","hazview":"workspace-chart","order flow":"workspace-orderflow","market replay":"workspace-replay","trading coach":"workspace-coach","lot calculator":"workspace-lots","training centre":"workspace-training","trading groups":"workspace-groups"};
      return Object.assign(out,{do:"nav",go:map[workspaceMatch[1]],say:""});
    }
    const chartOpen = /\b(?:show|open|display|pull up|switch to|chart)\b/.test(q) && !/\b(?:trade|order|position|buy|sell)\b/.test(q);
    const navOpen = /\b(?:open|show|go to|take me to)\b.{0,18}\b(?:trades|news|auto|markets|settings|strategy|strategies|lab|bots|brain|ideas|results|live)\b/.test(q);
    if (ORDER_BLOCK.test(q) && !chartOpen && !navOpen && !/\b(?:show|chart|what|whats|how)\b/.test(q)) return Object.assign(out, { do: "block", say: "I can't place trades by voice." });
    if (/\b(?:kill switch|killswitch|emergency stop)\b/.test(q)) return Object.assign(out, { do: "kill", go: "settings", say: "Kill switch is on screen. Confirm it there." });
    if (/\b(?:pause trading|pause the (?:bot|scanner)|pause new trades)\b/.test(q) || q === "pause" || q === "pause trading") return Object.assign(out, { do: "pause", go: "settings", say: "Opening Settings to pause new trades." });
    if (/\b(?:resume trading|unpause|resume the (?:bot|scanner))\b/.test(q)) return Object.assign(out, { do: "resume", go: "settings", say: "Opening Settings to resume." });
    const draw = drawIntent(q);
    if (draw) return Object.assign(out, draw);
    if (isQuestion(q) && !/\b(?:show|open|go to|take me to)\b.{0,18}\b(?:chart|gold|bitcoin|news|trades|auto|markets|settings|strategy|lab|bots|brain)\b/.test(q)) return Object.assign(out, { do: "ask", say: "" });
    const tf = timeframe(q), sym = market(q, symbols);
    if (tf && !sym && q.split(" ").length <= 6 && !/\b(?:news|trade|trades)\b/.test(q)) return Object.assign(out, { do: "timeframe", tf: chartTf("XAUUSD", tf)[0], asked_tf: tf, say: tfName(chartTf("XAUUSD", tf)[0]).replace(" minute", "-minute") + "." });
    const wantsChart = /\b(?:chart|charts|candle|candles|graph)\b/.test(q) || (sym && tf) || (sym && /\b(?:show|open|display|pull up|switch to)\b/.test(q));
    if (wantsChart || (sym && tf)) {
      const [use, asked] = chartTf(sym || "XAUUSD", tf);
      const name = sym || "XAUUSD";
      const note = asked && use !== asked ? " Closest size is " + tfName(use) + "." : "";
      return Object.assign(out, { do: "chart", sym: name, tf: use, asked_tf: asked, say: nice(name) + "." + note });
    }
    if (/\b(?:news|headlines|high impact|calendar)\b/.test(q) && !/\bwhy\b/.test(q)) return Object.assign(out, { do: "news", go: "markets", mk: "news", high: /\bhigh impact\b/.test(q), say: "News." });
    if (/\b(?:p and l|pnl|p l|profit and loss|whats my p)\b/.test(q) || (/\b(?:trade|trades|traded|trading)\b/.test(q) && /\b(?:today|so far|any|show|been|open|go)\b/.test(q)) || q === "trades" || q === "open trades") return Object.assign(out, { do: "trades", go: "auto", say: "Trades." });
    if (/\b(?:settings)\b/.test(q) && /\b(?:show|open|go|take me)\b/.test(q)) return Object.assign(out, { do: "nav", go: "settings", say: "Settings." });
    if (/\b(?:show|open|go to|goto|take me to)\b.{0,18}\b(?:auto|ideas)\b|\bauto trader\b|\bideas\b/.test(q) || q === "auto" || q === "show auto" || q === "ideas") return Object.assign(out, { do: "nav", go: "auto", say: "Auto." });
    if (/\b(?:show|open|go to|take me to)\b.{0,18}\b(?:markets|market)\b/.test(q) || q === "markets") return Object.assign(out, { do: "nav", go: "markets", say: "Markets." });
    if (/\b(?:show|open|go to|take me to)\b.{0,18}\b(?:results|result)\b/.test(q)) return Object.assign(out, { do: "nav", go: "results", say: "Results." });
    if (/\b(?:strategy page|strategies|strategy lab|open strategy|open lab|take me to the strategy|take me to strategy)\b/.test(q) || /\b(?:show|open|go to|take me to)\b.{0,18}\b(?:lab|strategy|strategies)\b/.test(q) || q === "lab" || q === "strategy" || q === "strategies") return Object.assign(out, { do: "nav", go: "lab", say: "Strategy." });
    if (/\b(?:show|open|go to|take me to)\b.{0,22}\b(?:hazway city|the city|city)\b/.test(q) || q === "city" || q === "hazway city" || q === "open city") return Object.assign(out, { do: "city", go: "/city", say: "City." });
    if (/\b(?:show|open|go to|take me to)\b.{0,18}\bbots\b/.test(q) || q === "bots") return Object.assign(out, { do: "nav", go: "bots", say: "Bots." });
    if (/\b(?:show|open|go to|take me to)\b.{0,18}\b(?:brain|live|board|home)\b/.test(q) || q === "brain" || q === "show brain") return Object.assign(out, { do: "nav", go: "live", say: "Brain." });
    if (/\b(?:status|whats the status|are you (?:there|online)|system status)\b/.test(q)) return Object.assign(out, { do: "status", go: "auto", say: "Checking status." });
    if (/\b(?:mute|unmute|voice off|voice on|silence)\b/.test(q)) return Object.assign(out, { do: "mute", say: "Toggling spoken replies." });
    if (/\b(?:stop listening|thats all|goodbye|hang up|end call)\b/.test(q)) return Object.assign(out, { do: "standby", say: "Standing by." });
    return Object.assign(out, { do: "ask" });
  }

  function isQuestion(q) {
    q = clean(q);
    return /^(?:what|whats|why|how|when|where|who|is|are|am|does|did|do|has|have|any|can you tell)\b/.test(q) || /\b(?:bullish|bearish|overbought|oversold|the trend|key levels)\b/.test(q);
  }

  function drawIntent(q) {
    q = clean(q);
    if (/\b(?:clear|remove)\b.{0,18}\b(?:levels|drawings|lines|marks)\b/.test(q) || ["clear levels", "clear drawings", "remove lines", "clear lines", "remove drawings"].includes(q)) return { do: "draw", mode: "clear", say: "Cleared the levels." };
    if (!/\b(?:draw|mark|plot)\b/.test(q)) return null;
    const support = /\bsupport\b/.test(q), resist = /\bresistance\b/.test(q);
    if (support && !resist) return { do: "draw", mode: "support", say: "Drawing support." };
    if (resist && !support) return { do: "draw", mode: "resistance", say: "Drawing resistance." };
    if (support || resist || /\b(?:key levels|highs and lows|support and resistance|the levels|levels)\b/.test(q)) return { do: "draw", mode: "both", say: "Marking key levels." };
    return null;
  }

  function ema(closes, n) {
    if (!closes.length) return [];
    const k = 2 / (n + 1);
    let e = closes[0];
    return closes.map((c, i) => { e = i ? c * k + e * (1 - k) : c; return e; });
  }

  function rsi(closes, n) {
    n = n || 14;
    if (closes.length <= n) return null;
    let gain = 0, loss = 0;
    for (let i = 1; i <= n; i++) { const d = closes[i] - closes[i - 1]; if (d >= 0) gain += d; else loss -= d; }
    gain /= n; loss /= n;
    for (let i = n + 1; i < closes.length; i++) {
      const d = closes[i] - closes[i - 1];
      gain = (gain * (n - 1) + Math.max(d, 0)) / n;
      loss = (loss * (n - 1) + Math.max(-d, 0)) / n;
    }
    if (!loss) return 100;
    return 100 - 100 / (1 + gain / loss);
  }

  function swings(bars, left) {
    left = left || 3;
    const highs = [], lows = [];
    for (let i = left; i < bars.length - left; i++) {
      const h = bars[i][2], l = bars[i][3];
      let hi = true, lo = true;
      for (let j = i - left; j <= i + left; j++) { if (bars[j][2] > h) hi = false; if (bars[j][3] < l) lo = false; }
      if (hi) highs.push(h);
      if (lo) lows.push(l);
    }
    return { highs, lows };
  }

  function cluster(levels, tol) {
    const sorted = levels.slice().sort((a, b) => a - b), out = [];
    sorted.forEach((px) => {
      const hit = out.find((c) => Math.abs(c.price - px) <= tol);
      if (hit) { hit.price = (hit.price * hit.n + px) / (hit.n + 1); hit.n += 1; }
      else out.push({ price: px, n: 1 });
    });
    return out.sort((a, b) => b.n - a.n || a.price - b.price);
  }

  function analyzeBars(bars, price) {
    const rows = (bars || []).filter((b) => b && b.length >= 5);
    if (rows.length < 20) return null;
    const closes = rows.map((b) => +b[4]);
    const last = price != null ? +price : closes[closes.length - 1];
    const e20 = ema(closes, 20), e50 = ema(closes, Math.min(50, closes.length));
    const ema20 = e20[e20.length - 1], ema50 = e50[e50.length - 1];
    const sw = swings(rows, 3);
    const span = Math.max(...rows.slice(-40).map((b) => b[2])) - Math.min(...rows.slice(-40).map((b) => b[3]));
    const tol = Math.max(span * 0.04, Math.abs(last) * 0.0008);
    const supports = cluster(sw.lows.filter((p) => p < last), tol).sort((a, b) => b.price - a.price).slice(0, 3);
    const resistances = cluster(sw.highs.filter((p) => p > last), tol).sort((a, b) => a.price - b.price).slice(0, 3);
    const look = closes[Math.max(0, closes.length - 16)];
    const move = look ? ((last - look) / look) * 100 : 0;
    let bias = "ranging";
    if (last > ema20 && ema20 > ema50 && move >= 0) bias = "bullish";
    else if (last < ema20 && ema20 < ema50 && move <= 0) bias = "bearish";
    else if (last > ema20 && last > ema50) bias = "bullish";
    else if (last < ema20 && last < ema50) bias = "bearish";
    const mom = rsi(closes, 14);
    return {
      price: last, ema20, ema50, bias, rsi: mom, move,
      support: supports.map((x) => x.price),
      resistance: resistances.map((x) => x.price),
      momentum: mom == null ? "steady" : mom >= 70 ? "overbought" : mom <= 30 ? "oversold" : "steady",
    };
  }

  function levelMarks(analysis, mode) {
    if (!analysis || mode === "clear") return [];
    const marks = [];
    if (mode === "support" || mode === "both") analysis.support.forEach((px, i) => marks.push({ price: px, title: "S" + (i + 1), color: i ? "#2bb673" : "#1fa88a" }));
    if (mode === "resistance" || mode === "both") analysis.resistance.forEach((px, i) => marks.push({ price: px, title: "R" + (i + 1), color: i ? "#e0a100" : "#e25b4a" }));
    return marks;
  }

  function chartSay(analysis, name, tf) {
    if (!analysis) return "I don't have enough candles on that chart yet.";
    const px = (n) => Number(n).toFixed(Math.abs(n) >= 100 ? 2 : 4).replace(/\.?0+$/, "");
    const s = analysis.support[0], r = analysis.resistance[0];
    return name + " on the " + tf + " is " + analysis.bias + " " + (analysis.price > analysis.ema20 ? "above" : "below") + " the 20 and 50 EMA. Nearest support is at " + (s != null ? px(s) : "not clear") + ", resistance around " + (r != null ? px(r) : "not clear") + ".";
  }

  function snapshot(state, intent) {
    const d = state || {}, kind = (intent || {}).do;
    if (kind === "news") {
      const news = d.news || {}, nxt = news.next || {};
      if (nxt.title) return ((intent.high ? "High-impact news: " : "Showing today's news. ") + nxt.title + (nxt.in_min < 90 ? " in " + nxt.in_min + " minutes" : "") + ".");
      if (news.ok) return "Showing today's news. Nothing big is coming up.";
      return "Showing today's news. The calendar is not confirmed.";
    }
    if (kind === "trades") {
      const mt5 = d.mt5;
      if (mt5) {
        const pos = mt5.positions || [], pnl = (+mt5.equity || 0) - (+mt5.day_start || 0), cur = mt5.currency || "";
        const opened = pos.slice(0, 3).map((p) => p.sym + " " + String(p.side || "").toLowerCase()).join(", ") || "none";
        return "Opening today's trades. MT5 " + (mt5.demo ? "demo" : "real") + ": " + pos.length + " open (" + opened + "). P and L " + (pnl >= 0 ? "+" : "") + pnl.toFixed(2) + " " + cur + ".";
      }
      const opened = d.paper_open || [], r = d.today_r;
      return "Opening today's trades. MT5 isn't connected. " + opened.length + " paper trade" + (opened.length === 1 ? "" : "s") + " open." + (typeof r === "number" ? " Paper today " + (r >= 0 ? "+" : "") + r.toFixed(2) + " R." : "");
    }
    if (kind === "status") {
      const auto = d.paused ? "paused" : d.auto ? "on" : "off", mt5 = d.mt5;
      return "Auto is " + auto + ". " + (mt5 && mt5.live ? "MT5 connected" : "MT5 not connected") + ".";
    }
    return (intent && intent.say) || "";
  }

  function dispatch(intent, host) {
    const h = host || {}, ran = [];
    const go = (name, fn) => { ran.push(name); if (typeof fn === "function") fn(); };
    if (!intent) return { ran, say: "" };
    if (intent.do === "chart") go("chart", () => h.openChart && h.openChart(intent.sym, intent.tf));
    else if (intent.do === "news") go("news", () => h.openNews && h.openNews());
    else if (intent.do === "trades") go("trades", () => h.openTrades && h.openTrades(intent));
    else if (intent.do === "timeframe") go("timeframe", () => h.openChart && h.openChart(null, intent.tf));
    else if (intent.do === "city") go("city", () => h.openCity && h.openCity());
    else if (intent.do === "nav" || intent.do === "status" || intent.do === "pause" || intent.do === "resume") go(intent.do, () => h.show && h.show(intent.go || "live",intent));
    else if (intent.do === "kill") go("kill", () => { if (h.show) h.show("settings"); if (h.killAsk) h.killAsk(); });
    else if (intent.do === "mute") go("mute", () => h.toggleMute && h.toggleMute());
    else if (intent.do === "block") go("block");
    else if (intent.do === "greet") go("greet");
    else if (intent.do === "standby") go("standby");
    else go(intent.do || "ask");
    return { ran, say: intent.say || "" };
  }

  function readyIntent(text, listening) {
    const intent = parse(text);
    if (intent.wake_only) return { ok: true, wait: 300, intent };
    const actionable = intent.do && !["unknown", "ask"].includes(intent.do);
    if ((intent.wake || listening) && actionable) return { ok: true, wait: 350, intent };
    if ((intent.wake || listening) && intent.do === "ask" && String(intent.q || "").split(" ").filter(Boolean).length >= 3) return { ok: true, wait: 1600, intent };
    return { ok: false, wait: 0, intent };
  }

  function currentUtterance(results, resultIndex) {
    const list = Array.from(results || []);
    if (!list.length) return { text: "", isFinal: false };
    let start = Math.max(0, Number(resultIndex) || 0);
    if (start >= list.length) start = list.length - 1;
    // Never join finalized history. A stuck resultIndex of 0 still yields only the latest result.
    if (start === 0 && list.length > 1) start = list.length - 1;
    const slice = list.slice(start);
    const use = slice.length ? slice : list.slice(-1);
    const text = use.map((x) => (x && x[0] && x[0].transcript) || "").join(" ").replace(/\s+/g, " ").trim();
    const last = use[use.length - 1] || list[list.length - 1];
    return { text, isFinal: !!(last && last.isFinal) };
  }

  function commandChunks(text) {
    const q = clean(text);
    if (!q) return [];
    const re = /\b(?:jarvis|jarvish|hazway|hasway|take me to|go to|goto|open|show|pull up|switch to)\b/g;
    const idxs = [];
    let m;
    while ((m = re.exec(q))) idxs.push(m.index);
    if (!idxs.length) return [q];
    const out = [];
    if (idxs[0] > 0) out.push(q.slice(0, idxs[0]).trim());
    for (let i = 0; i < idxs.length; i++) out.push(q.slice(idxs[i], idxs[i + 1] == null ? q.length : idxs[i + 1]).trim());
    return out.filter(Boolean);
  }

  function scanCommands(text, symbols, opts) {
    const final = !!(opts && opts.final);
    const flushChart = !!(opts && opts.flushChart);
    const chunks = commandChunks(text);
    const commands = [];
    let consumed = [];
    for (let i = 0; i < chunks.length; i++) {
      let phrase = chunks[i];
      const next = chunks[i + 1];
      const head = parse(phrase, symbols);
      if (next && head.do === "chart" && !head.asked_tf && parse(next, symbols).do === "timeframe") {
        phrase = phrase + " " + next;
        i += 1;
      }
      const intent = parse(phrase, symbols);
      const last = i === chunks.length - 1;
      if (intent.do === "ask") {
        if (last && !final) return { commands, consumed: consumed.join(" "), pending: phrase, wait: 1600 };
        commands.push(Object.assign({ phrase }, intent));
        consumed.push(phrase);
        continue;
      }
      const complete = intent.do && intent.do !== "unknown";
      if (!complete) {
        if (last && !final) return { commands, consumed: consumed.join(" "), pending: phrase };
        continue;
      }
      if (last && !final && !flushChart && intent.do === "chart" && !intent.asked_tf) {
        return { commands, consumed: consumed.join(" "), pending: phrase, grace: 120 };
      }
      commands.push(Object.assign({ phrase }, intent));
      consumed.push(phrase);
    }
    return { commands, consumed: consumed.join(" "), pending: "" };
  }

  function createCursor() {
    let consumed = "", index = null;
    return {
      reset() { consumed = ""; index = null; },
      ingest(text, resultIndex, isFinal, symbols, flushChart) {
        if (index !== resultIndex) { consumed = ""; index = resultIndex; }
        const q = clean(text);
        let tail = q;
        if (consumed && q.startsWith(consumed)) tail = q.slice(consumed.length).trim();
        else if (consumed) {
          const at = q.indexOf(consumed);
          tail = at >= 0 ? q.slice(at + consumed.length).trim() : q;
        }
        const scanned = scanCommands(tail, symbols, { final: isFinal, flushChart });
        if (scanned.consumed) consumed = (consumed + " " + scanned.consumed).trim();
        return Object.assign({ tail, heard: q }, scanned);
      },
    };
  }

  function createTurnSession() {
    let history = [];
    let generation = 0;
    return {
      generation: () => generation,
      push(transcript, isFinal) {
        const row = [{ transcript: String(transcript || "") }];
        row.isFinal = !!isFinal;
        history.push(row);
        return { results: history.slice(), resultIndex: history.length - 1, generation };
      },
      reset() {
        history = [];
        generation += 1;
        return generation;
      },
      accumulated() {
        return history.map((x) => (x[0] && x[0].transcript) || "").join(" ").trim();
      },
    };
  }

  function createGate() {
    let last = "", at = 0;
    return {
      shouldFire(text) {
        const q = clean(text), now = Date.now();
        if (!q) return false;
        if (q === last && now - at < 1600) return false;
        last = q; at = now;
        return true;
      },
      seen(text) { return clean(text) === last; },
      reset() { last = ""; at = 0; },
    };
  }

  function echoHit(heard, spoken) {
    const a = clean(heard).split(" ").filter(Boolean);
    const b = new Set(clean(spoken).split(" ").filter(Boolean));
    if (!a.length || !b.size) return false;
    return a.filter((w) => b.has(w)).length / a.length >= 0.5;
  }

  function rankVoice(voices) {
    const list = Array.from(voices || []);
    const score = (v) => {
      const n = String((v && v.name) || "") + " " + String((v && v.lang) || "");
      let s = 0;
      if (/ryan/i.test(n) && /natural|neural|online/i.test(n)) s += 120;
      if (/google uk english male/i.test(n)) s += 100;
      if (/\bdaniel\b/i.test(n)) s += 90;
      if (/\barthur\b/i.test(n)) s += 85;
      if (/en-GB/i.test((v && v.lang) || "")) s += 50;
      if (/natural|neural|premium|enhanced/i.test(n)) s += 20;
      if (/^en/i.test((v && v.lang) || "")) s += 10;
      if (/female|zira|hazel|susan/i.test(n)) s -= 15;
      return s;
    };
    return list.sort((a, b) => score(b) - score(a))[0] || null;
  }

  function mount(host) {
    if (typeof document === "undefined") return null;
    const $ = (id) => document.getElementById(id);
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const syn = window.speechSynthesis;
    const KEY = "hazwayJarvis", MUTE = "hazwayVoice";
    let armed = false, rec = null, n = 0, mode = "standby", activeUntil = 0, restartT = 0, speakT = 0, debounceT = 0, silenceT = 0, lastHeard = "", loud = true;
    const voice = "en-GB-RyanNeural";
    const past = [];
    let audio = null, pending = "", gate = createGate(), gen = 0, lastSpeak = "", echoUntil = 0, chartSym = null;
    const cursor = createCursor();
    const blobs = new Map();
    // never listening on its own: every visit starts off, and only a tap turns the microphone on
    try { loud = localStorage.getItem(MUTE) !== "off"; } catch (e) { loud = true; }
    const SILENT = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";
    let actx = null, player = null, source = null;
    const buffers = new Map();
    const raws = new Map();

    const hud = $("hTalk"), panel = $("talk"), capQ = $("tkQ"), capA = $("tkA"), stateEl = $("tkS"), muteBtn = $("tkMute");
    const label = () => mode === "standby" ? "Standby" : mode === "listen" ? 'Listening for "Jarvis"' : mode === "active" ? "Listening" : mode === "speak" ? "Replying" : mode === "think" ? "Thinking" : mode === "error" ? "Microphone unavailable" : "Standby";

    function callDetails(open) {
      const detail=$("tkDetails"),toggle=$("tkToggle");
      if(detail)detail.hidden=!open;
      if(panel)panel.dataset.expanded=String(!!open);
      if(toggle){toggle.setAttribute("aria-expanded",String(!!open));toggle.setAttribute("aria-label",open?"Hide call details":"Show call details");}
    }
    function paint() {
      if (hud) {
        hud.setAttribute("aria-pressed", armed ? "true" : "false");
        hud.dataset.s = mode;
        const span = hud.querySelector("span");
        if (span) span.textContent = armed ? (mode === "listen" ? "Listening" : mode === "active" ? "Listening" : mode === "speak" ? "Speaking" : "Jarvis") : "Call Jarvis";
        hud.setAttribute("aria-label", armed ? "Jarvis, " + label() : "Call Jarvis");
      }
      if (panel) {
        panel.hidden = !armed && mode === "standby";
        panel.dataset.s = mode === "listen" || mode === "active" ? "listen" : mode === "speak" ? "speak" : mode === "think" ? "think" : mode === "error" ? "error" : "idle";
        if(mode==="error")callDetails(true);
      }
      if (stateEl) stateEl.textContent = label();
      const retry = $("tkTap"); if (retry){const title=mode==="error"?"Retry microphone":"Interrupt reply or action";retry.setAttribute("aria-label",title);retry.title=title;}
      if (muteBtn) {
        muteBtn.textContent = loud ? "Sound on" : "Sound off";
        muteBtn.setAttribute("aria-pressed", loud ? "true" : "false");
        muteBtn.setAttribute("aria-label", loud ? "Sound on" : "Sound off");
      }
      document.documentElement.classList.toggle("onCall", armed);
      document.documentElement.dataset.jarvis = mode;
    }

    function persist() { try { localStorage.setItem(KEY, armed ? "armed" : "off"); } catch (e) {} }

    function unlockAudio() {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (AC && !actx) actx = new AC();
        if (actx && actx.state === "suspended") actx.resume();
      } catch (e) {}
      if (!player) {
        player = new Audio();
        player.playsInline = true;
        player.setAttribute("playsinline", "true");
        player.preload = "auto";
      }
      try {
        player.src = SILENT;
        const started = player.play();
        if (started && started.then) started.then(() => { try { player.pause(); } catch (e) {} }).catch(() => {});
      } catch (e) {}
    }

    function stopAudio() {
      clearTimeout(speakT);
      if (source) { try { source.stop(); } catch (e) {} source = null; }
      if (player) { try { player.pause(); } catch (e) {} }
      try { syn && syn.cancel(); } catch (e) {}
    }

    async function neural(text) {
      const key = voice + "|" + text;
      if (buffers.has(key) || raws.has(key)) {
        if (!buffers.has(key) && actx && raws.has(key)) {
          try { buffers.set(key, await actx.decodeAudioData(raws.get(key).slice(0))); } catch (e) {}
        }
        return { buffer: buffers.get(key) || null, raw: raws.get(key) || null };
      }
      const r = await fetch("/api/scanner/jarvis/tts", { method: "POST", headers: { "Content-Type": "application/json", "X-Hazway-Request": "1" }, body: JSON.stringify({ text }) });
      if (!r.ok) throw new Error("tts");
      const raw = await r.arrayBuffer();
      if (!raw || !raw.byteLength) throw new Error("empty");
      raws.set(key, raw);
      if (actx) {
        try { buffers.set(key, await actx.decodeAudioData(raw.slice(0))); } catch (e) {}
      }
      return { buffer: buffers.get(key) || null, raw };
    }

    function speakBrowser(text, done) {
      if (!syn) return done();
      const u = new SpeechSynthesisUtterance(String(text).slice(0, 280));
      u.lang = "en-GB"; const pick = rankVoice(syn.getVoices()); if (pick) u.voice = pick; u.rate = 1.06; u.pitch = 0.9;
      u.onend = done; u.onerror = done;
      try { syn.speak(u); } catch (e) { done(); }
    }

    function speak(text, done) {
      const id = n;
      const finish = () => {
        if (id !== n) return;
        clearTimeout(speakT);
        echoUntil = loud && text ? Date.now() + 1200 : 0;
        mode = armed ? (Date.now() < activeUntil ? "active" : "listen") : "standby";
        paint();
        if (armed) setTimeout(() => { if (armed && mode !== "speak") listen(); }, 350);
        if (done) done();
      };
      lastSpeak = clean(text);
      echoUntil = loud && text ? Date.now() + 1200 : 0;
      if (!loud || !text) { mode = armed ? (Date.now() < activeUntil ? "active" : "listen") : "standby"; paint(); return setTimeout(finish, 40); }
      mode = "speak"; paint();
      stopRec();
      stopAudio();
      speakT = setTimeout(finish, 10000);
      neural(text).then(async (got) => {
        if (id !== n) return;
        clearTimeout(speakT);
        if (actx && actx.state === "suspended") { try { await actx.resume(); } catch (e) {} }
        let buffer = got.buffer;
        if (!buffer && actx && got.raw) {
          try { buffer = await actx.decodeAudioData(got.raw.slice(0)); buffers.set(voice + "|" + text, buffer); } catch (e) { buffer = null; }
        }
        if (buffer && actx) {
          source = actx.createBufferSource();
          source.buffer = buffer;
          source.connect(actx.destination);
          source.onended = finish;
          source.start(0);
          speakT = setTimeout(finish, buffer.duration * 1000 + 800);
          return;
        }
        if (!player) unlockAudio();
        const url = URL.createObjectURL(new Blob([got.raw], { type: "audio/mpeg" }));
        player.onended = finish;
        player.onerror = finish;
        player.src = url;
        const started = player.play();
        const armPlaybackTimer = () => {
          const dur = Number.isFinite(player.duration) && player.duration > 0 ? player.duration : Math.max(2, String(text).length * 0.08);
          clearTimeout(speakT);
          speakT = setTimeout(finish, dur * 1000 + 800);
        };
        if (started && started.then) started.then(armPlaybackTimer).catch(finish);
        else armPlaybackTimer();
      }).catch(() => speakBrowser(text, finish));
    }

    function symbols() {
      const d = host.data && host.data();
      return d && d.markets ? d.markets.map((m) => m.s) : [];
    }

    function applyAction(action) {
      if (!action) return;
      if (action.type === "draw_levels" && host.drawLevels) {
        if (action.sym && host.openChart) host.openChart(action.sym);
        host.drawLevels(action.mode || "both", action.levels);
      } else if (action.type === "chart" && host.openChart) host.openChart(action.sym, action.tf);
      else if (action.type === "news" && host.openNews) host.openNews();
      else if (action.type === "trades" && host.openTrades) host.openTrades();
      else if (action.type === "city" && host.openCity) host.openCity();
      else if ((action.type === "nav" || action.go) && host.show) host.show(action.go || action.type);
    }

    function replyFor(intent) {
      if (intent.do === "news" || intent.do === "trades" || intent.do === "status") return snapshot(host.data && host.data(), intent) || intent.say;
      if (intent.do === "chart" && host.data && host.data() && !host.data().private && !host.snap) return "Sign in to see charts.";
      return intent.say || "";
    }

    async function run(text, fromWake) {
      const id = ++n;
      lastHeard = String(text || "").trim();
      if (capQ) capQ.textContent = lastHeard;
      if (capA) capA.textContent = "";
      const intent = parse(lastHeard, symbols());
      stopAudio();
      if (intent.do === "chart") chartSym = intent.sym;
      if (intent.wake_only || (fromWake && intent.do === "greet")) {
        activeUntil = Infinity;
        mode = "active"; paint();
        if (capA) capA.textContent = "Welcome, Haz. Listening.";
        speak("Welcome, Haz. Listening.");
        return;
      }
      if (intent.do === "standby") { disarm(); return; }
      if (intent.do === "mute") { loud=!loud; try { localStorage.setItem(MUTE,loud?"on":"off"); } catch {} if(!loud)stopAudio();paint();return; }
      mode = "active"; paint();
      const handled = host.handleIntent && host.handleIntent(intent);
      if (typeof handled === "string") {
        if (capA) capA.textContent = handled;
        speak(handled); return;
      }
      if (handled === false) intent.do = "ask";
      if(intent.do==="trades" && intent.visual && host.openTrades){
        mode="think";paint();
        let shown;
        try{shown=await host.openTrades(intent,()=>id===n);}catch{shown="I could not load the paper trade records.";}
        if(id!==n)return;
        if(capA)capA.textContent=shown||"Trade records are unavailable.";
        activeUntil=Infinity;speak(shown||"Trade records are unavailable.");return;
      }
      let say = "";
      if (intent.do === "draw") {
        const chart = host.chart && host.chart();
        if (intent.sym && host.openChart) host.openChart(intent.sym, intent.tf);
        else if (chart && !chart.open && host.openChart) host.openChart(chart.sym || chartSym || "XAUUSD", chart.tf);
        const drawn = host.drawLevels && host.drawLevels(intent.mode);
        const analysis = (drawn && drawn.analysis) || analyzeBars(chart && chart.bars, chart && chart.price);
        say = intent.mode === "clear" ? "Cleared the levels." : (analysis ? ("Drawn " + ((drawn && drawn.marks) || levelMarks(analysis, intent.mode)).map((m) => m.title + " " + Number(m.price).toFixed(2)).join(", ") + ".") : intent.say);
      } else if (intent.do === "timeframe" && host.openChart) host.openChart(chartSym,intent.tf);
      else if (intent.do !== "ask") dispatch(intent, host);
      if (intent.do !== "draw") say = replyFor(intent);
      if (intent.do === "ask") {
        mode="think";paint();
        try {
          const chart = host.chart && host.chart();
          const local = chart && chart.bars && chart.bars.length >= 20 ? analyzeBars(chart.bars, chart.price) : null;
          if (local && /\b(?:bullish|bearish|trend|support|resistance|overbought|oversold|looking|key levels)\b/.test(clean(intent.q || lastHeard))) {
            say = chartSay(local, nice(chart.sym || "Chart"), tfName(chart.tf || 60));
          }
          const r = await fetch("/api/scanner/jarvis/ask", { method: "POST", headers: { "Content-Type": "application/json", "X-Hazway-Request": "1" }, body: JSON.stringify({ question: intent.q || lastHeard, active_view: host.view && host.view(), active_symbol: (chart && chart.sym) || chartSym, active_timeframe: chart && chart.tf, past: past.slice(-8) }) });
          if (id !== n) return;
          if (r.ok) {
            const a = await r.json();
            if (a && a.answer) say = a.answer;
            if (a && a.action && host.handleAction) {
              if (host.handleAction(a.action) === false) say = "That screen action needs the full HazView or Scanner. Ask me a question here or use the full chart.";
            } else applyAction(a && a.action);
          } else if (!say && host.answer) {
            const a = await host.answer(intent.q || lastHeard);
            if (a && a.h) { const box = document.createElement("div"); box.innerHTML = a.h; say = String(box.textContent || "").split(/(?<=\.)\s/)[0] || box.textContent; }
          }
        } catch (e) { say = say || ""; }
        if (!say) say = "I couldn’t retrieve the trading data for that question. Please try again.";
        past.push({ role: "user", text: intent.q || lastHeard });
        if (say) past.push({ role: "assistant", text: say });
        while (past.length > 8) past.shift();
      }
      if (id !== n) return;
      if (capA) capA.textContent = say || "";
      activeUntil = Infinity;
      speak(say || "Done.");
    }

    function stopRec() {
      const r = rec; rec = null;
      if(panel)panel.dataset.speech="false";
      if (!r) return;
      try { r.onresult = r.onerror = r.onend = r.onspeechstart = r.onspeechend = null; r.abort(); } catch (e) {}
    }

    function resetRecognizer(restart) {
      gen += 1;
      pending = "";
      clearTimeout(debounceT);
      clearTimeout(silenceT);
      stopRec();
      if (capQ && restart !== false) capQ.textContent = "";
      if (restart !== false && armed && !document.hidden) listen();
    }

    function consider(phrase, isFinal, resultIndex) {
      if (!armed) return;
      const q = clean(phrase);
      if (mode === "speak") return;
      if (loud && Date.now() < echoUntil && (echoHit(q, lastSpeak) || q === "welcome haz listening")) return;
      const scanned = cursor.ingest(phrase, resultIndex == null ? 0 : resultIndex, isFinal, symbols());
      pending = scanned.tail || q;
      if (scanned.commands.length) {
        stopAudio();
        scanned.commands.forEach((intent) => {
          const line = intent.phrase || phrase;
          if (!gate.shouldFire(line)) return;
          if (capQ) capQ.textContent = line;
          run(line, !!intent.wake);
        });
      } else if (capQ) capQ.textContent = scanned.pending || "";
      clearTimeout(debounceT);
      clearTimeout(silenceT);
      if (scanned.grace && scanned.pending) {
        debounceT = setTimeout(() => {
          const flushed = cursor.ingest(phrase, resultIndex == null ? 0 : resultIndex, false, symbols(), true);
          (flushed.commands || []).forEach((intent) => {
            const line = intent.phrase || phrase;
            if (!gate.shouldFire(line)) return;
            if (capQ) capQ.textContent = line;
            run(line, !!intent.wake);
          });
        }, scanned.grace);
        return;
      }
      if (scanned.wait && scanned.pending) {
        silenceT = setTimeout(() => {
          if (clean(pending) !== clean(scanned.tail || scanned.pending)) return;
          const flushed = cursor.ingest(phrase, resultIndex == null ? 0 : resultIndex, true, symbols());
          (flushed.commands || []).forEach((intent) => {
            const line = intent.phrase || phrase;
            if (!gate.shouldFire(line)) return;
            if (capQ) capQ.textContent = line;
            run(line, !!intent.wake);
          });
        }, scanned.wait);
        return;
      }
      if (!scanned.commands.length && scanned.pending && isFinal) {
        if (parse(scanned.pending, symbols()).do === "ask") {
          if (gate.shouldFire(scanned.pending)) run(scanned.pending, false);
        } else if (gate.shouldFire(scanned.pending)) {
          run(scanned.pending, false);
        }
        cursor.reset();
      } else if (!scanned.commands.length && scanned.pending && !isFinal) {
        silenceT = setTimeout(() => {
          if (clean(pending) !== clean(scanned.pending)) return;
          if (gate.shouldFire(scanned.pending)) run(scanned.pending, false);
          cursor.reset();
        }, 1600);
      }
      if (isFinal) cursor.reset();
    }

    function listen() {
      if (!armed) { mode = "standby"; paint(); return; }
      if (document.hidden) { if (mode !== "speak") mode = "listen"; paint(); return; }
      if (mode !== "speak") { mode = Date.now() < activeUntil ? "active" : "listen"; paint(); }
      if (!SR) { microphoneError("Speech recognition is unavailable in this browser. Use full HazView's call or try a supported browser."); return; }
      if (rec) return;
      const myGen = gen, r = (rec = new SR());
      r.lang = "en-GB"; r.interimResults = true; r.continuous = true; r.maxAlternatives = 1;
      r.onspeechstart=()=>{if(rec===r&&panel)panel.dataset.speech="true";};
      r.onspeechend=()=>{if(rec===r&&panel)panel.dataset.speech="false";};
      r.onresult = (e) => {
        if (myGen !== gen || rec !== r) return;
        const heard = currentUtterance(e.results, e.resultIndex);
        if (!heard.text) return;
        consider(heard.text, heard.isFinal, e.resultIndex);
      };
      r.onerror = (e) => {
        if (myGen !== gen) return;
        if (e.error === "not-allowed" || e.error === "service-not-allowed" || e.error === "audio-capture") microphoneError("Allow microphone access, then tap Call Jarvis again.");
      };
      r.onend = () => {
        if (rec !== r || myGen !== gen) return;
        rec = null;
        if (!armed || document.hidden) return;
        clearTimeout(restartT);
        restartT = setTimeout(() => { if (armed && myGen === gen) listen(); }, 160);
      };
      try { r.start(); } catch (e) { rec = null; restartT = setTimeout(listen, 280); }
    }

    function prewarm() {
      PREWARM.forEach((line) => { neural(line).catch(() => {}); });
    }

    function microphoneError(message) {
      armed = false; persist(); n++; resetRecognizer(false); stopAudio();
      mode = "error"; activeUntil = 0; paint();
      if (capA) capA.textContent = message;
    }

    function arm(fromTap) {
      if (!host.ready || !host.ready()) { if (host.toast) host.toast("Jarvis is waiting for the first scan or sign-in."); return; }
      host.beforeCall?.();
      armed = true; persist();
      if (fromTap) unlockAudio();
      activeUntil = Infinity; mode = "active"; callDetails(false); paint();
      if (panel) panel.hidden = false;
      if (capA) capA.textContent = "Speak now. No wake word needed.";
      listen();
    }

    function disarm() {
      armed = false; persist(); n++; cursor.reset(); resetRecognizer(false); stopAudio();
      mode = "standby"; activeUntil = 0; callDetails(false); paint();
      if (panel) panel.hidden = true;
    }

    function tap() {
      unlockAudio();
      if (!armed) return arm(true);
      if (mode === "speak") { stopAudio(); n++; }
      activeUntil = Infinity; mode = "active"; paint();
      if (capA) capA.textContent = "Listening.";
      listen();
    }

    if (hud) hud.onclick = tap;
    const toggle=$("tkToggle");if(toggle)toggle.onclick=()=>callDetails(panel?.dataset.expanded!=="true");
    const endBtn = $("tkEnd"), tapBtn = $("tkTap");
    if (endBtn) endBtn.onclick = disarm;
    if (tapBtn) tapBtn.onclick = tap;
    if (muteBtn) muteBtn.onclick = () => { unlockAudio(); loud = !loud; try { localStorage.setItem(MUTE, loud ? "on" : "off"); } catch (e) {} if (!loud) stopAudio(); paint(); };
    document.addEventListener("click", () => { if (armed) unlockAudio(); }, true);
    document.addEventListener("keydown", (e) => {
      if (e.key !== "j" && e.key !== "J") return;
      if (/INPUT|TEXTAREA|SELECT/.test((document.activeElement && document.activeElement.tagName) || "")) return;
      e.preventDefault(); tap();
    });
    document.addEventListener("visibilitychange", () => { if (armed && document.hidden) disarm(); });   // leaving the page ends it
    window.addEventListener("pagehide", () => { if (armed) disarm(); });

    paint();

    return {
      arm, disarm, tap, parse, wake, run, consider,
      mute: () => { loud = !loud; },
      state: () => ({ armed, mode, lastHeard }),
    };
  }

  return { clean, wake, parse, market, timeframe, chartTf, snapshot, dispatch, readyIntent, createGate, currentUtterance, createTurnSession, commandChunks, scanCommands, createCursor, rankVoice, echoHit, analyzeBars, levelMarks, chartSay, isQuestion, drawIntent, mount, NAMES, PREWARM };
});
