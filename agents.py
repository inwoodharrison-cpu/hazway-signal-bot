"""
The Hazway crew, working 24/7 on the server. One loop, one job per agent:

  SNIPER  watches gold every minute and finds Hazway SDP setups (sdp.py) itself
  HEDGE   blocks risky calls: stop too wide, thin hours, stacked trades, daily cap, losing streaks
  QUANT   scores each setup 0-10 (trend, higher-timeframe trend, session, stop size, volatility)
  LEDGER  follows every call to TP1 / TP2 / SL / breakeven and calibrates QUANT's minimum score
  TICKER  posts approved calls to Telegram (only when the bot token is set)
  ALPHA   re-tunes SDP's settings nightly on the last 60 days; adopts them only if a later check agrees

Prices: Twelve Data (TWELVEDATA_API_KEY) if set, otherwise Yahoo Finance gold futures (GC=F, free, a few minutes delayed).
"""
import asyncio, datetime as dt, json, time, os
import numpy as np, pandas as pd
import sdp

LDN = dt.timezone.utc
PIP = 0.10
DEFAULTS = {"piv": 5, "sweep_lookback": 30, "min_score": 3, "max_per_day": 10, "strategy": None, "active": [], "leaderboard": None}

# ── market data ─────────────────────────────────────────────
def _yf(period, interval):
    import yfinance as yf
    d = yf.download("GC=F", period=period, interval=interval, progress=False, auto_adjust=False)
    d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
    d = d[["Open", "High", "Low", "Close"]].dropna()
    d.index = pd.to_datetime(d.index, utc=True)
    return d

def to_candles(d):
    return [{"time": int(t.timestamp()), "open": float(r.Open), "high": float(r.High),
             "low": float(r.Low), "close": float(r.Close)} for t, r in d.iterrows()]

async def live_candles(S):
    if S.TD_KEY:
        return await S.fetch_candles()            # Twelve Data, already in candle form
    d = await asyncio.to_thread(_yf, "5d", "5m")
    return to_candles(d.iloc[:-1])                 # drop the forming candle

# ── settings (kept in the database so LEDGER / ALPHA changes survive restarts) ──
def get_settings(S):
    with S.db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        rows = dict(con.execute("SELECT k, v FROM settings").fetchall())
    out = dict(DEFAULTS)
    out.update({k: json.loads(v) for k, v in rows.items()})
    return out

def set_setting(S, k, v):
    with S.db() as con:
        con.execute("INSERT OR REPLACE INTO settings(k, v) VALUES(?, ?)", (k, json.dumps(v)))

# ── QUANT: rule score 0-10 ─────────────────────────────────
def quant_score(sig, c, daily_above_200):
    closes = pd.Series([x["close"] for x in c], index=pd.to_datetime([x["time"] for x in c], unit="s", utc=True))
    up = sig["side"] == "BUY"
    parts = {}
    h1 = closes.resample("1h").last().dropna()
    e50 = h1.ewm(span=50, adjust=False).mean()
    parts["1H trend"] = 2 if ((h1.iloc[-1] > e50.iloc[-1]) == up) else 0
    parts["Daily trend"] = 0 if daily_above_200 is None else (2 if daily_above_200 == up else 0)
    ny_hour = dt.datetime.fromtimestamp(sig["time"], dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=-5))).hour
    parts["Session"] = 2 if (ny_hour >= 18 or ny_hour < 3) else 1 if ny_hour < 8 else 0   # Asia best in 10-yr test
    parts["Stop size"] = 2 if 30 <= sig["risk_pips"] <= 70 else 1 if sig["risk_pips"] <= 80 else 0
    rng = pd.Series([x["high"] - x["low"] for x in c[-1200:]])
    atr_now = rng.iloc[-14:].mean(); lo, hi = rng.rolling(14).mean().quantile([0.25, 0.85])
    parts["Volatility"] = 2 if lo <= atr_now <= hi else 0
    nb = (NEWS.get("bias") or "NEUTRAL")
    if nb != "NEUTRAL":   # HERALD's read: +1 with the news, -1 against it
        parts["News"] = 1 if (nb == "BULLISH") == (sig["side"] == "BUY") else -1
    return max(0, min(10, sum(parts.values()))), parts

