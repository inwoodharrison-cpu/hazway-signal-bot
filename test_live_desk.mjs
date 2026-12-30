import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const L = require("./static/live.js");

assert.equal(L.balanceTone(4.2), "up");
assert.equal(L.balanceTone(-1.5), "dn");
assert.equal(L.balanceTone(0), "flat");
assert.equal(L.tickDir(10, 10.2), "up");
assert.equal(L.tickDir(10, 9.8), "dn");
assert.equal(L.fmtDuration(258), "04m 18s");
assert.equal(L.fmtDuration(4472), "01:14:32");
assert.equal(L.fmtR(0.65), "+0.65R");
assert.equal(L.fmtR(-1), "-1.00R");
assert.ok(Math.abs(L.rMultiple("BUY", 1.1, 1.09, 1.1065) - 0.65) < 1e-9);

const track = L.progress("BUY", 100, 98, 106, 101.3);
assert.ok(track.marks.sl < track.marks.entry);
assert.ok(track.marks.entry < track.marks.now);
assert.ok(track.marks.now < track.marks.tp);
assert.equal(track.mood, "up");
assert.ok(track.fill[0] <= track.fill[1]);

const be = L.progress("SELL", 50, 51, 47, 49.4, 50);
assert.ok("be" in be.marks);
assert.equal(L.mood(0.01), "flat");
assert.equal(L.mood(-0.3), "dn");

const html = L.cardHtml({
  k: "p1", src: "PAPER", sym: "EURUSD", side: "BUY", setup: "PULLBACK", tf: "H1",
  entry: 1.1, sl: 1.09, tp: 1.13, now: 1.1065, r: 0.65, cash: 6.5, c: "GBP",
  risk: 1, opened: Date.now() / 1000 - 258, digits: 5, path: [1.1, 1.102, 1.1065],
}, Date.now() / 1000);
assert.match(html, />OPEN</);
assert.match(html, /LONG/);
assert.match(html, /PAPER/);
assert.match(html, /\+0\.65R/);
assert.match(html, /Open chart/);
assert.match(html, /04m 18s/);
assert.match(html, /ltTrack/);

const stage = L.stageHtml({ trades: [{ k: "p1", src: "PAPER", sym: "EURUSD", side: "BUY", entry: 1.1, sl: 1.09, tp: 1.13, now: 1.1, r: 0, cash: 0, c: "GBP", digits: 5, path: [] }] }, true, Date.now() / 1000);
assert.match(stage, /Live trades/);
assert.match(stage, /Collapse/);
assert.equal(L.stageHtml({ trades: [] }, true), "");

const from = L.fromState({
  private: false, paper: { equity: 10040, balance: 10000, per_r: 10 }, today_r: 0.2,
  paper_open: [{ s: "EURUSD", side: "BUY", setup: "PULLBACK", r: 0.4, opened: 1, px: ["1.10000", "1.09000", "1.13000"] }],
});
assert.equal(from.n, 1);
assert.equal(from.account.tone, "up");
assert.equal(from.trades[0].src, "PAPER");

console.log("live desk helpers ok");

const older={ts:101,trades:[],prices_private:false}, newer={ts:102,trades:[],prices_private:false}, publicOld={ts:100,trades:[],prices_private:true};
assert.equal(L.acceptSnapshot(newer,older,102,true,false),false);
assert.equal(L.acceptSnapshot(older,newer,101,true,false),true);
assert.equal(L.acceptSnapshot(newer,publicOld,102,false,false),true);
assert.equal(L.acceptSnapshot(publicOld,older,102,false,false),false);
assert.equal(L.acceptSnapshot(publicOld,older,102,true,false),false);
assert.equal(L.acceptSnapshot(newer,{trades:[],prices_private:false},102,true,false),false);
assert.equal(L.acceptSnapshot(newer,older,102,true,true),true);
assert.equal(L.acceptSnapshot(newer,null,102,true,false),false);
console.log("Live desk: cross-request timestamp ordering, owner redaction and replay isolation passed");

globalThis.document={getElementById:()=>null,querySelectorAll:()=>[],addEventListener:()=>{},hidden:false};
let resolveFetch,requests=0,owner=true,replaying=false;
globalThis.fetch=()=>{requests++;return new Promise(resolve=>{resolveFetch=resolve});};
const mounted=L.mount(null,{owner:()=>owner,replay:()=>replaying});
await mounted.pull();await mounted.pull();
assert.equal(requests,1,"slow poll must not overlap");
mounted.apply(newer);
resolveFetch({ok:true,json:async()=>older});
await new Promise(r=>setTimeout(r,0));
assert.equal(mounted.snapshot().ts,102,"slow reply must not rewind newer scanner state");
owner=false;mounted.apply(publicOld);
assert.equal(mounted.snapshot().prices_private,true);
mounted.apply(newer);assert.equal(mounted.snapshot().prices_private,true);
replaying=true;mounted.apply(older);
assert.equal(mounted.snapshot().ts,101);
replaying=false;owner=true;mounted.apply(newer);assert.equal(mounted.snapshot().ts,102);
mounted.stop();
console.log("Live desk mount: one in-flight fetch, out-of-order response rejected, owner and replay transitions passed");
