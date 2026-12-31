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

TECHNICAL_VERSION="causal-technical-evidence-v2"

def bars(c, tf):
    """Complete exact M5 constituents only; never accept partial historic buckets."""
    from spot_evidence import closed_frame_snapshot
    c=closed_frame_snapshot(c,5)
    if tf==5:return c
    if type(tf) is not int or tf<5 or tf%5:return []
    groups={}
    for x in c:groups.setdefault(x["time"]//(tf*60)*(tf*60),[]).append(x)
    return [{"time":t,"open":xs[0]["open"],"high":max(x["high"] for x in xs),
             "low":min(x["low"] for x in xs),"close":xs[-1]["close"],"n":len(xs)}
            for t,xs in sorted(groups.items()) if [x["time"] for x in xs]==list(range(t,t+tf*60,300))]

def tail(rows,step):
    """Most recent observable contiguous segment. An older gap is not filled."""
    if not rows:return []
    start=len(rows)-1
    while start and rows[start]["time"]-rows[start-1]["time"]==step:start-=1
    return rows[start:]

def _native_or_derived(c,tf,history,cutoff):
    from spot_evidence import closed_frame_snapshot
    native=closed_frame_snapshot([x for x in (history or {}).get(tf,[]) if isinstance(x,dict) and x.get("complete") is True],tf,cutoff)
    expected=cutoff//(tf*60)*(tf*60)
    if len(native)>=30 and native[-1]["time"]+tf*60==expected:return native,"native OANDA"
    derived=bars(c,tf)
    if derived and derived[-1]["time"]+tf*60==expected:return derived,"complete M5-derived"
    return [],"unavailable"

def atr(b, n=14):
    tr = [b[i]["high"] - b[i]["low"] for i in range(max(0, len(b) - n), len(b))]
    return float(np.mean(tr)) if tr else 1.0

def swings(b, k=3, *, step=None, strict=False):
    hi,lo=[],[]
    for i in range(k,len(b)-k):
        near=b[i-k:i+k+1]
        if step is not None and any(y["time"]-x["time"]!=step for x,y in zip(near,near[1:])):continue
        if strict:
            if all(b[i]["high"]>b[j]["high"] for j in range(i-k,i+k+1) if j!=i):hi.append((i,b[i]["high"]))
            if all(b[i]["low"]<b[j]["low"] for j in range(i-k,i+k+1) if j!=i):lo.append((i,b[i]["low"]))
        else:
            if all(b[i]["high"]>=b[j]["high"] for j in range(i-k,i+k+1)):hi.append((i,b[i]["high"]))
            if all(b[i]["low"]<=b[j]["low"] for j in range(i-k,i+k+1)):lo.append((i,b[i]["low"]))
    return hi,lo

# ── STRUCTURE ────────────────────────────────────────────────
def structure_tf(b,tf=None):
    if len(b) < 30: return {"trend": "?", "event": "—"}
    hi, lo = swings(b,step=tf*60 if tf is not None else None,strict=tf is not None)
    if len(hi) < 2 or len(lo) < 2: return {"trend": "?" if tf is not None else "RANGE", "event": "—"}
    trend = "UP" if hi[-1][1] > hi[-2][1] and lo[-1][1] > lo[-2][1] else \
            "DOWN" if hi[-1][1] < hi[-2][1] and lo[-1][1] < lo[-2][1] else "RANGE"
    last_h, last_l, close = hi[-1][1], lo[-1][1], b[-1]["close"]
    event = "—"
    if close > last_h: event = "BOS ↑" if trend != "DOWN" else "CHoCH ↑"
    elif close < last_l: event = "BOS ↓" if trend != "UP" else "CHoCH ↓"
    if event.startswith("CHoCH"): trend = "UP" if "↑" in event else "DOWN"
    return {"trend": trend, "event": event, "swing_high": round(last_h, 2), "swing_low": round(last_l, 2)}

def structure(c5,history=None):
    c=bars(c5,5);cutoff=c[-1]["time"]+300 if c else 0
    out={}
    for label,tf in (("H4",240),("H1",60),("M15",15),("M5",5)):
        b,source=_native_or_derived(c,tf,history if tf>=60 else None,cutoff)
        v=structure_tf(b,tf)
        out[label]={**v,"source":source,"completed_through":b[-1]["time"]+tf*60 if b else None}
    ups=sum(v["trend"]=="UP" for v in out.values());downs=sum(v["trend"]=="DOWN" for v in out.values())
    available=sum(v["trend"]!="?" for v in out.values())
    bias="BULLISH" if ups>=3 else "BEARISH" if downs>=3 else "MIXED" if available else "UNAVAILABLE"
    return {"version":TECHNICAL_VERSION,"tfs":out,"bias":bias,"aligned":max(ups,downs),"available":available,
            "why":" · ".join(f"{k} {v['trend']}{' '+v['event'] if v['event']!='—' else ''}" for k,v in out.items())}

def structure_score(sig, st):
    if not st: return 0
    buy = sig["side"] == "BUY"; t = st["tfs"]
    h = [t[k]["trend"] for k in ("H4", "H1")]
    if all(x == ("UP" if buy else "DOWN") for x in h): return 1
    if all(x == ("DOWN" if buy else "UP") for x in h): return -1
    return 0

# ── LIQUIDITY ────────────────────────────────────────────────
def liquidity(c5):
    c=bars(c5,5);out={"version":TECHNICAL_VERSION,"levels":[],"sweeps":[]}
    if not c:return {**out,"bias":"NEUTRAL","why":"completed liquidity evidence unavailable"}
    cutoff=c[-1]["time"]+300;recent=tail(c,300);first=recent[0]["time"]
    # Every active level needs a provable path after it became known. Older
    # levels across a missing M5 interval are unknown, not silently kept live.
    candidates=[]
    for label,tf in (("M15",15),("H1",60)):
        b=bars(c,tf)[-160:]
        if len(b)<30:continue
        tol=.12*atr(b);hi,lo=swings(b,2,step=tf*60,strict=True)
        for arr,name,side in ((hi,"Equal highs","BUY-SIDE"),(lo,"Equal lows","SELL-SIDE")):
            arr=arr[-40:]
            for i in range(len(arr)):
                for j in range(i+1,len(arr)):
                    idx,p=arr[j];known=b[idx+2]["time"]+tf*60
                    if known<first or abs(arr[i][1]-p)>tol:continue
                    candidates.append({"name":f"{name} {label}","price":round((arr[i][1]+p)/2,2),"side":side,"known_at":known,"tolerance":tol})
    # Use the observed candle's UK date, never the wall clock during replay.
    today=dt.datetime.fromtimestamp(cutoff-1,UK).date()
    for name,a,z in (("Asia range",0,7),("London",7,12),("Overlap",12,16),("New York",16,21)):
        start=int(dt.datetime.combine(today,dt.time(a),UK).timestamp());end=int(dt.datetime.combine(today,dt.time(z),UK).timestamp())
        upto=min(end,cutoff)
        if upto-start<1800:continue
        xs=[x for x in c if start<=x["time"]<upto]
        if [x["time"] for x in xs]!=list(range(start,upto,300)):continue
        developing=upto<end
        for label,price,side in (("high",max(x["high"] for x in xs),"BUY-SIDE"),("low",min(x["low"] for x in xs),"SELL-SIDE")):
            candidates.append({"name":f"{name} {label}"+(" (developing)" if developing else ""), "price":round(price,2),"side":side,
                               "known_at":upto,"tolerance":0.,"developing":developing})
    # Bound work and deduplicate actual matching levels; current session extremes
    # remain visible but cannot be swept before they are fixed.
    chosen=[];seen=set()
    for x in sorted(candidates,key=lambda x:x["known_at"],reverse=True):
        key=(x["side"],round(x["price"]*2),bool(x.get("developing")))
        if key in seen:continue
        seen.add(key);chosen.append(x)
        if len(chosen)>=100:break
    for l in chosen:
        if l.get("developing"):
            out["levels"].append(l);continue
        if l["known_at"]<first:continue
        used=False
        for x in recent:
            if x["time"]<l["known_at"]:continue
            buy=l["side"]=="BUY-SIDE";p=l["price"];tol=l["tolerance"]
            crossed=x["high"]>p+tol if buy else x["low"]<p-tol
            if not crossed:continue
            used=True
            swept=x["close"]<p if buy else x["close"]>p
            if swept and x["time"]>=cutoff-3600:
                out["sweeps"].append({"level":l["name"],"price":p,"dir":"BEARISH" if buy else "BULLISH","time":x["time"],"known_at":l["known_at"]})
            break
        if not used:out["levels"].append(l)
    out["levels"].sort(key=lambda l:l["price"]);out["sweeps"].sort(key=lambda x:x["time"])
    px=c[-1]["close"];lv=[l for l in out["levels"] if not l.get("developing")]
    above=[l for l in lv if l["price"]>px];below=[l for l in lv if l["price"]<=px]
    out["nearest_above"]=above[0] if above else None;out["nearest_below"]=below[-1] if below else None
    sw=out["sweeps"][-1] if out["sweeps"] else None
    dirs={x["dir"] for x in out["sweeps"] if sw and x["time"]==sw["time"]}
    out["bias"]=sw["dir"] if sw and len(dirs)==1 else "NEUTRAL"
    out["why"]=(f"{sw['level']} {sw['price']} swept → {sw['dir'].lower()}" if sw and len(dirs)==1 else "mixed simultaneous sweeps" if sw else "no verified fresh sweep") + \
        f" · liquidity above {above[0]['price'] if above else '—'}, below {below[-1]['price'] if below else '—'}"
    return out

def liquidity_score(sig, lq):
    if not lq or lq["bias"] == "NEUTRAL": return 0
    return 1 if (lq["bias"] == "BULLISH") == (sig["side"] == "BUY") else -1

# ── SMC: fair value gaps + order blocks ──────────────────────
def smc(c5):
    c=bars(c5,5);recent=tail(c,300);zones=[]
    if not recent:return {"version":TECHNICAL_VERSION,"zones":[],"inside":[],"why":"completed zone evidence unavailable"}
    first=recent[0]["time"]
    for label,tf in (("M15",15),("H1",60)):
        b=bars(c,tf)[-200:];step=tf*60
        if len(b)<20:continue
        a=atr(b)
        for i in range(2,len(b)):
            x0,x1,x2=b[i-2:i+1];known=x2["time"]+step
            if known<first or x2["time"]-x1["time"]!=step or x1["time"]-x0["time"]!=step:continue
            if x2["low"]>x0["high"] and x2["low"]-x0["high"]>.15*a:
                zones.append({"type":f"Bull FVG {label}","top":x2["low"],"bot":x0["high"],"dir":"BULL","known_at":known})
            if x2["high"]<x0["low"] and x0["low"]-x2["high"]>.15*a:
                zones.append({"type":f"Bear FVG {label}","top":x0["low"],"bot":x2["high"],"dir":"BEAR","known_at":known})
            if abs(x2["close"]-x2["open"])>1.5*a:
                if x2["close"]>x2["open"] and x1["close"]<x1["open"]:
                    zones.append({"type":f"Bull OB {label}","top":x1["high"],"bot":x1["low"],"dir":"BULL","known_at":known})
                if x2["close"]<x2["open"] and x1["close"]>x1["open"]:
                    zones.append({"type":f"Bear OB {label}","top":x1["high"],"bot":x1["low"],"dir":"BEAR","known_at":known})
    live=[]
    # Every subsequent known M5 included, even within an unfinished H1/M15.
    # Unknown missing intervals suppress prior zones rather than fake survival.
    for z in zones:
        after=[x for x in recent if x["time"]>=z["known_at"]]
        if (z["dir"]=="BULL" and all(x["low"]>z["bot"] for x in after)) or (z["dir"]=="BEAR" and all(x["high"]<z["top"] for x in after)):
            live.append({k:round(v,2) if isinstance(v,float) else v for k,v in z.items()})
    px=c[-1]["close"];live.sort(key=lambda z:abs((z["top"]+z["bot"])/2-px))
    inside=[z for z in live if z["bot"]<=px<=z["top"]]
    return {"version":TECHNICAL_VERSION,"zones":live[:8],"inside":inside[:2],
            "why":f"price inside {inside[0]['type']} {inside[0]['bot']}–{inside[0]['top']}" if inside else
             f"{len(live)} verified live zones · nearest {live[0]['type']} {live[0]['bot']}–{live[0]['top']}" if live else "no verified live FVG / OB zones"}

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
    out=[];c=bars(c5,5);recent=tail(c,300)
    if not recent:return out
    px=c[-1]["close"];first=recent[0]["time"]
    for tf in tfs:
        b=bars(c,tf);step=tf*60
        if len(b) < 40: continue
        rng = [x["high"] - x["low"] for x in b]
        for i in range(15,len(b)-2):
            neighborhood=b[i-14:i+3]
            if any(y["time"]-x["time"]!=step for x,y in zip(neighborhood,neighborhood[1:])):continue
            known=b[i+2]["time"]+step
            if known<first:continue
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
                after=[x for x in recent if x["time"]>=known]
                broken=any(x["close"]<lo if kind=="demand" else x["close"]>hi for x in after)
                if broken:continue
                # Count actual touching timeframe buckets, including current
                # bucket only from already completed M5 evidence.
                tests=len({x["time"]//step for x in after if x["low"]<=hi and x["high"]>=lo})
                out.append({"type":kind,"top":round(hi,2),"bottom":round(lo,2),"start":base[0]["time"],"known_at":known,"tf":tf,
                            "strength":round(max(up,dn)/a,1),"tests":tests,"fresh":tests==0,"evidence_version":TECHNICAL_VERSION})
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
    if not levels or not c5:return []
    c5=bars(c5,5)
    basis=bars(c5,60) if len(c5)>60 else c5
    if not basis:return []
    a=atr(basis)
    if a<=0:return []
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
