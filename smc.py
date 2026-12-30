"""
Price-action agents, all computed from real candles (no repainting: only closed bars and confirmed swings).

  STRUCTURE  H4 / H1 / M15 / M5 market structure: swing highs/lows (3-bar pivots), trend (HH+HL / LH+LL),
             last BOS (break with the trend) or CHoCH (break against it).
  LIQUIDITY  equal highs / equal lows (resting stops), today's Asia / London / New York session highs and lows,
             and fresh sweeps (wick through a level, close back inside).
  SMC        unfilled fair value gaps and order blocks on M15 and H1.
"""
import datetime as dt
from zoneinfo import ZoneInfo
import numpy as np

UK = ZoneInfo("Europe/London")

def bars(c, tf):
    if tf == 5: return c[:]
    out, cur = [], None
    for x in c:
        b = x["time"] - x["time"] % (tf * 60)
        if cur and cur["time"] == b:
            cur["high"] = max(cur["high"], x["high"]); cur["low"] = min(cur["low"], x["low"]); cur["close"] = x["close"]; cur["n"] += 1
        else:
            cur = {"time": b, "open": x["open"], "high": x["high"], "low": x["low"], "close": x["close"], "n": 1}; out.append(cur)
    if out and out[-1]["n"] < tf // 5: out.pop()            # drop the unfinished bar
    return out

def atr(b, n=14):
    tr = [b[i]["high"] - b[i]["low"] for i in range(max(0, len(b) - n), len(b))]
    return float(np.mean(tr)) if tr else 1.0

def swings(b, k=3):
    hi, lo = [], []
    for i in range(k, len(b) - k):
        if all(b[i]["high"] >= b[j]["high"] for j in range(i - k, i + k + 1)): hi.append((i, b[i]["high"]))
        if all(b[i]["low"] <= b[j]["low"] for j in range(i - k, i + k + 1)): lo.append((i, b[i]["low"]))
    return hi, lo

# ── STRUCTURE ────────────────────────────────────────────────
def structure_tf(b):
    if len(b) < 30: return {"trend": "?", "event": "—"}
    hi, lo = swings(b)
    if len(hi) < 2 or len(lo) < 2: return {"trend": "RANGE", "event": "—"}
    trend = "UP" if hi[-1][1] > hi[-2][1] and lo[-1][1] > lo[-2][1] else \
            "DOWN" if hi[-1][1] < hi[-2][1] and lo[-1][1] < lo[-2][1] else "RANGE"
    last_h, last_l, close = hi[-1][1], lo[-1][1], b[-1]["close"]
    event = "—"
    if close > last_h: event = "BOS ↑" if trend != "DOWN" else "CHoCH ↑"
    elif close < last_l: event = "BOS ↓" if trend != "UP" else "CHoCH ↓"
    if event.startswith("CHoCH"): trend = "UP" if "↑" in event else "DOWN"
    return {"trend": trend, "event": event, "swing_high": round(last_h, 2), "swing_low": round(last_l, 2)}

def structure(c5):
    out = {tf_l: structure_tf(bars(c5, tf)) for tf_l, tf in (("H4", 240), ("H1", 60), ("M15", 15), ("M5", 5))}
    ups = sum(v["trend"] == "UP" for v in out.values()); downs = sum(v["trend"] == "DOWN" for v in out.values())
    bias = "BULLISH" if ups >= 3 else "BEARISH" if downs >= 3 else "MIXED"
    return {"tfs": out, "bias": bias, "aligned": max(ups, downs),
            "why": " · ".join(f"{k} {v['trend']}{' ' + v['event'] if v['event'] != '—' else ''}" for k, v in out.items())}

def structure_score(sig, st):
    if not st: return 0
    buy = sig["side"] == "BUY"; t = st["tfs"]
    h = [t[k]["trend"] for k in ("H4", "H1")]
    if all(x == ("UP" if buy else "DOWN") for x in h): return 1
    if all(x == ("DOWN" if buy else "UP") for x in h): return -1
    return 0

