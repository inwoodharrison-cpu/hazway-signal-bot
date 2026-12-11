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
DEFAULTS = {"piv": 5, "sweep_lookback": 30, "min_score": 5, "max_per_day": 6}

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
    return sum(parts.values()), parts

# ── HEDGE ───────────────────────────────────────────────────
def hedge(S, sig, st):
    now = dt.datetime.now(dt.timezone.utc)
    if sig["risk_pips"] > S.MAX_SL_PIPS:
        return f"stop {sig['risk_pips']:.0f}p over the {S.MAX_SL_PIPS:g}p cap"
    if now.weekday() >= 5:
        return "market closed (weekend)"
    if now.hour in (21, 22):
        return "thin hour around the daily close"
    with S.db() as con:
        open_same = con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1') AND side=?", (sig["side"],)).fetchone()[0]
        today = con.execute("SELECT COUNT(*) FROM signals WHERE received >= ?", (now.strftime("%Y-%m-%d"),)).fetchone()[0]
        last = [r[0] for r in con.execute("SELECT status FROM signals WHERE status IN ('SL','TP1','TP2','BE') ORDER BY id DESC LIMIT 3")]
        last_time = con.execute("SELECT received FROM signals WHERE status='SL' ORDER BY id DESC LIMIT 1").fetchone()
    if open_same:
        return f"already in a {sig['side']} trade"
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

# ── ALPHA: nightly re-tune with a later-period check ───────
def sim(c, res):
    idx = {x["time"]: i for i, x in enumerate(c)}; Rs = []
    for s in res["signals"]:
        i0 = idx[s["time"]]; buy = s["side"] == "BUY"; e, sl = s["entry"], s["sl"]; risk = abs(e - sl)
        stop, half, pnl = sl, False, 0.0
        for x in c[i0 + 1:i0 + 289]:
            if (x["low"] <= stop) if buy else (x["high"] >= stop):
                pnl += (0.5 if half else 1) * ((stop - e) if buy else (e - stop)); break
            if not half and ((x["high"] >= s["tp1"]) if buy else (x["low"] <= s["tp1"])):
                pnl += 0.5 * abs(s["tp1"] - e); half = True; stop = e
            if half and ((x["high"] >= s["tp2"]) if buy else (x["low"] <= s["tp2"])):
                pnl += 0.5 * abs(s["tp2"] - e); break
        Rs.append((pnl - 0.25) / risk)
    return np.array(Rs)

def alpha_retune(S, st):
    d = _yf("60d", "5m"); c = to_candles(d)
    cut = int(len(c) * 2 / 3); tune, check = c[:cut], c[cut - 300:]
    def score(cs, piv, sw):
        r = sim(cs, sdp.compute(cs, piv=piv, sweep_lookback=sw, max_sl=S.MAX_SL_PIPS)); return r
    cur = (st["piv"], st["sweep_lookback"]); best, best_r = cur, score(tune, *cur)
    base = best_r.mean() if len(best_r) else -9
    for piv in (3, 5, 7):
        for sw in (20, 30, 45):
            r = score(tune, piv, sw)
            if len(r) >= 15 and r.mean() > max(base, best_r.mean() if len(best_r) else -9) + 0.05:
                best, best_r = (piv, sw), r
    if best == cur:
        return f"kept swing {cur[0]}, sweep {cur[1]} (avg {base:+.2f}R on 40 days)"
    chk = score(check, *best); chk_cur = score(check, *cur)
    if len(chk) >= 5 and chk.mean() > 0 and chk.mean() > (chk_cur.mean() if len(chk_cur) else -9):
        set_setting(S, "piv", best[0]); set_setting(S, "sweep_lookback", best[1])
        return f"switched to swing {best[0]}, sweep {best[1]}: {best_r.mean():+.2f}R tuning, {chk.mean():+.2f}R check"
    return f"tested swing {best[0]}, sweep {best[1]} but the later check failed; kept {cur}"

# ── the crew loop ───────────────────────────────────────────
async def run(S):
    await asyncio.sleep(5)
    last_sig_time = int(time.time()) - 900
    daily_above, daily_at = None, 0
    last_alpha_day = None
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
            # SNIPER
            res = sdp.compute(c, piv=st["piv"], sweep_lookback=st["sweep_lookback"], max_sl=200)
            fresh = [s for s in res["signals"] if s["time"] > last_sig_time and time.time() - s["time"] < 20 * 60]
            last_price = c[-1]["close"]
            S.mark("listener", "ok", f"gold {last_price:.2f} · " + (f"{res['armed']} sweep armed" if res["armed"] else "no sweep armed")
                   + f" · swing {st['piv']}/sweep {st['sweep_lookback']}", feed=False)
            for s in fresh:
                last_sig_time = max(last_sig_time, s["time"])
                sig = {"symbol": "XAUUSD", "tf": "5", "side": s["side"], "entry": s["entry"], "sl": s["sl"],
                       "tp1": s["tp1"], "tp2": s["tp2"], "risk_pips": s["risk_pips"], "setup": "SNIPER · sweep + flip",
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
            # ALPHA nightly, 22:30 UTC
            now = dt.datetime.now(dt.timezone.utc)
            if now.hour == 22 and now.minute >= 30 and last_alpha_day != now.date():
                last_alpha_day = now.date()
                S.mark("researcher", "running", "nightly re-tune on the last 60 days")
                msg = await asyncio.to_thread(alpha_retune, S, st)
                S.mark("researcher", "ok", msg)
        except Exception as e:
            S.mark("listener", "failed", f"crew loop error: {str(e)[:120]}")
        await asyncio.sleep(120 if S.TD_KEY else 60)