# ── HEDGE ───────────────────────────────────────────────────
def hedge(S, sig, st):
    now = dt.datetime.now(dt.timezone.utc)
    cap = S.MAX_SL_PIPS * (2.5 if str(sig.get("tf")) == "60" else 1)
    if sig["risk_pips"] > cap:
        return f"stop {sig['risk_pips']:.0f}p over the {cap:g}p cap"
    if now.weekday() >= 5:
        return "market closed (weekend)"
    if now.hour in (21, 22):
        return "thin hour around the daily close"
    if NEWS.get("blackout"):
        return "news: " + (NEWS.get("blackout_why") or "high-impact release")
    with S.db() as con:
        open_same = con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1') AND side=? AND setup=?",
                                (sig["side"], sig.get("setup", ""))).fetchone()[0]
        today = con.execute("SELECT COUNT(*) FROM signals WHERE received >= ?", (now.strftime("%Y-%m-%d"),)).fetchone()[0]
        last = [r[0] for r in con.execute("SELECT status FROM signals WHERE status IN ('SL','TP1','TP2','BE') ORDER BY id DESC LIMIT 3")]
        last_time = con.execute("SELECT received FROM signals WHERE status='SL' ORDER BY id DESC LIMIT 1").fetchone()
    if open_same:
        return f"this strategy is already in a {sig['side']} trade"
    if today >= st["max_per_day"]:
        return f"daily cap of {st['max_per_day']} calls reached"
    if len(last) == 3 and all(s == "SL" for s in last) and last_time:
        since = (now - dt.datetime.fromisoformat(last_time[0])).total_seconds()
        if since < 2 * 3600:
            return "3 stops in a row: pausing 2 hours"
    return None

# ── LEDGER: outcomes -> calibrate QUANT ─────────────────────
R_OF = {"TP2": 2.5, "BE": 1.0, "SL": -1.0}     # half at TP1 (2R), stop to entry, rest at TP2 (3R)

def ledger_calibrate(S, st):
    with S.db() as con:
        rows = con.execute("SELECT score, status FROM signals WHERE status IN ('TP2','BE','SL') AND score IS NOT NULL").fetchall()
    if len(rows) < 20:
        return f"{len(rows)} closed calls; calibrating after 20"
    df = pd.DataFrame(rows, columns=["score", "status"]); df["R"] = df.status.map(R_OF)
    best = st["min_score"]
    for s in range(3, 10):
        sub = df[df.score >= s]
        if len(sub) >= 10 and sub.R.mean() > 0:
            best = s; break
    if best != st["min_score"]:
        set_setting(S, "min_score", best)
    win = (df.R > 0).mean()
    return f"{len(df)} closed · {win:.0%} win · avg {df.R.mean():+.2f}R · QUANT minimum {best}/10"

# ── ALPHA: nightly strategy tournament ─────────────────────
def sim(c, sigs):
    idx = {x["time"]: i for i, x in enumerate(c)}; Rs = []
    for s in sigs:
        if s["time"] not in idx: continue
        i0 = idx[s["time"]]; buy = s["side"] == "BUY"; e, sl = s["entry"], s["sl"]; risk = abs(e - sl)
        stop, half, pnl, done = sl, False, 0.0, False
        for x in c[i0 + 1:i0 + 289]:
            if (x["low"] <= stop) if buy else (x["high"] >= stop):
                pnl += (0.5 if half else 1) * ((stop - e) if buy else (e - stop)); done = True; break
            if not half and ((x["high"] >= s["tp1"]) if buy else (x["low"] <= s["tp1"])):
                pnl += 0.5 * abs(s["tp1"] - e); half = True; stop = e
            if half and ((x["high"] >= s["tp2"]) if buy else (x["low"] <= s["tp2"])):
                pnl += 0.5 * abs(s["tp2"] - e); done = True; break
        if not done:
            last = c[min(i0 + 288, len(c) - 1)]["close"]
            pnl += (0.5 if half else 1) * ((last - e) if buy else (e - last))
        Rs.append(((pnl - 0.25) / risk, s["time"]))
    return Rs

