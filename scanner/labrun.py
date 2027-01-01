"""Keeps the Strategy Lab running on the server: downloads history, re-picks each week, spots live signals, drops what stops working."""
import json
import math
import os
import time

import numpy as np

from . import lab as L
from . import writer as W
from .sources import quote_live

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = os.path.join(HERE, "lab_seed.json")
WRITTEN = os.path.join(HERE, "writer_seed.json")
MAX_WRITTEN = 6
EVERY = 7 * 86400
START = 1420070400                    # 1 Jan 2015, as in the study
LATE, RETRY, WAIT = 15 * 60, 3600, 3 * 86400     # fire in the first minutes of a bar; keep trying for an hour; wait out a closed market
NEED_BARS = 15000                     # about two years of H1; five-year judging still fails closed if the last 60 months are thin


def workers(env="SCANNER_LAB_JOBS", default=None, cap=16):
    """How many markets to score at once. Fetch uses SCANNER_LAB_FETCH (default 8). Neither flag is live trading."""
    n = default if default is not None else (os.cpu_count() or 2)
    try: n = int(os.getenv(env, str(n)))
    except (TypeError, ValueError): pass
    return max(1, min(n, cap))


def server_limits():
    """Conservative server limits; offline tools can still use workers()."""
    return workers(default=1,cap=2), workers("SCANNER_LAB_FETCH",2,2)


async def bounded_batches(items, size, one):
    """Bound the full fetch/score lifecycle; fold results in original order.

    A download permit alone cannot bound queued history while scoring is slower.
    Cancel and join siblings before the caller shuts down the process pool.
    """
    import asyncio
    for start in range(0,len(items),size):
        tasks=[asyncio.create_task(one(item)) for item in items[start:start+size]]
        try:
            results=await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
        for result in results:yield result


async def close_pool(pool):
    """Joining numerical worker processes must not block the web event loop."""
    import asyncio
    await asyncio.to_thread(pool.shutdown,wait=True,cancel_futures=True)


def ba_rows(payload):
    """OANDA bid/ask candles -> (mid rows, spreads)."""
    from .sources import _iso
    rows, sp = [], []
    for x in (payload or {}).get("candles", []):
        try:
            if x.get("complete") is not True: continue
            b, a = ([float(x[s][k]) for k in "ohlc"] for s in ("bid", "ask")); o, h, l, c = ((p + q) / 2 for p, q in zip(b, a))
            if c > 0 and all(map(math.isfinite, (o, h, l, c))): rows.append((int(_iso(x["time"])), o, max(h, o, c), min(l, o, c), c)); sp.append(max(0.0, a[0] - b[0]))
        except (KeyError, TypeError, ValueError): continue
    return rows, sp


def score_market(rows, sp, group, now, batch):
    """One market, the same strategies, costs and month table as the sequential Lab. Safe to run in a process pool."""
    fr = L.frames(rows, sp, group)
    tests = L.test_market(fr, group)
    months = {s: L.months(r, now, START) for s, r in tests.items()}
    regimes = {s: L.regime_split(r, fr[s[3]]) for s, r in tests.items()}
    return months, W.test_market(fr, group, batch, START, now), regimes
def score_gold_market(rows, sp, group, now, batch, gold_batch, symbol):
    """Same one native XAU/USD fetch; separate generated Gold rule evidence."""
    main=score_market(rows,sp,group,now,batch)
    try:
        if group!="METALS" or symbol!="XAUUSD": raise ValueError("wrong Gold source")
        gold=W.gold_screen(rows,sp,gold_batch,START,now)
    except Exception as exc:
        gold={"state":"unavailable","reason":"Gold rule simulation failed: "+type(exc).__name__,"activation":False}
    return (*main,gold)



def fold(book, notes, used, group, one, mine, regimes=None, book_reg=None):
    """Add one market's month tables. Sums commute, so finishing markets out of order does not change the picks."""
    W.add(notes, mine)
    for s, mm in one.items(): book[s] = book[s] + mm if s in book else mm
    if regimes is not None and book_reg is not None:
        for s, rg in regimes.items(): book_reg[s] = L.merge_regime(book_reg.get(s), rg)
    used[group] = used.get(group, 0) + 1


