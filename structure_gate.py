"""Mandatory point-in-time execution/structure guard for PAPER publication.

No generic votes, Quant floor or after-the-fact candles. A strategy still has to
reproduce its own detector, then this policy checks directional context and
the final, structurally sized order geometry. Held candidates remain research.
"""
import math
from execution_plan import aggregate, swings
from strong_policy import closed_minutes, confirmed_at
import timeframe_review as mtf

VERSION = "structure-gate-v2-range-entry"
LOOKBACK = {5: 60, 15: 48, 60: 48, 240: 30}
REVERSALS = ("rsi", "reversion", "sweep", "rejection", "bounce", "sdp")

def config():
    return {"version": VERSION, "mode": "mandatory paper pre-publication",
            "continuation": "4H or 1H aligned; neither opposed; 15M not opposed; directional 5M confirmation",
            "reversal": "1H not opposed; 15M not opposed; 4H opposition requires aligned 1H and 15M; directional 5M confirmation",
            "room": "Unbroken 5M pivots inside 1R, and 15M/1H/4H pivots before TP1 or TP2, hold the setup",
            "liquidity": "Recent opposing confirmed pivot sweep must be reclaimed",
            "entry_range": "Closed setup follow-through; compact sideways range requires decisive breakout, retest or directional edge rejection",
            "missing_evidence": "hold", "council_score": "advisory only"}

def is_reversal(sig):
    name = str(sig.get("strat") or sig.get("setup") or "").lower()
    return any(x in name for x in REVERSALS)

def directional_checks(sig, context):
    """Pure policy over frozen context, also used for historical audit."""
    side = sig["side"]
    checks = []
    def add(name, ok, detail):
        checks.append({"name": name, "passed": bool(ok), "detail": detail})
    keys = mtf.KEYS
    if side not in ("BUY", "SELL") or not context or not context.get("complete"):
        add("complete market structure", False, "Missing completed 4H/1H/15M/5M evidence")
        return checks
    try:
        four, one, fifteen, five = [context[k]["direction"] for k in keys]
        if any(x not in ("BUY", "SELL", "NEUTRAL") for x in (four,one,fifteen,five)):
            raise ValueError("unavailable direction")
    except (KeyError, TypeError, ValueError):
        add("complete market structure", False, "Malformed or unavailable timeframe direction")
        return checks
    opp = "SELL" if side == "BUY" else "BUY"
    add("5M entry confirmation", five == side, "5M " + five + "; requires closed directional follow-through")
    add("1H structure", one != opp, "1H " + one)
    add("15M setup", fifteen != opp, "15M " + fifteen)
    if is_reversal(sig):
        # A mean-reversion strategy need not follow every higher timeframe,
        # but a counter-4H reversal requires real directional structure first.
        ok = (one == side and fifteen == side) if four == opp else (one == side or fifteen == side)
        add("reversal context", ok, "counter-trend reversal needs aligned 1H and 15M; otherwise at least one must align")
    else:
        add("trend context", four != opp and (four == side or one == side), "4H " + four + " / 1H " + one)
    return checks

def source_bars(minutes, history, cutoff):
    closed = closed_minutes(minutes, cutoff)
    rows = {tf: aggregate(closed, tf, cutoff) for tf in (5,15)}
    for tf in (60,240):
        native = mtf.native_closed(history,tf,cutoff)
        minimum = 50 if tf == 240 else 12
        rows[tf] = native if mtf.usable(native,tf,cutoff,minimum) else aggregate(closed,tf,cutoff)
    return rows

def active_pivots(rows, tf, side):
    """A strict confirmed fractal is no longer an obstacle after a close through it."""
    rows = rows[-LOOKBACK[tf]:]
    sign = 1 if side == "BUY" else -1
    kind = "swing high" if sign == 1 else "swing low"
    indexes = {x["time"]:i for i,x in enumerate(rows)}
    out = []
    for p in swings(rows, tf):
        if p["kind"] != kind: continue
        i = indexes[p["time"]]
        window = rows[i-2:i+3]
        if len(window) != 5 or any(b["time"]-a["time"] != tf*60 for a,b in zip(window,window[1:])):
            continue
        if any(sign*(b["close"]-p["price"])>0 for b in rows[i+3:]):
            continue
        out.append({**p,"confirmed_at":rows[i+2]["time"]+tf*60})
    return out

