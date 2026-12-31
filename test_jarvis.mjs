import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const J = require("./static/jarvis.js");

for (const phrase of ["Jarvis", "Hazway", "hey jarvis", "hey hazway", "hasway", "has way", "haz way", "jarvish"]) {
  const w = J.wake(phrase);
  assert.equal(w.hit, true, phrase);
  assert.equal(w.only, true, phrase);
}
assert.equal(J.wake("show me the news").hit, false);

const gold = J.parse("Can you show me the gold chart on the five minute?");
assert.deepEqual([gold.do, gold.sym, gold.tf], ["chart", "XAUUSD", 5]);
assert.equal(J.parse("Open Bitcoin 15 minute chart").tf, 15);
assert.equal(J.parse("Show EURUSD 1 hour").sym, "EURUSD");
assert.equal(J.parse("Is there any news today?").do, "ask");
assert.equal(J.parse("Has there been any trades today?").do, "ask");
assert.equal(J.parse("What's my P&L?").do, "ask");
assert.equal(J.parse("Show me the news").do, "news");
assert.equal(J.parse("is it bullish or bearish").do, "ask");
assert.equal(J.parse("draw the support levels").do, "draw");
assert.equal(J.parse("draw the support levels").mode, "support");
assert.equal(J.parse("draw resistance").mode, "resistance");
assert.equal(J.parse("mark key levels").mode, "both");
assert.equal(J.parse("clear levels").mode, "clear");
assert.equal(J.parse("go live").do, "block");
assert.equal(J.parse("Show Brain").go, "live");
for (const [phrase, dest] of [["open trade room","trade-room"],["Can you open the gold trade room","trade-room"],["show me the workspace","workspace"],["open Strategy OS","workspace-os"],["take me to the Command Centre","workspace-command"],["open HazView","workspace-chart"],["open trading coach","workspace-coach"]]) {
  const nav=J.parse(phrase); assert.equal(nav.do,"nav",phrase); assert.equal(nav.go,dest,phrase);
}
assert.equal(J.parse("what is the current AMD stage").do,"ask");
assert.notEqual(J.parse("open the trade room then buy gold").go,"trade-room");


const ran = [];
const host = {
  openChart: (s, tf) => ran.push(["chart", s, tf]),
  openNews: () => ran.push(["news"]),
  openTrades: () => ran.push(["trades"]),
  show: (t) => ran.push(["show", t]),
  killAsk: () => ran.push(["kill"]),
};
J.dispatch(gold, host);
J.dispatch(J.parse("Show me the news"), host);
J.dispatch(J.parse("Show me today's trades"), host);
J.dispatch(J.parse("kill switch"), host);
assert.deepEqual(ran[0], ["chart", "XAUUSD", 5]);
assert.deepEqual(ran[1], ["news"]);
assert.deepEqual(ran[2], ["trades"]);
assert.deepEqual(ran[3], ["show", "settings"]);
assert.deepEqual(ran[4], ["kill"]);

const mt5 = J.snapshot({ mt5: { demo: false, currency: "GBP", equity: 9900, day_start: 10000, positions: [{ sym: "EURUSD", side: "SELL" }], closed: [], bots: {} } }, { do: "trades" });
assert.match(mt5, /MT5 real/);
assert.match(mt5, /-100.00/);

const readyNews = J.readyIntent("Jarvis, show me the news", false);
assert.equal(readyNews.ok, true);
assert.equal(readyNews.wait, 350);
assert.equal(readyNews.intent.do, "news");
const readyWake = J.readyIntent("Jarvis", false);
assert.equal(readyWake.ok, true);
assert.equal(readyWake.wait, 300);
assert.equal(J.readyIntent("show me the news", false).ok, false);
assert.equal(J.readyIntent("show me the news", true).ok, true);
assert.equal(J.readyIntent("Jarvis gold five minute", false).intent.do, "chart");

