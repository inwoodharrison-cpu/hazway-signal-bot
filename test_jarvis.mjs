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
assert.equal(J.parse("Is there any news today?").do, "news");
assert.equal(J.parse("Has there been any trades today?").do, "trades");
assert.equal(J.parse("What's my P&L?").do, "trades");
assert.equal(J.parse("go live").do, "block");
assert.equal(J.parse("Show Brain").go, "live");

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
J.dispatch(J.parse("Has there been any trades today?"), host);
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

assert.equal(J.parse("Can you show me the gold chart on the five minute?").say.startsWith("Pulling up 5-minute Gold"), true);

const page = readFileSync(new URL("./scanner.html", import.meta.url), "utf8");
const js = readFileSync(new URL("./static/jarvis.js", import.meta.url), "utf8");
assert.match(page, /\/scanner-file\/jarvis.js/);
assert.match(page, /CH\.open\(s,tf\)/);
assert.match(page, /openChart:\(s,tf\)=>CH\.open\(s,tf\)/);
assert.match(page, /Listening for "Jarvis"|Arm Jarvis/);
assert.match(page, /id="tkVoice"/);
assert.match(js, /interimResults = true/);
assert.match(js, /\/api\/scanner\/jarvis\/tts/);
assert.match(js, /audio\.pause/);

console.log("jarvis ok");