async def candles(client, cfg, m, now):
    """H1 bid/ask pages for one market from 2015. Returns (rows, spreads, missed). missed means OANDA has no history for it."""
    import asyncio
    rows, sp, t, tries = [], [], START, 0
    while t < now - 7200:
        r = await client.get(f"{cfg[0]}/instruments/{m.code}/candles", headers={"Authorization": "Bearer " + cfg[1]},
                             params={"price": "BA", "granularity": "H1", "from": str(int(t)), "count": 5000})
        if r.status_code in (429, 500, 502, 503, 504) and tries < 6:          # busy: wait and ask again, instead of losing the whole run
            tries += 1; await asyncio.sleep(2 ** tries); continue
        if 400 <= r.status_code < 500 and r.status_code not in (401, 403, 429): return [], [], True
        try: r.raise_for_status()
        except Exception as exc: exc.sym = m.sym; raise
        tries = 0
        a, b = ba_rows(r.json())
        if not a or a[-1][0] + 3600 <= t: break
        rows += a; sp += b; t = a[-1][0] + 3600; await asyncio.sleep(.15)
    return rows, sp, False


class Lab:
    def __init__(self, db):
        self.db, self.running, self.progress, self.seen = db, False, 0, {}
        self.gold_running=False
        with db() as con: r = con.execute("SELECT v FROM settings WHERE k='scanner_lab'").fetchone()
        try:
            self.data = json.loads(r[0]) if r else {}
            if self.data.get("rule") != L.RULE: self.data = json.load(open(SEED))
        except (OSError, ValueError): self.data = {}
        self.data["rule"] = L.RULE; self.data.setdefault("picks", []); self.data.setdefault("log", [])
        if "writer" not in self.data:
            try: self.data["writer"] = json.load(open(WRITTEN))
            except (OSError, ValueError): self.data["writer"] = {"written": 0, "steps": [0] * 6, "kept": [], "recent": [], "round": 0}

    @staticmethod
    def spec(i):
        g, f, p, tf, x, sd = i.split("|"); return (g, f, float(p) if "." in p else int(p), int(tf), x, sd)

    def save(self):
        with self.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_lab',?)", (json.dumps(self.data),))

    def say(self, text, now=None):
        self.data["log"] = [{"t": now or time.time(), "text": text}] + self.data["log"][:60]

    def trading(self):
        """The Lab's picks and whatever the writer kept. A written strategy is always on trial, whatever its numbers."""
        return self.data["picks"] + [{**q, "passed": False} for q in self.data.get("writer", {}).get("kept", [])]

    # ── live signals ──────────────────────────────────────────
    def dropped(self, tag, proof, market=None, pairs=None):
        """Out once 30 or more paper trades are clearly losing (average still below zero with 2.5 errors added back).

        A (strategy, market) pair can be muted on its own once that pair has enough samples, without dropping the strategy everywhere.
        """
        p = proof.get(tag)
        if p and p["n"] >= 30 and p["low"] is not None and 2 * p["avg"] - p["low"] < 0: return True
        if market and pairs:
            from . import book as B
            return B.pair_dropped(tag, market, pairs)
        return False

    def fired(self, markets, now, proof, pairs=None):
        """Strategies whose rule triggered on the newest closed bar, on every market in their group. Taken at the start of the next bar, or
        when the market next opens (many indices are shut when the daily bar ends). If the spread or news blocks it, it is offered again for an hour."""
        out, cache = [], {}
        picks = {q["id"]: q for q in self.trading()}
        for q in self.trading():
            s = self.spec(q["id"]); tag = L.name(s)
            for m in markets.values():
                if m.group != s[0]: continue
                rows = m.bars.get(s[3]) or []
                if len(rows) < 260 or not quote_live(m.quote, now): continue
                key, late = f"lab:{m.sym}:{q['id']}:{rows[-1][0]}", now - (rows[-1][0] + s[3] * 60); seen = self.seen.get(key)
                if seen is None:
                    m15 = m.bars.get(15) or []; opening = bool(m15) and now - (m15[-1][0] + 900) > 1800          # no recent 15-minute bar: the market has only just opened
                    if not (0 <= late <= LATE or (opening and 0 <= late <= WAIT)): continue
                elif seen < 0 or now - seen > RETRY: continue
                if (m.sym, s[3]) not in cache:
                    x = np.asarray(rows, float); b = dict(zip("tohlc", (x[:, 0].astype(np.int64), *(x[:, k].copy() for k in range(1, 5))))); b["atr"] = L.atr(b["h"], b["l"], b["c"]); cache[(m.sym, s[3])] = b
                v = L.live_signal(cache[(m.sym, s[3])], s)
                self.seen[key] = (seen or now) if v else -1
                if v:
                    muted = self.dropped(tag, proof, m.sym, pairs)
                    label = L.regime_now(cache[(m.sym, s[3])])
                    if L.regime_blocked((picks.get(q["id"]) or {}).get("regimes") or q.get("regimes"), label): muted = True
                    out.append({"sym": m.sym, "id": q["id"], "tag": tag, "key": key, "ok": not muted, "t": q.get("t", 0), "passed": bool(q.get("passed")), "five_year": q.get("five_year"), "regime": label, **v})
        return out

    # ── weekly re-pick ────────────────────────────────────────
    def due(self, now):
        return (not self.running and now-self.data.get("ran",0)>EVERY
                and now-float(self.data.get("weekly_last_attempt") or 0)>=6*3600)

    async def run(self, client, cfg, markets, now):
        """Downloads and scores every OANDA market in parallel, then the same choose() as the study. Old picks stay in charge until it finishes."""
        import asyncio
        from concurrent.futures import ProcessPoolExecutor
        import multiprocessing as mp
        self.running = True
        try:
            # Persist attempt before downloads or process startup. If the host
            # exits abruptly, reopening does not immediately repeat the job.
            self.data["weekly_last_attempt"]=now
            self.save()
            ms = [m for m in markets.values() if m.source == "oanda" and m.group in L.FLOOR]; book, used, missed, book_reg = {}, {}, [], {}; w = self.data["writer"]; batch, notes = W.ideas(1000 + w["round"], W.WEEKLY, {q["id"] for q in w["kept"]+w.get("awaiting_review",[])}), {}
            previous=self.data.get("gold_writer") or {}; seen=previous.get("seen") or []; gold_batch=W.gold_ideas(600000+int(previous.get("round",0)),seen) if self.gold_due(now) else []; gold_result=None
            ncpu,nfetch=server_limits()
            n=max(1,len(ms))
            print(f"HAZWAY_LAB_BUDGET workers={ncpu} fetch={nfetch} inflight={max(ncpu,nfetch)}",flush=True)
            sem, loop, done = asyncio.Semaphore(nfetch), asyncio.get_running_loop(), 0
            ctx = mp.get_context("spawn")
            pool=ProcessPoolExecutor(max_workers=ncpu,mp_context=ctx)
            try:
                async def one(m):
                    nonlocal done
                    async with sem:
                        rows, sp, miss = await candles(client, cfg, m, now)
                    if miss: hit = ("miss", m.sym)
                    elif len(rows) < NEED_BARS: hit = ("short", m.sym)
                    else:
                        if m.sym=="XAUUSD" and gold_batch:
                            scored,mine,regimes,gold=await loop.run_in_executor(pool,score_gold_market,rows,sp,m.group,now,batch,gold_batch,m.sym)
                            hit=("ok",m.sym,m.group,scored,mine,regimes,gold)
                        else:
                            scored, mine, regimes = await loop.run_in_executor(pool, score_market, rows, sp, m.group, now, batch)
                            hit = ("ok", m.sym, m.group, scored, mine, regimes)
                    done += 1; self.progress = round(done / n, 3)
                    return hit
                async for hit in bounded_batches(ms,max(ncpu,nfetch),one):
                    if hit[0] == "miss": missed.append(hit[1])
                    elif hit[0] == "ok":
                        fold(book, notes, used, hit[2], hit[3], hit[4], hit[5], book_reg)
                        if hit[1]=="XAUUSD" and len(hit)>6: gold_result=hit[6]
            finally:
                await close_pool(pool)
            if gold_batch:
                self.record_gold(gold_result or {"state":"unavailable","reason":"XAUUSD native history not returned; no Gold test"},gold_batch,now)
            count = sum(used.values())
            if missed: self.say(f"No history for {len(missed)} markets: " + ", ".join(missed[:8]), now)
            if count < 20: raise RuntimeError(f"only {count} markets had enough history")
            self.wrote(W.verdicts(notes, START), now)
            got = L.choose(book, trial=True); bar = L.luck_bar(len(book))
            for _, g in got: g["passed"] = g["passed"] and g["t"] > bar                             # testing thousands makes the best one look good by luck: it has to beat that too
            keep = [q for q in self.data["picks"] if self.spec(q["id"])[0] not in used]            # groups OANDA has no history for keep their last picks
            old, new = {q["id"] for q in self.data["picks"]}, [{"id": L.sid(s), "n": g["n"], "avg": round(g["avg"], 3), "t": round(g["t"], 2), "passed": g["passed"], "five_year": g.get("five_year"), "regimes": book_reg.get(s)} for s, g in got]
            self.data.update(picks=new + keep, trials=len(book), markets=count, updated=now, ran=now)
            ids = {q["id"] for q in new + keep}
            for i in ids - old: self.say("Added: " + L.name(self.spec(i)) + " on " + i.split("|")[0].title(), now)
            for i in old - ids: self.say("Retired: " + L.name(self.spec(i)) + " on " + i.split("|")[0].title(), now)
            self.say(f"Tested {len(book):,} strategies on {count} markets. {sum(bool(q.get('passed')) for q in new + keep)} passed, the rest are on trial.", now)
        except Exception as exc:
            self.data["ran"] = now - EVERY + 6 * 3600                                              # try again in six hours
            who = getattr(exc, "sym", None)
            self.say("Test run stopped: " + (f"OANDA answered {exc.response.status_code} for {who or '?'}" if hasattr(exc, "response") else str(exc)[:80] if isinstance(exc, RuntimeError) else type(exc).__name__) + ". Trying again in six hours.", now)
        finally:
            self.running, self.progress = False, 0; self.save()

    def wrote(self, verdicts, now):
        """Keep new generated rules in review; preserve previously enabled paper trials."""
        w = self.data["writer"]; w["round"] += 1; w["written"] += len(verdicts); w["ran"] = now
        for v in verdicts: w["steps"][v["step"]] += 1
        new = [v for v in verdicts if v["step"] == 5]; w["recent"] = (new + [v for v in verdicts if v["step"] < 5])[:14]
        w["awaiting_review"] = sorted({q["id"]:q for q in (w.get("awaiting_review",[])+new)}.values(),key=lambda v: -v["unseen"]["t"])[:MAX_WRITTEN]
        self.say(f"Wrote {len(verdicts)} strategies; {len(new)} historical passes awaiting review. Existing paper trials unchanged.", now)

    def gold_due(self,now):
        d=self.data.get("gold_writer") or {}
        return not getattr(self,"gold_running",False) and now-float(d.get("at") or 0)>=EVERY and now-float(d.get("last_attempt") or 0)>=6*3600

    def record_gold(self,result,batch,now):
        previous=self.data.get("gold_writer") or {}
        if result.get("state")=="recorded":
            self.data["gold_writer"]={**result,"at":now,"last_attempt":now,"last_attempt_status":"completed",
                "round":int(previous.get("round",0))+1,"total_tested":int(previous.get("total_tested",0))+result["tested"],
                "seen":list(dict.fromkeys((previous.get("seen") or [])+[L.sid(s) for s in batch]))[-4096:]}
            self.say(f"Gold rule writer tested {result['tested']} XAUUSD ideas; {result['screen_passed']} historical screens passed; none automatically armed.",now)
        else:
            self.data["gold_writer"]={**previous,"last_attempt":now,"last_attempt_status":result.get("reason","No Gold backtest receipt"),"activation":False}

    async def run_gold(self,client,cfg,markets,now):
        """First Gold-only research run and weekly retries, independent of full Lab.
        One bounded worker, existing OANDA credential and no publication hook."""
        import asyncio
        from concurrent.futures import ProcessPoolExecutor
        import multiprocessing as mp
        if not self.gold_due(now): return
        previous=self.data.get("gold_writer") or {}
        self.data["gold_writer"]={**previous,"last_attempt":now,"last_attempt_status":"running","activation":False}
        self.gold_running=True
        batch=W.gold_ideas(600000+int(previous.get("round",0)),previous.get("seen") or [])
        result={"state":"unavailable","reason":"XAUUSD native history unavailable","activation":False}
        try:
            self.save()
            market=markets.get("XAUUSD")
            if market is not None and market.source=="oanda" and market.sym=="XAUUSD" and market.group=="METALS":
                rows,sp,miss=await asyncio.wait_for(candles(client,cfg,market,now),timeout=300)
                if not miss and len(rows)>=NEED_BARS:
                    ctx=mp.get_context("spawn")
                    pool=ProcessPoolExecutor(max_workers=1,mp_context=ctx)
                    try:
                        result=await asyncio.get_running_loop().run_in_executor(pool,W.gold_screen,rows,sp,batch,START,now)
                    finally:
                        await close_pool(pool)
        except Exception as exc:
            result={"state":"unavailable","reason":"Gold historical screen failed: "+type(exc).__name__,"activation":False}
        finally:
            self.record_gold(result,batch,now);self.gold_running=False;self.save()

    def gold_writing(self):
        d=self.data.get("gold_writer") or {}
        return {**{k:v for k,v in d.items() if k not in ("seen","results")},"results":(d.get("results") or [])[:12],
                "state":"running" if getattr(self,"gold_running",False) else d.get("state","awaiting scheduled XAUUSD history"),"activation":False,
                "next_due":max(float(d.get("at") or 0)+EVERY if d.get("at") else 0,float(d.get("last_attempt") or 0)+6*3600) or None}

    # ── page ──────────────────────────────────────────────────
    def writing(self, proof, need):
        w = self.data["writer"]
        def one(v, full):
            s = self.spec(v["id"]); p = proof.get(L.name(s)) or {}
            q = {"name": L.name(s).split(" · ")[0], "group": s[0], "tf": L.TFS[s[3]], "about": W.words(s), "step": v["step"], "n": v["n"], "avg": v["avg"], "unseen": v.get("unseen")}
            return {**q, "code": W.code(s[1], s[2]), "dropped": self.dropped(L.name(s), proof), "paper": {"n": p.get("n", 0), "avg": p.get("avg"), "need": need}} if full else {**q, "code": W.code(s[1], s[2])}
        return {"written": w["written"], "steps": w["steps"], "names": W.STEPS, "ran": w.get("ran"), "weekly": W.WEEKLY, "kept": [one(v, True) for v in w["kept"]], "recent": [one(v, False) for v in w["recent"]], "awaiting_review":[one(v,False) for v in w.get("awaiting_review",[])], "activation_policy":"New generated rules require separate validation and owner review; existing paper trials unchanged."}

    def view(self, proof, need):
        d, out = self.data, []; bar = L.luck_bar(d.get("trials") or 0)
        from . import book as B
        for q in d["picks"]:
            s = self.spec(q["id"]); tag = L.name(s); p = proof.get(tag) or {}
            edge = B.rolling_edge(self.db, tag); paused = B.lab_trial_paused(edge)
            status = "dropped" if self.dropped(tag, proof) else "paused" if paused else "active" if q.get("passed") or p.get("proven") else "testing"
            out.append({"id": q["id"], "name": f"{s[1]} {s[2]:g}" + (" (longs)" if s[5] == "long" else ""), "group": s[0], "tf": L.TFS[s[3]], "exit": s[4], "status": status,
                        "source": L.SOURCE.get(s[1], ""), "about": L.ABOUT.get(s[1], ""), "held": L.HELD.get(s[:2]), "side": s[5], "passed": bool(q.get("passed")), "proven": bool(p.get("proven")), "beats": (q.get("t") or 0) > bar, "years": q.get("years"), "win": q.get("win"), "train": {"n": q["n"], "avg": q["avg"], "t": q.get("t")}, "unseen": q.get("unseen"), "paper": {"n": p.get("n", 0), "avg": p.get("avg"), "need": need}, "regimes": q.get("regimes"),
                        "auto_paused": paused, "edge": {"n": edge.get("n"), "avg": edge.get("avg"), "ready": edge.get("ready")}})
        return {"ready": bool(d.get("trials")), "running": self.running, "progress": self.progress, "updated": d.get("updated") or d.get("through"), "trials": d.get("trials"), "bar": bar, "markets": d.get("markets"),
                "years": d.get("years") or [], "proc": d.get("proc"), "families": len(L.FAMILIES), "simulated": d.get("simulated"), "strategies": out, "log": d["log"][:20],"gold_writer":self.gold_writing()}