const gate = J.createGate();
assert.equal(gate.shouldFire("Jarvis show me the news"), true);
assert.equal(gate.shouldFire("Jarvis show me the news"), false); // interim then final must not fire twice
assert.equal(gate.shouldFire("Jarvis show me the trades"), true);

const ranked = J.rankVoice([
  { name: "Microsoft David", lang: "en-US" },
  { name: "Google UK English Male", lang: "en-GB" },
  { name: "Microsoft Ryan Online (Natural)", lang: "en-GB" },
  { name: "Daniel", lang: "en-GB" },
]);
assert.equal(ranked.name, "Microsoft Ryan Online (Natural)");
assert.equal(J.rankVoice([{ name: "Daniel", lang: "en-GB" }, { name: "Alex", lang: "en-US" }]).name, "Daniel");

let stopped = 0;
const speaking = { mode: "speak", stop() { stopped += 1; this.mode = "listen"; } };
if (speaking.mode === "speak") speaking.stop();
assert.equal(stopped, 1);

assert.equal(J.parse("Can you show me the gold chart on the five minute?").say.startsWith("Gold"), true);
assert.equal(J.parse("take me to the strategy page").go, "lab");
assert.equal(J.parse("strategies").go, "lab");
assert.equal(J.parse("open strategy").go, "lab");
assert.equal(J.parse("lab").go, "lab");
assert.equal(J.parse("open gold").do, "chart");
assert.equal(J.parse("open gold").sym, "XAUUSD");
assert.equal(J.parse("open bitcoin").sym, "BTCUSD");
assert.equal(J.parse("open euro").sym, "EURUSD");
assert.equal(J.parse("open news").do, "news");
assert.equal(J.parse("open trades").do, "trades");
assert.equal(J.parse("Can you show me the trades we've made?").visual,true);
assert.equal(J.parse("Show me today's trades").scope,"today");
assert.equal(J.parse("Show open positions").scope,"open");
assert.equal(J.parse("Show me today's Gold trades").scope,"gold-today");
assert.equal(J.parse("Show me closed paper trades").scope,"closed");
assert.equal(J.parse("Show me today's closed Gold paper trades").scope,"gold-today-closed");
assert.equal(J.parse("Close Gold trades").visual,undefined);
assert.equal(J.parse("Have we made any trades?").do,"ask");
assert.equal(J.parse("open trade").do,"block");
assert.equal(J.parse("Show me the missed opportunities").go,"workspace-skipped");
assert.equal(J.parse("Pull up the weekly review").go,"workspace-review");
assert.equal(J.parse("Show technical bias").focus,"analysis");
assert.equal(J.parse("Show me the gold signal bot").go,"workspace-gold");
assert.equal(J.parse("What are the missed opportunities?").do,"ask");


assert.equal(J.parse("open auto").go, "auto");
assert.equal(J.parse("open markets").go, "markets");
assert.equal(J.parse("open settings").go, "settings");
assert.equal(J.parse("open brain").go, "live");
assert.equal(J.parse("open bots").go, "bots");
assert.equal(J.parse("open the city").do, "city");
assert.equal(J.parse("take me to Hazway City").do, "city");
assert.equal(J.parse("what's going on in the city").do, "ask");
assert.equal(J.parse("open ideas").go, "auto");
assert.equal(J.parse("open results").go, "results");
assert.equal(J.parse("5 minute").do, "timeframe");
assert.equal(J.parse("open EURUSD", ["EURUSD", "XAUUSD"]).sym, "EURUSD");
assert.equal(J.parse("buy gold").do, "block");
assert.equal(J.parse("open a gold trade").do, "block");