def opposing_sweeps(rows, tf, side):
    """Only sweeps of pivots already confirmed before the sweep bar, no lookahead."""
    if len(rows)<8: return []
    sign = 1 if side == "BUY" else -1
    key = "high" if sign == 1 else "low"
    out = []
    for i in range(max(5,len(rows)-3),len(rows)):
        b = rows[i]
        for p in active_pivots(rows[:i],tf,side):
            price = p["price"]
            if sign*(b[key]-price)>0 and sign*(b["close"]-price)<0:
                if not any(sign*(r["close"]-price)>0 for r in rows[i+1:]):
                    out.append({"tf":tf,"price":price,"time":b["time"],"pivot_confirmed_at":p["confirmed_at"]})
    return out

def entry_range(sig, bars):
    """Frozen setup-timeframe confirmation; distinguish range edges from the middle."""
    from statistics import median
    tf=int(sig["tf"]); step=tf*60; sign=1 if sig["side"]=="BUY" else -1
    seq=bars[-15:]
    if len(seq)<15 or any(b["time"]-a["time"]!=step for a,b in zip(seq,seq[1:])):
        return {"passed":False,"reason":"missing consecutive setup candles"}
    b,prev=seq[-1],seq[-2]
    prior=seq[-13:-1]
    scale=median(max(x["high"]-x["low"],abs(x["high"]-a["close"]),abs(x["low"]-a["close"])) for a,x in zip(seq[-14:-2],prior))
    if scale<=0: return {"passed":False,"reason":"flat reference candles"}
    hi=max(x["high"] for x in prior); lo=min(x["low"] for x in prior)
    width=hi-lo
    travel=sum(abs(x["close"]-a["close"]) for a,x in zip(prior,prior[1:]))
    efficiency=abs(prior[-1]["close"]-prior[0]["close"])/travel if travel else 0
    compact=width<=3.5*scale and efficiency<=.30
    close_position=(b["close"]-b["low"])/(b["high"]-b["low"]) if b["high"]>b["low"] else .5
    strength=close_position if sign==1 else 1-close_position
    edge=hi if sign==1 else lo
    opposite=lo if sign==1 else hi
    follow=sign*(b["close"]-prev["close"])>0 and sign*(b["close"]-b["open"])>0
    decisive=follow and strength>=.60 and sign*(b["close"]-edge)>=.10*scale
    # Retest uses a range frozen BEFORE the previous breakout candle.
    older=seq[-14:-2]
    old_edge=max(x["high"] for x in older) if sign==1 else min(x["low"] for x in older)
    touched=(b["low"]<=old_edge+.15*scale if sign==1 else b["high"]>=old_edge-.15*scale)
    retest=sign*(prev["close"]-old_edge)>=.10*scale and touched and follow and strength>=.60 and sign*(b["close"]-old_edge)>0
    extreme=b["low"] if sign==1 else b["high"]
    edge_rejection=is_reversal(sig) and follow and strength>=.60 and sign*(extreme-opposite)<=.15*scale and sign*(b["close"]-opposite)>=.15*scale
    # Outside consolidation a directional follow-through is sufficient; do not impose a universal body/ATR score.
    passed=follow and (not compact or decisive or retest or edge_rejection)
    reason=("directional follow-through absent" if not follow else "inside compact range without confirmed breakout, retest or edge rejection" if not passed else "confirmed breakout" if decisive else "confirmed retest" if retest else "directional edge rejection" if edge_rejection else "directional follow-through outside compact range")
    return {"passed":passed,"reason":reason,"compact":compact,"range_high":hi,"range_low":lo,
            "efficiency":round(efficiency,4),"range_to_median_tr":round(width/scale,4),"close_strength":round(strength,4),
            "breakout":decisive,"retest":retest,"edge_rejection":edge_rejection}