# ── LIQUIDITY ────────────────────────────────────────────────
def liquidity(c5):
    out = {"levels": [], "sweeps": []}
    for tf_l, tf in (("M15", 15), ("H1", 60)):
        b = bars(c5, tf)[-160:]
        if len(b) < 30: continue
        tol = 0.12 * atr(b); hi, lo = swings(b, 2)
        for arr, name, side in ((hi, "Equal highs", "BUY-SIDE"), (lo, "Equal lows", "SELL-SIDE")):
            seen = set()
            for i in range(len(arr)):
                for j in range(i + 1, len(arr)):
                    if abs(arr[i][1] - arr[j][1]) <= tol and (i, j) not in seen:
                        lvl = round((arr[i][1] + arr[j][1]) / 2, 2)
                        later = b[arr[j][0] + 1:]
                        taken = any((x["high"] > lvl + tol) if side == "BUY-SIDE" else (x["low"] < lvl - tol) for x in later)
                        if not taken:
                            out["levels"].append({"name": f"{name} {tf_l}", "price": lvl, "side": side}); seen.add((i, j))
    # session highs / lows for today (UK clock)
    today = dt.datetime.now(UK).date()
    for name, a, z in (("Asia", 0, 7), ("London", 7, 12), ("New York", 12, 21)):
        xs = [x for x in c5 if dt.datetime.fromtimestamp(x["time"], UK).date() == today and a <= dt.datetime.fromtimestamp(x["time"], UK).hour < z]
        if len(xs) >= 6:
            out["levels"] += [{"name": f"{name} high", "price": round(max(x["high"] for x in xs), 2), "side": "BUY-SIDE"},
                              {"name": f"{name} low", "price": round(min(x["low"] for x in xs), 2), "side": "SELL-SIDE"}]
    # sweeps in the last hour: wick beyond a level, close back inside
    recent = c5[-12:]
    for l in out["levels"]:
        for x in recent:
            if l["side"] == "BUY-SIDE" and x["high"] > l["price"] and x["close"] < l["price"]:
                out["sweeps"].append({"level": l["name"], "price": l["price"], "dir": "BEARISH", "time": x["time"]}); break
            if l["side"] == "SELL-SIDE" and x["low"] < l["price"] and x["close"] > l["price"]:
                out["sweeps"].append({"level": l["name"], "price": l["price"], "dir": "BULLISH", "time": x["time"]}); break
    # keep it tidy: de-duplicate levels within $0.50
    lv = []
    for l in sorted(out["levels"], key=lambda l: l["price"]):
        if not lv or abs(lv[-1]["price"] - l["price"]) > 0.5: lv.append(l)
    out["levels"] = lv
    px = c5[-1]["close"] if c5 else 0
    above = [l for l in lv if l["price"] > px]; below = [l for l in lv if l["price"] <= px]
    out["nearest_above"] = above[0] if above else None; out["nearest_below"] = below[-1] if below else None
    sw = out["sweeps"][-1] if out["sweeps"] else None
    out["bias"] = sw["dir"] if sw else "NEUTRAL"
    out["why"] = (f"{sw['level']} {sw['price']} just swept → {sw['dir'].lower()}" if sw else "no fresh sweep") + \
                 f" · liquidity above {out['nearest_above']['price'] if above else '—'}, below {out['nearest_below']['price'] if below else '—'}"
    return out

def liquidity_score(sig, lq):
    if not lq or lq["bias"] == "NEUTRAL": return 0
    return 1 if (lq["bias"] == "BULLISH") == (sig["side"] == "BUY") else -1