const page = readFileSync(new URL("./scanner.html", import.meta.url), "utf8");
const js = readFileSync(new URL("./static/jarvis.js", import.meta.url), "utf8");
assert.match(page, /\/scanner-file\/jarvis.js/);
assert.match(page, /CH\.open\(s,tf\)/);
assert.match(page, /openChart:\(s,tf\)=>CH\.open\(s,tf\)/);
assert.match(page, /Call Jarvis/);
assert.match(js, /Speak now. No wake word needed./);
assert.match(js, /activeUntil = Infinity/);
assert.doesNotMatch(page, /id="tkVoice"/);
assert.doesNotMatch(page, /Jarvis voice/);
assert.match(js, /en-GB-RyanNeural/);
assert.match(js, /\/api\/scanner\/jarvis\/ask/);
assert.match(page, /drawLevels/);
assert.match(js, /interimResults = true/);
assert.match(js, /\/api\/scanner\/jarvis\/tts/);
assert.match(js, /audio\.pause|player\.pause/);
assert.match(js, /AudioContext/);
assert.match(js, /decodeAudioData/);
assert.match(js, /playsInline/);
assert.match(js, /createBufferSource/);
assert.doesNotMatch(js, /new Audio\(url\)/);
assert.match(js, /10000/);
assert.match(page, /Sound on/);
assert.equal(J.echoHit("auto is off mt5 is not connected", "Auto is off, MT5 is not connected, risk 1% per trade"), true);
assert.equal(J.echoHit("open gold chart", "Auto is off, MT5 is not connected"), false);
assert.equal(J.scanCommands("why havent you taken a trade", null, { final: false }).wait, 1600);
assert.equal(J.parse("open gold").do, "chart");
assert.match(js, /currentUtterance/);
assert.doesNotMatch(js, /\[\.\.\.e\.results\]\.map/);

function playTurn(session, transcript, listening) {
  const ev = session.push(transcript, true);
  const heard = J.currentUtterance(ev.results, ev.resultIndex);
  const accumulated = session.accumulated();
  const ready = J.readyIntent(heard.text, listening);
  session.reset();
  return { heard: heard.text, accumulated, ready };
}

const session = J.createTurnSession();
const turns = [];
const live = {
  openChart: (s, tf) => turns.push(["chart", s, tf]),
  openNews: () => turns.push(["news"]),
  openTrades: () => turns.push(["trades"]),
  show: (t) => turns.push(["show", t]),
};

const t1 = playTurn(session, "Jarvis is there any news today", true);
assert.equal(t1.heard, "Jarvis is there any news today");
assert.equal(t1.ready.intent.do, "ask");
J.dispatch(J.parse("Show me the news"), live);

const t2 = playTurn(session, "show me the gold chart on the five minute", true);
assert.equal(t2.heard, "show me the gold chart on the five minute");
assert.equal(t2.accumulated, "show me the gold chart on the five minute");
assert.equal(t2.heard.includes("news"), false);
assert.equal(t2.ready.intent.do, "chart");
assert.equal(t2.ready.intent.sym, "XAUUSD");
assert.equal(t2.ready.intent.tf, 5);
J.dispatch(t2.ready.intent, live);

const t3 = playTurn(session, "has there been any trades today", true);
assert.equal(t3.heard, "has there been any trades today");
assert.equal(t3.accumulated.includes("news"), false);
assert.equal(t3.accumulated.includes("gold"), false);
assert.equal(t3.ready.intent.do, "ask");
J.dispatch(J.parse("open trades"), live);

assert.deepEqual(turns, [["news"], ["chart", "XAUUSD", 5], ["trades"]]);

// A browser that keeps old results must still expose only the current slice.
const stale = J.createTurnSession();
stale.push("Jarvis is there any news today", true);
const mixed = stale.push("show me the gold chart on the five minute", true);
assert.match(stale.accumulated(), /news today/);
const onlyNow = J.currentUtterance(mixed.results, mixed.resultIndex);
assert.equal(onlyNow.text, "show me the gold chart on the five minute");
assert.equal(J.parse(onlyNow.text).do, "chart");
assert.equal(J.parse(stale.accumulated()).do, "chart"); // accumulated text would be unsafe if news were checked first; slice is the contract