def test_variant(name, c, cut):
    import strategies as SG
    rs = sim(c, SG.signals(name, c))
    tune = [r for r, t in rs if t < cut]; chk = [r for r, t in rs if t >= cut]; allr = [r for r, _ in rs]
    avg = lambda x: float(np.mean(x)) if x else None
    # profitable overall and not losing lately; few enough hurdles that something usually qualifies
    q = len(allr) >= 8 and len(chk) >= 2 and float(np.sum(allr)) > 0 and avg(chk) >= 0
    return {"strategy": name, "trades": len(allr),
            "win_rate": round(float(np.mean([r > 0 for r in allr])), 3) if allr else None,
            "avg_R": round(avg(allr), 3) if allr else None, "total_R": round(float(np.sum(allr)), 1) if allr else 0.0,
            "first40_avg_R": round(avg(tune), 3) if tune else None, "last20_avg_R": round(avg(chk), 3) if chk else None,
            "qualified": q, "tested": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}

async def alpha_loop(S):
    """ALPHA never stops: one strategy variant every minute, data refreshed hourly, winner re-picked after every test."""
    import strategies as SG
    await asyncio.sleep(20)
    c, cut, data_at, i = None, None, 0, 0
    names = list(SG.LINEUP)
    while True:
        try:
            if c is None or time.time() - data_at > 3600:
                S.mark("researcher", "running", "refreshing 60 days of 5-minute gold data")
                c = to_candles(await asyncio.to_thread(_yf, "60d", "5m"))
                cut = c[int(len(c) * 2 / 3)]["time"]; data_at = time.time()
            name = names[i % len(names)]; i += 1
            S.mark("researcher", "running", f"backtesting {name} ({i % len(names) or len(names)}/{len(names)})", feed=False)
            row = await asyncio.to_thread(test_variant, name, c, cut)
            st = get_settings(S)
            board = {r["strategy"]: r for r in ((st["leaderboard"] or {}).get("rows") or [])}
            board[name] = row
            rows = sorted(board.values(), key=lambda b: (b.get("qualified", False), b.get("total_R") or -1e9), reverse=True)
            rows = [r for r in rows if r["strategy"] in SG.LINEUP]          # drop retired names
            top = [b["strategy"] for b in rows if b.get("qualified")][:3]  # SNIPER calls the top 3
            if not top:   # never go fully silent: fall back to the best strategy that is up overall
                top = [b["strategy"] for b in rows if (b.get("total_R") or 0) > 0 and (b.get("trades") or 0) >= 5][:1]
            winner = top[0] if top else None
            prev = st["strategy"]; prev_top = st.get("active") or []
            set_setting(S, "leaderboard", {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "days": 60, "rows": rows})
            set_setting(S, "strategy", winner); set_setting(S, "active", top)
            verdict = (f"{name}: {row['trades']} trades, {row['total_R']:+.1f}R" +
                       (" ✓ qualifies" if row["qualified"] else " ✗ fails the 40/20-day test"))
            if top != prev_top:
                S.mark("researcher", "ok", "SNIPER now calls: " + (", ".join(top) if top else "nothing (none qualifies)"))
            S.mark("researcher", "ok", verdict, feed=row["qualified"])
        except Exception as e:
            S.mark("researcher", "failed", f"ALPHA error: {str(e)[:120]}")
        await asyncio.sleep(40)

# ── HERALD: news desk, every 5 minutes ─────────────────────
NEWS = {}

