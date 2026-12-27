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

const page = readFileSync(new URL("./scanner.html", import.meta.url), "utf8");
assert.match(page, /\/scanner-file\/jarvis.js/);
assert.match(page, /CH\.open\(s,tf\)/);
assert.match(page, /openChart:\(s,tf\)=>CH\.open\(s,tf\)/);
assert.match(page, /Listening for "Jarvis"|Arm Jarvis/);

console.log("jarvis ok");