// Stuck resultIndex must still expose only the latest result, never the joined history.
const piled = [
  Object.assign([{ transcript: "take me to the strategy page" }], { isFinal: true }),
  Object.assign([{ transcript: "open gold chart" }], { isFinal: false }),
];
assert.equal(J.currentUtterance(piled, 0).text, "open gold chart");

// Continuous interim stream: each new tail fires once, in order, with no bleed.
const rapid = [];
const rapidHost = {
  openChart: (s, tf) => rapid.push(["chart", s, tf]),
  show: (t) => rapid.push(["show", t]),
};
const cursor = J.createCursor();
const stream = [
  "take me to the strategy page",
  "take me to the strategy page open gold chart",
  "take me to the strategy page open gold chart open bitcoin chart",
  "take me to the strategy page open gold chart open bitcoin chart open euro chart",
  "take me to the strategy page open gold chart open bitcoin chart open euro chart 5 minute",
];
const fired = [];
function take(got) {
  for (const intent of got.commands) {
    fired.push(intent.phrase);
    J.dispatch(intent, rapidHost);
    assert.equal(intent.phrase.includes("strategy") && intent.do === "chart", false);
    assert.equal((intent.phrase.match(/\bopen\b/g) || []).length <= 1, true, intent.phrase);
  }
  return got;
}
for (const text of stream) {
  const got = take(cursor.ingest(text, 0, false, null, false));
  // Chart grace: if the next words have not arrived, flush so the chart opens immediately.
  if (got.grace) take(cursor.ingest(text, 0, false, null, true));
}
take(cursor.ingest(stream[stream.length - 1], 0, true, null, true));
assert.deepEqual(fired, [
  "take me to the strategy page",
  "open gold chart",
  "open bitcoin chart",
  "open euro chart",
  "5 minute",
]);
assert.deepEqual(rapid, [
  ["show", "lab"],
  ["chart", "XAUUSD", 5],
  ["chart", "BTCUSD", 60],
  ["chart", "EURUSD", 60],
  ["chart", null, 5],
]);
assert.equal(fired.some((p) => p.includes("strategy") && p.includes("gold")), false);
assert.equal(fired.some((p) => p.includes("gold") && p.includes("bitcoin")), false);

function barsFrom(closes) {
  return closes.map((c, i) => [i * 60, c, c + 1.2, c - 1.2, c]);
}
const up = barsFrom(Array.from({ length: 72 }, (_, i) => 2600 + i * 1.1 + Math.sin(i / 3) * 8));
const down = barsFrom(Array.from({ length: 72 }, (_, i) => 2720 - i * 1.1 + Math.sin(i / 3) * 8));
const bull = J.analyzeBars(up, up[up.length - 1][4]);
const bear = J.analyzeBars(down, down[down.length - 1][4]);
assert.equal(bull.bias, "bullish");
assert.equal(bear.bias, "bearish");
assert.ok(bull.support.length >= 1);
assert.ok(bull.resistance.length >= 0);
const drawn = [];
const chart = {
  marks: [],
  drawLevels(mode) {
    this.marks = mode === "clear" ? [] : J.levelMarks(bull, mode);
    drawn.push([mode, this.marks.map((m) => m.title)]);
    return { marks: this.marks, analysis: bull };
  },
};
chart.drawLevels("support");
chart.drawLevels("resistance");
chart.drawLevels("both");
chart.drawLevels("clear");
assert.deepEqual(drawn[0][1].every((t) => t.startsWith("S")), true);
assert.deepEqual(drawn[1][1].every((t) => t.startsWith("R")), true);
assert.equal(drawn[2][1].some((t) => t.startsWith("S")) && drawn[2][1].some((t) => t.startsWith("R")), true);
assert.deepEqual(drawn[3][1], []);
assert.match(J.chartSay(bull, "Gold", "5 minute"), /bullish/);

console.log("jarvis ok");