def evaluate(sig, minutes, history, quote=None, *, context=None):
    cutoff = confirmed_at(sig)
    # context is passed only by deterministic offline callers/tests. Runtime
    # computes it from its own frozen same-provider candle snapshot below.
    ctx = mtf.review(sig, minutes, history) if context is None else context
    checks = directional_checks(sig, ctx)
    def add(name, ok, detail):
        checks.append({"name":name,"passed":bool(ok),"detail":detail})
    proof={"version":VERSION,"mode":"mandatory paper pre-publication","confirmed_at":cutoff,
           "strategy_family":"reversal" if is_reversal(sig) else "continuation",
           "context":ctx,"checks":checks}
    def finish():
        proof["failed"]=[x["name"] for x in checks if not x["passed"]]
        proof["state"]="passed" if not proof["failed"] else "held"
        proof["reason"]="; ".join(proof["failed"]) if proof["failed"] else "Confirmed structure, entry and target room"
        return proof
    if ctx.get("cutoff") != cutoff:
        add("point-in-time context",False,"Timeframe context does not match signal confirmation")
        return finish()
    try:
        side=sig["side"]; sign=1 if side=="BUY" else -1
        entry,sl,t1,t2=(float(sig[k]) for k in ("entry","sl","tp1","tp2"))
        risk=sign*(entry-sl)
        if side not in ("BUY","SELL") or not all(math.isfinite(v) and v>0 for v in (entry,sl,t1,t2)) or risk<=0 or not 0<sign*(t1-entry)<sign*(t2-entry):
            raise ValueError("geometry")
        rows=source_bars(minutes,history,cutoff)
        # Ensure 5M/15M input candles genuinely exist even if a caller supplied
        # a context. Native higher TF freshness is established in review().
        if not all(mtf.usable(rows[tf],tf,cutoff,n) for tf,n in ((5,15),(15,4),(60,12),(240,50))):
            add("complete structural price history",False,"Insufficient fresh approved candle history")
            return finish()
        tf=int(sig["tf"])
        bars=aggregate(closed_minutes(minutes,cutoff),tf,cutoff)
        if not bars or bars[-1]["time"]+tf*60!=cutoff:
            add("confirmed setup candle",False,"Missing setup candle")
            return finish()
        candle=bars[-1]
        add("confirmed setup candle",sign*(candle["close"]-candle["open"])>0,
            "Final completed setup timeframe candle must close in entry direction")
        entry_check=entry_range(sig,bars)
        proof["entry_range"]=entry_check
        add("entry follow-through and consolidation",entry_check["passed"],entry_check["reason"])
        levels=[]
        for f,bs in rows.items(): levels.extend(active_pivots(bs,f,side))
        # Evaluate final revised stop/TPs, with a conservative execution buffer.
        # Small 5M pivots beyond 1R are diagnostic only, not a blanket veto.
        buffer=max(.25,float((sig.get("quality_policy") or {}).get("buffer",.25)))
        ahead=sorted([p for p in levels if sign*(p["price"]-entry)>0],key=lambda p:(sign*(p["price"]-entry),-p["tf"]))
        for p in ahead: p["distance_R"]=round(sign*(p["price"]-entry)/risk,4)
        blockers1=[p for p in ahead if (p["tf"]==5 and sign*(p["price"]-entry)<=risk+buffer)
                   or (p["tf"]>=15 and sign*(p["price"]-t1)<=buffer)]
        blockers2=[p for p in ahead if p["tf"]>=15 and sign*(p["price"]-t2)<=buffer]
        proof.update(geometry={"entry":entry,"sl":sl,"tp1":t1,"tp2":t2,"risk_pips":round(risk/.1,2)},
                     nearest_opposition=ahead[:5],tp1_obstacles=blockers1[:5],tp2_obstacles=blockers2[:5])
        add("room to TP1",not blockers1,"Unbroken opposing swing before/near TP1 or 5M within 1R" if blockers1 else "No tested active pivot obstruction")
        add("room to TP2",not blockers2,"Unbroken higher-timeframe swing before/near TP2" if blockers2 else "No tested higher-timeframe pivot obstruction")
        sweeps=opposing_sweeps(rows[5],5,side)+opposing_sweeps(rows[15],15,side)
        proof["opposing_sweeps"]=sweeps[:10]
        add("liquidity sweep",not sweeps,"Recent opposing pivot sweep not reclaimed" if sweeps else "No tested unreclaimed opposing pivot sweep")
    except (KeyError,TypeError,ValueError,OverflowError,ZeroDivisionError) as exc:
        add("valid structural evidence",False,type(exc).__name__+": "+str(exc))
    return finish()
