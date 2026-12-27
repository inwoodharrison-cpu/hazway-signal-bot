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
  const PREWARM = ["Welcome, Haz. Listening.", "Pulling up 5-minute Gold.", "Showing today's news.", "Opening today's trades."];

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
    if (ORDER_BLOCK.test(q) && !/\b(?:show|chart|what|whats|how)\b/.test(q)) return Object.assign(out, { do: "block", say: "I can't place trades by voice." });
    if (/\b(?:kill switch|killswitch|emergency stop)\b/.test(q)) return Object.assign(out, { do: "kill", go: "settings", say: "Kill switch is on screen. Confirm it there." });
    if (/\b(?:pause trading|pause the (?:bot|scanner)|pause new trades)\b/.test(q) || q === "pause" || q === "pause trading") return Object.assign(out, { do: "pause", go: "settings", say: "Opening Settings to pause new trades." });
    if (/\b(?:resume trading|unpause|resume the (?:bot|scanner))\b/.test(q)) return Object.assign(out, { do: "resume", go: "settings", say: "Opening Settings to resume." });
    const tf = timeframe(q), sym = market(q, symbols);
    const wantsChart = /\b(?:chart|charts|candle|candles|graph)\b/.test(q) || (sym && tf) || (sym && /\b(?:show|open|display)\b/.test(q) && tf);
    if (wantsChart || (sym && tf)) {
      const [use, asked] = chartTf(sym || "XAUUSD", tf);
      const name = sym || "XAUUSD";
      const note = asked && use !== asked ? " Closest size is " + tfName(use) + "." : "";
      return Object.assign(out, { do: "chart", sym: name, tf: use, asked_tf: asked, say: "Pulling up " + tfName(use).replace(" minute", "-minute") + " " + nice(name) + "." + note });
    }
    if (/\b(?:news|headlines|high impact|calendar)\b/.test(q) && !/\bwhy\b/.test(q)) return Object.assign(out, { do: "news", go: "markets", mk: "news", high: /\bhigh impact\b/.test(q), say: "Showing today's news." });
    if (/\b(?:p and l|pnl|p l|profit and loss|whats my p)\b/.test(q) || (/\b(?:trade|trades|traded|trading)\b/.test(q) && /\b(?:today|so far|any|show|been)\b/.test(q))) return Object.assign(out, { do: "trades", go: "auto", say: "Opening today's trades." });
    if (/\b(?:settings)\b/.test(q) && /\b(?:show|open|go)\b/.test(q)) return Object.assign(out, { do: "nav", go: "settings", say: "Opening Settings." });
    if (/\b(?:show|open|go to|goto)\b.{0,12}\bauto\b|\bauto trader\b/.test(q) || q === "auto" || q === "show auto") return Object.assign(out, { do: "nav", go: "auto", say: "Opening Auto." });
    if (/\b(?:show|open|go to)\b.{0,12}\b(?:markets|market)\b/.test(q) || q === "markets") return Object.assign(out, { do: "nav", go: "markets", say: "Opening Markets." });
    if (/\b(?:show|open|go to)\b.{0,12}\b(?:results|result)\b/.test(q)) return Object.assign(out, { do: "nav", go: "results", say: "Opening Results." });
    if (/\b(?:show|open|go to)\b.{0,12}\b(?:lab|strategy lab)\b/.test(q)) return Object.assign(out, { do: "nav", go: "lab", say: "Opening the Strategy lab." });
    if (/\b(?:show|open|go to)\b.{0,12}\bbots\b/.test(q)) return Object.assign(out, { do: "nav", go: "bots", say: "Opening Bots." });
    if (/\b(?:show|open|go to)\b.{0,12}\b(?:brain|live|board|home)\b/.test(q) || q === "brain" || q === "show brain") return Object.assign(out, { do: "nav", go: "live", say: "Opening the live board." });
    if (/\b(?:status|whats the status|are you (?:there|online)|system status)\b/.test(q)) return Object.assign(out, { do: "status", go: "auto", say: "Checking status." });
    if (/\b(?:mute|unmute|voice off|voice on|silence)\b/.test(q)) return Object.assign(out, { do: "mute", say: "Toggling spoken replies." });
    if (/\b(?:stop listening|thats all|goodbye|hang up|end call)\b/.test(q)) return Object.assign(out, { do: "standby", say: "Standing by." });
    return Object.assign(out, { do: "ask" });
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
    else if (intent.do === "trades") go("trades", () => h.openTrades && h.openTrades());
    else if (intent.do === "nav" || intent.do === "status" || intent.do === "pause" || intent.do === "resume") go(intent.do, () => h.show && h.show(intent.go || "live"));
    else if (intent.do === "kill") go("kill", () => { if (h.show) h.show("settings"); if (h.killAsk) h.killAsk(); });
    else if (intent.do === "mute") go("mute", () => h.toggleMute && h.toggleMute());
    else if (intent.do === "block") go("block");
    else if (intent.do === "greet") go("greet");
    else if (intent.do === "standby") go("standby");
    else go(intent.do || "ask");
    return { ran, say: intent.say || "" };
  }

  function readyIntent(text, inWindow) {
    const intent = parse(text);
    if (intent.wake_only) return { ok: true, wait: 300, intent };
    const actionable = intent.do && !["unknown", "ask"].includes(intent.do);
    if ((intent.wake || inWindow) && actionable) return { ok: true, wait: 350, intent };
    if ((intent.wake || inWindow) && intent.do === "ask" && String(intent.q || "").split(" ").filter(Boolean).length >= 3) return { ok: true, wait: 450, intent };
    return { ok: false, wait: 0, intent };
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
    const KEY = "hazwayJarvis", MUTE = "hazwayVoice", VOICE = "hazwayJarvisVoice";
    let armed = false, rec = null, n = 0, mode = "standby", activeUntil = 0, restartT = 0, speakT = 0, debounceT = 0, lastHeard = "", loud = true, voice = "en-GB-RyanNeural";
    let audio = null, pending = "", gate = createGate();
    const blobs = new Map();
    try { armed = localStorage.getItem(KEY) === "armed"; } catch (e) {}
    try { loud = localStorage.getItem(MUTE) !== "off"; } catch (e) {}
    try { voice = localStorage.getItem(VOICE) || voice; } catch (e) {}

    const hud = $("hTalk"), panel = $("talk"), capQ = $("tkQ"), capA = $("tkA"), stateEl = $("tkS"), voiceEl = $("tkVoice");
    const label = () => mode === "standby" ? "Standby" : mode === "listen" ? 'Listening for "Jarvis"' : mode === "active" ? "Active" : mode === "speak" ? "Speaking" : "Standby";

    function paint() {
      if (hud) {
        hud.setAttribute("aria-pressed", armed ? "true" : "false");
        hud.dataset.s = mode;
        const span = hud.querySelector("span");
        if (span) span.textContent = armed ? (mode === "listen" ? "Listening" : mode === "active" ? "Active" : mode === "speak" ? "Speaking" : "Jarvis") : "Jarvis";
        hud.setAttribute("aria-label", armed ? "Jarvis, " + label() : "Arm Jarvis");
      }
      if (panel) {
        panel.hidden = !armed && mode === "standby";
        panel.dataset.s = mode === "listen" || mode === "active" ? "listen" : mode === "speak" ? "speak" : "idle";
      }
      if (stateEl) stateEl.textContent = label();
      if (voiceEl && voiceEl.value !== voice) voiceEl.value = voice;
      document.documentElement.classList.toggle("onCall", armed);
      document.documentElement.dataset.jarvis = mode;
    }

    function persist() { try { localStorage.setItem(KEY, armed ? "armed" : "off"); } catch (e) {} }

    function stopAudio() {
      clearTimeout(speakT);
      if (audio) { try { audio.pause(); audio.src = ""; } catch (e) {} audio = null; }
      try { syn && syn.cancel(); } catch (e) {}
    }

    async function neural(text) {
      const key = voice + "|" + text;
      if (blobs.has(key)) return blobs.get(key);
      const r = await fetch("/api/scanner/jarvis/tts", { method: "POST", headers: { "Content-Type": "application/json", "X-Hazway-Request": "1" }, body: JSON.stringify({ text, voice }) });
      if (!r.ok) throw new Error("tts");
      const blob = await r.blob();
      if (!blob || !blob.size) throw new Error("empty");
      const url = URL.createObjectURL(blob);
      blobs.set(key, url);
      return url;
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
      const finish = () => { if (id !== n) return; clearTimeout(speakT); mode = armed ? (Date.now() < activeUntil ? "active" : "listen") : "standby"; paint(); if (done) done(); };
      if (!loud || !text) { mode = armed ? (Date.now() < activeUntil ? "active" : "listen") : "standby"; paint(); return setTimeout(finish, 40); }
      mode = "speak"; paint();
      stopAudio();
      speakT = setTimeout(finish, 2800 + String(text).length * 55);
      neural(text).then((url) => {
        if (id !== n) return;
        audio = new Audio(url);
        audio.onended = finish; audio.onerror = () => speakBrowser(text, finish);
        audio.play().catch(() => speakBrowser(text, finish));
      }).catch(() => speakBrowser(text, finish));
    }

    function symbols() {
      const d = host.data && host.data();
      return d && d.markets ? d.markets.map((m) => m.s) : [];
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
      const intent = parse(lastHeard, symbols());
      stopAudio();
      if (intent.wake_only || (fromWake && intent.do === "greet")) {
        activeUntil = Date.now() + 9000;
        mode = "active"; paint();
        if (capA) capA.textContent = "Welcome, Haz. Listening.";
        speak("Welcome, Haz. Listening.");
        listen();
        return;
      }
      if (intent.do === "standby") { activeUntil = 0; speak("Standing by."); listen(); return; }
      mode = "active"; paint();
      if (intent.do !== "ask") dispatch(intent, host);
      let say = replyFor(intent);
      if (intent.do === "ask" && host.answer) {
        try {
          const a = await host.answer(intent.q || lastHeard);
          if (id !== n) return;
          if (a && a.h) {
            const box = document.createElement("div"); box.innerHTML = a.h; say = String(box.textContent || "").split(/(?<=\.)\s/)[0] || box.textContent;
            if (a.go && host.show) host.show(a.go);
            if (a.mk && host.openNews) host.openNews();
          }
        } catch (e) { say = "I couldn't work that out."; }
      }
      if (id !== n) return;
      if (capA) capA.textContent = say || "";
      activeUntil = Date.now() + 9000;
      speak(say || "Done.");
      listen();
    }

    function stopRec() {
      const r = rec; rec = null;
      if (!r) return;
      try { r.onresult = r.onerror = r.onend = null; r.abort(); } catch (e) {}
    }

    function consider(phrase, isFinal) {
      const inWindow = Date.now() < activeUntil;
      const heard = wake(phrase);
      if (!(heard.hit || inWindow)) return;
      if (mode === "speak") { stopAudio(); n++; }
      const ready = readyIntent(phrase, inWindow || heard.hit);
      if (!ready.ok && !isFinal) return;
      pending = phrase;
      clearTimeout(debounceT);
      const wait = ready.ok ? ready.wait : 0;
      const fire = () => {
        if (clean(pending) !== clean(phrase) && !isFinal) return;
        if (!gate.shouldFire(phrase)) return;
        run(phrase, heard.hit);
      };
      if (isFinal && ready.ok) { clearTimeout(debounceT); return fire(); }
      debounceT = setTimeout(fire, wait);
    }

    function listen() {
      if (!armed) { mode = "standby"; paint(); return; }
      if (document.hidden) { if (mode !== "speak") mode = "listen"; paint(); return; }
      if (mode !== "speak") { mode = Date.now() < activeUntil ? "active" : "listen"; paint(); }
      if (!SR) { if (capA) capA.textContent = "This browser has no speech recognition. Tap Jarvis or press J."; return; }
      if (rec) return;
      const id = n, r = (rec = new SR());
      r.lang = "en-GB"; r.interimResults = true; r.continuous = true; r.maxAlternatives = 1;
      r.onresult = (e) => {
        const phrase = [...e.results].map((x) => x[0].transcript).join(" ").trim();
        if (capQ) capQ.textContent = phrase;
        const last = e.results[e.results.length - 1];
        consider(phrase, !!(last && last.isFinal));
      };
      r.onerror = (e) => {
        if (e.error === "not-allowed") { armed = false; persist(); mode = "standby"; paint(); if (capA) capA.textContent = "Allow the microphone, then tap Jarvis."; }
      };
      r.onend = () => {
        if (rec !== r) return;
        rec = null;
        if (!armed || document.hidden) return;
        clearTimeout(restartT);
        restartT = setTimeout(() => { if (armed) listen(); }, 160);
      };
      try { r.start(); } catch (e) { rec = null; restartT = setTimeout(listen, 280); }
    }

    function prewarm() {
      PREWARM.forEach((line) => { neural(line).catch(() => {}); });
    }

    function arm(fromTap) {
      if (!host.ready || !host.ready()) { if (host.toast) host.toast("Jarvis is waiting for the first scan."); return; }
      armed = true; persist();
      if (fromTap && syn && loud) { try { syn.speak(new SpeechSynthesisUtterance(" ")); } catch (e) {} }
      mode = "listen"; paint();
      if (panel) panel.hidden = false;
      if (capA) capA.textContent = 'Say "Jarvis" or "Hazway", then your command.';
      prewarm();
      listen();
    }

    function disarm() {
      armed = false; persist(); n++; stopRec(); stopAudio();
      mode = "standby"; activeUntil = 0; paint();
      if (panel) panel.hidden = true;
    }

    function tap() {
      if (!armed) return arm(true);
      if (mode === "speak") { stopAudio(); n++; }
      activeUntil = Date.now() + 9000; mode = "active"; paint();
      if (capA) capA.textContent = "Listening.";
      listen();
    }

    if (hud) hud.onclick = tap;
    const endBtn = $("tkEnd"), tapBtn = $("tkTap"), muteBtn = $("tkMute");
    if (endBtn) endBtn.onclick = disarm;
    if (tapBtn) tapBtn.onclick = tap;
    if (muteBtn) muteBtn.onclick = () => { loud = !loud; try { localStorage.setItem(MUTE, loud ? "on" : "off"); } catch (e) {} muteBtn.textContent = loud ? "Mute" : "Unmute"; if (!loud) stopAudio(); };
    if (voiceEl) {
      voiceEl.value = voice;
      voiceEl.onchange = () => { voice = voiceEl.value; try { localStorage.setItem(VOICE, voice); } catch (e) {} speak("Voice ready."); };
    }

    document.addEventListener("keydown", (e) => {
      if (e.key !== "j" && e.key !== "J") return;
      if (/INPUT|TEXTAREA|SELECT/.test((document.activeElement && document.activeElement.tagName) || "")) return;
      e.preventDefault(); tap();
    });
    document.addEventListener("visibilitychange", () => { if (armed && !document.hidden) listen(); });

    paint();
    if (armed) setTimeout(() => arm(false), 400);

    return {
      arm, disarm, tap, parse, wake, run, consider,
      mute: () => { loud = !loud; },
      state: () => ({ armed, mode, lastHeard }),
    };
  }

  return { clean, wake, parse, market, timeframe, chartTf, snapshot, dispatch, readyIntent, createGate, rankVoice, mount, NAMES, PREWARM };
});