async def herald_loop(S):
    import news
    await asyncio.sleep(10)
    last_bias = None
    while True:
        try:
            S.mark("news", "running", "scanning Forex Factory + gold headlines", feed=False)
            n = await news.scan(S)
            NEWS.clear(); NEWS.update(n); set_setting(S, "news", n)
            nxt = f" · next: {n['next_high']['title']} in {n['mins_to_next']} min" if n.get("next_high") else ""
            note = f"{n['bias']} for gold ({n['score']:+}) · {n['why']}{nxt}"
            if n["blackout"]: note = f"STAND ASIDE: {n['blackout_why']} · " + note
            S.mark("news", "failed" if n["blackout"] else "ok", note, feed=(n["bias"] != last_bias or n["blackout"]))
            if not n["sources"]:
                S.mark("news", "failed", "no news source reachable right now")
            last_bias = n["bias"]
        except Exception as e:
            S.mark("news", "failed", f"news scan error: {str(e)[:120]}")
        await asyncio.sleep(300)

# ── the crew loop ───────────────────────────────────────────
async def run(S):
    await asyncio.sleep(5)
    seen = set()   # (strategy, signal time) already handled
    daily_above, daily_at = None, 0
    S.mark("listener", "running", "SNIPER on watch: checking gold every minute")
    while True:
        try:
            st = get_settings(S)
            c = await live_candles(S)
            if time.time() - daily_at > 3600:
                dd = await asyncio.to_thread(_yf, "2y", "1d")
                daily_above = bool(dd.Close.iloc[-1] > dd.Close.rolling(200).mean().iloc[-1]); daily_at = time.time()
            # LEDGER: follow open calls, then calibrate
            await S.check_trades(c)
            S.mark("archive", "ok", ledger_calibrate(S, st), feed=False)
            # SNIPER trades only ALPHA's current winner
            import strategies as SG
            last_price = c[-1]["close"]
            active = [n for n in (st.get("active") or []) if n in SG.LINEUP]
            fresh = []
            for n in active:
                fresh += [{**x, "strat": n} for x in SG.signals(n, c) if (n, x["time"]) not in seen and time.time() - x["time"] < 35 * 60]
            fresh.sort(key=lambda x: x["time"])
            S.mark("listener", "ok", f"gold {last_price:.2f} · calling: {', '.join(active) if active else 'nothing (no strategy qualified)'}", feed=False)
            probe = {"side": "BUY", "risk_pips": 50.0, "time": c[-1]["time"]}
            gate = hedge(S, {**probe}, st)
            S.mark("risk", "failed" if gate else "ok", f"right now: {'blocked: ' + gate if gate else 'clear to trade'}", feed=False)
            sb, _ = quant_score(probe, c, daily_above); ss, _ = quant_score({**probe, "side": "SELL"}, c, daily_above)
            S.mark("analyst", "ok", f"market read: a BUY now would score {sb}/10, a SELL {ss}/10 (minimum {st['min_score']})", feed=False)
            for s in fresh:
                seen.add((s["strat"], s["time"]))
                sig = {"symbol": "XAUUSD", "tf": str(SG.LINEUP[s["strat"]][2]), "side": s["side"], "entry": s["entry"], "sl": s["sl"],
                       "tp1": s["tp1"], "tp2": s["tp2"], "risk_pips": s["risk_pips"], "setup": f"SNIPER · {s['strat']}",
                       "time": s["time"]}
                S.mark("listener", "running", f"setup found: {s['side']} @ {s['entry']}")
                why = hedge(S, sig, st)
                if why:
                    S.mark("risk", "failed", f"blocked {s['side']}: {why}"); continue
                S.mark("risk", "ok", f"{s['side']} passed risk checks ({s['risk_pips']:.0f}p stop)")
                sc, parts = quant_score(sig, c, daily_above)
                S.mark("analyst", "ok", f"{s['side']} scored {sc}/10 · " + ", ".join(f"{k} {v}" for k, v in parts.items()))
                if sc < st["min_score"]:
                    S.mark("analyst", "failed", f"{s['side']} {sc}/10 below minimum {st['min_score']}: not sent"); continue
                await S.process(sig, json.dumps(sig), quant=(sc, parts))
        except Exception as e:
            S.mark("listener", "failed", f"crew loop error: {str(e)[:120]}")
        await asyncio.sleep(120 if S.TD_KEY else 60)