# ── SMC: fair value gaps + order blocks ──────────────────────
def smc(c5):
    zones = []
    for tf_l, tf in (("M15", 15), ("H1", 60)):
        b = bars(c5, tf)[-200:]
        if len(b) < 20: continue
        a = atr(b)
        for i in range(2, len(b)):
            x0, x2 = b[i - 2], b[i]
            if x2["low"] > x0["high"] and x2["low"] - x0["high"] > 0.15 * a:          # bullish FVG
                zones.append({"type": f"Bull FVG {tf_l}", "top": x2["low"], "bot": x0["high"], "dir": "BULL", "i": i, "b": b})
            if x2["high"] < x0["low"] and x0["low"] - x2["high"] > 0.15 * a:          # bearish FVG
                zones.append({"type": f"Bear FVG {tf_l}", "top": x0["low"], "bot": x2["high"], "dir": "BEAR", "i": i, "b": b})
            body = abs(b[i]["close"] - b[i]["open"])
            if body > 1.5 * a:                                                        # displacement candle -> order block before it
                ob = b[i - 1]
                if b[i]["close"] > b[i]["open"] and ob["close"] < ob["open"]:
                    zones.append({"type": f"Bull OB {tf_l}", "top": ob["high"], "bot": ob["low"], "dir": "BULL", "i": i, "b": b})
                if b[i]["close"] < b[i]["open"] and ob["close"] > ob["open"]:
                    zones.append({"type": f"Bear OB {tf_l}", "top": ob["high"], "bot": ob["low"], "dir": "BEAR", "i": i, "b": b})
    live = []
    for z in zones:      # still unfilled / unbroken after it formed
        after = z["b"][z["i"] + 1:]
        if z["dir"] == "BULL" and all(x["low"] > z["bot"] for x in after) or z["dir"] == "BEAR" and all(x["high"] < z["top"] for x in after):
            live.append({k: (round(v, 2) if isinstance(v, float) else v) for k, v in z.items() if k not in ("b", "i")})
    px = c5[-1]["close"] if c5 else 0
    live.sort(key=lambda z: abs((z["top"] + z["bot"]) / 2 - px))
    inside = [z for z in live if z["bot"] <= px <= z["top"]]
    return {"zones": live[:8], "inside": inside[:2],
            "why": (f"price inside {inside[0]['type']} {inside[0]['bot']}–{inside[0]['top']}" if inside else
                    f"{len(live)} live zones · nearest {live[0]['type']} {live[0]['bot']}–{live[0]['top']}" if live else "no live FVG / OB zones")}

def smc_score(sig, sm):
    if not sm: return 0, ""
    e = sig["entry"]; buy = sig["side"] == "BUY"
    for z in sm.get("zones") or []:
        if z["bot"] - 0.3 <= e <= z["top"] + 0.3:
            if (z["dir"] == "BULL") == buy: return 1, f"entry inside {z['type']}"
            return -1, f"entry into opposing {z['type']}"
    return 0, ""

# ── Monte Carlo ──────────────────────────────────────────────
MC_VERSION = "fixed-outcome-shuffle-baseline-v2"
MC_SCOPE = ("Exploratory fixed-outcome shuffle of selected historical simulation returns; "
            "not a portfolio drawdown, independent holdout, calibrated probability, or future loss bound. "
            "Underlying simulator and selection limitations remain.")

def monte_carlo(rs, runs=1000, seed=7):
    """Empirical 95th nearest-rank of maximum drawdown from zero and loss streak.

    Permute the same observed simulated outcomes without replacement. This
    deliberately changes their order, not the sample, regime, sizing or costs.
    No inference of independent trades or future portfolio risk.
    """
    try:
        r = np.asarray(rs, dtype=float)
    except (TypeError, ValueError, OverflowError):
        return None
    if r.ndim != 1 or len(r) < 8 or not np.all(np.isfinite(r)) or type(runs) is not int or not 1<=runs<=10000:
        return None
    rng = np.random.default_rng(seed); dds, streaks = [], []
    for _ in range(runs):
        x = rng.permutation(r)
        # Include the initial zero-equity peak, particularly if the first
        # trade (or every trade) loses.
        eq = np.concatenate(([0.], np.cumsum(x)))
        dd = float(np.max(np.maximum.accumulate(eq)-eq))
        if not np.isfinite(dd):
            return None
        dds.append(dd)
        s = m = 0
        for v in x:
            s = s + 1 if v < 0 else 0; m = max(m, s)
        streaks.append(m)
    # Nearest-rank empirical percentile, not truncation of an interpolated
    # fractional count of consecutive losses.
    rank = (95*runs+99)//100-1
    return {"dd95_R": round(sorted(dds)[rank], 3), "streak95": sorted(streaks)[rank],
            "version": MC_VERSION, "scope": MC_SCOPE, "sample_n": len(r), "runs": runs, "seed": seed}

# ── SUPPLY & DEMAND ZONES ────────────────────────────────────
def supply_demand(c5, tfs=(15, 60), keep=3):
    """Classic supply/demand: a tight base (1-3 small candles) followed by a strong move away (>= 1.6x ATR).
    Demand = base before a rally (buyers stepped in), supply = base before a drop. A zone is dropped once a candle
    closes through it. Returns the nearest unbroken zones on each side of price, freshest first."""
    out = []
    if not c5: return out
    px = c5[-1]["close"]
    for tf in tfs:
        b = bars(c5, tf)
        if len(b) < 40: continue
        rng = [x["high"] - x["low"] for x in b]
        for i in range(15, len(b) - 3):
            a = float(np.mean(rng[i - 14:i]))
            if a <= 0: continue
            for n in (1, 2, 3):                         # base of n candles ending at i
                base = b[i - n + 1:i + 1]
                if any(x["high"] - x["low"] > 0.6 * a for x in base): continue
                move = b[i + 1:i + 3]
                up = max(x["high"] for x in move) - base[-1]["close"]; dn = base[-1]["close"] - min(x["low"] for x in move)
                if max(up, dn) < 1.6 * a: continue
                kind = "demand" if up > dn else "supply"
                if kind == "demand":
                    lo = min(x["low"] for x in base); hi = max(max(x["open"], x["close"]) for x in base)
                else:
                    hi = max(x["high"] for x in base); lo = min(min(x["open"], x["close"]) for x in base)
                if hi - lo < 0.05 * a: hi += 0.1 * a; lo -= 0.1 * a
                after = b[i + 3:]
                broken = any((x["close"] < lo) if kind == "demand" else (x["close"] > hi) for x in after)
                if broken: continue
                tests = sum(1 for x in after if (x["low"] <= hi) if kind == "demand") if kind == "demand" else sum(1 for x in after if x["high"] >= lo)
                out.append({"type": kind, "top": round(hi, 2), "bottom": round(lo, 2), "start": base[0]["time"], "tf": tf,
                            "strength": round(max(up, dn) / a, 1), "tests": int(tests), "fresh": tests == 0})
                break
    # keep the nearest few on the right side of price, preferring higher timeframe and fresher zones
    dem = sorted([z for z in out if z["type"] == "demand" and z["top"] <= px * 1.002], key=lambda z: (px - z["top"], -z["tf"]))
    sup = sorted([z for z in out if z["type"] == "supply" and z["bottom"] >= px * 0.998], key=lambda z: (z["bottom"] - px, -z["tf"]))
    def dedupe(zs):
        res = []
        for z in zs:
            if all(z["bottom"] > r["top"] or z["top"] < r["bottom"] for r in res): res.append(z)
            if len(res) >= keep: break
        return res
    return dedupe(dem) + dedupe(sup)

def key_zones(levels, c5, keep=4):
    """Merge nearby key levels (day/week highs-lows, round numbers, equal highs/lows, order blocks) into bands.
    A band where several levels agree is a stronger zone."""
    if not levels or not c5: return []
    a = atr(bars(c5, 60)) if len(c5) > 60 else atr(c5)
    lv = sorted((l for l in levels if l.get("price")), key=lambda l: l["price"])
    groups, cur = [], []
    for l in lv:
        if cur and l["price"] - cur[-1]["price"] > 0.35 * a: groups.append(cur); cur = []
        cur.append(l)
    if cur: groups.append(cur)
    px = c5[-1]["close"]
    zones = [{"type": "key", "top": round(max(l["price"] for l in g) + 0.08 * a, 2), "bottom": round(min(l["price"] for l in g) - 0.08 * a, 2),
              "count": len(g), "names": [l.get("name", "") for l in g][:4]} for g in groups if len(g) >= 2]
    zones.sort(key=lambda z: (-z["count"], abs((z["top"] + z["bottom"]) / 2 - px)))
    return sorted(zones[:keep], key=lambda z: -z["top"])
