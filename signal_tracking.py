"""Conservative, versioned paper-call price tracking; not broker fills."""
import datetime as dt
from strong_policy import closed_minutes
VERSION="post-publication-minute-v1"
# Owner rule: once a call is 80 pips (8.00 on XAUUSD) in profit, its stop moves to entry.
BE_TRIGGER=8.0
# Only minutes from deployment onward can arm the rule, so nothing is closed retroactively.
BE_ACTIVE_FROM=1797533400
import json as _json, os as _os

def be80_on():
    """The 80-pip rule is off by default: the tested plans don't use it. Set HAZWAY_BE80=1 to restore it."""
    return _os.getenv("HAZWAY_BE80","0")=="1"

def _plan(signal):
    try: return (_json.loads(signal.get("raw") or "{}").get("paper_v2")) or {}
    except (ValueError, TypeError, AttributeError): return {}

def _eod(signal):
    if _plan(signal).get("exit")!="eod": return None
    from paper_v2 import eod_for
    try:
        t0=dt.datetime.fromisoformat(signal["received"])
        if t0.tzinfo is None: t0=t0.replace(tzinfo=dt.timezone.utc)
        return eod_for(int(t0.timestamp())//60*60+60)
    except (KeyError, ValueError, TypeError): return None

def evaluate(signal, minutes, now, settled=frozenset()):
    """Return one transition or an explicit unresolved reason. No pre-call extrema.

    Minutes while gold is closed are skipped. `settled` holds minutes the history
    provider has confirmed contain no candle (holidays, tickless minutes)."""
    from agents import trading_bar
    received=dt.datetime.fromisoformat(signal["received"])
    if received.tzinfo is None: received=received.replace(tzinfo=dt.timezone.utc)
    t0=received.timestamp()
    first=(int(t0)//60+1)*60
    old=signal["status"]
    verified=signal.get("tracking_version")==VERSION
    if old=="TP1" and not verified:
        return {"state":"legacy_tp1_unverified"}
    by={b["time"]:b for b in closed_minutes(minutes,now)}
    if not by: return {"state":"waiting_for_spot"}
    last=max(by)
    if last<first: return {"state":"waiting_for_closed_minute"}
    buy=signal["side"]=="BUY"
    stop=signal["entry"] if old=="TP1" else signal["sl"]
    def touched(b):
        return (b["low"]<=stop or b["high"]>=signal["tp1"]) if buy else (b["high"]>=stop or b["low"]<=signal["tp1"])
    start=first
    armed=signal.get("be80_bar")
    if verified and signal.get("upd_bar") is not None:
        start=max(first,int(signal["upd_bar"])+60)
    else:
        initial=by.get(first-60)
        if initial is None:
            if trading_bar(first-60) and first-60 not in settled: return {"state":"missing_publication_minute","missing_minute":first-60}
        elif touched(initial): return {"state":"ambiguous_publication_minute"}
    for ts in range(start,last+1,60):
        if not trading_bar(ts): continue
        b=by.get(ts)
        if b is None:
            if ts in settled: continue
            return {"state":"data_gap","missing_minute":ts}
        hit_sl=b["low"]<=stop if buy else b["high"]>=stop
        hit_tp1=b["high"]>=signal["tp1"] if buy else b["low"]<=signal["tp1"]
        hit_tp2=b["high"]>=signal["tp2"] if buy else b["low"]<=signal["tp2"]
        if old=="OPEN" and armed is not None and ts>armed and (b["low"]<=signal["entry"] if buy else b["high"]>=signal["entry"]):
            return {"state":"modelled_transition","status":"BE0","bar":ts,"be80_bar":armed}
        if hit_sl: new="BE" if old=="TP1" else "SL"
        elif hit_tp2: new="TP2"
        elif hit_tp1 and old=="OPEN": new="TP1"
        else:
            # Armed on this minute, enforced from the next: order inside a candle is unknown.
            eod=_eod(signal)
            if eod and old=="OPEN" and ts+60>=eod:
                risk=abs(signal["entry"]-signal["sl"])
                r=(b["close"]-signal["entry"])/risk*(1 if buy else -1)
                return {"state":"modelled_transition","status":"EOD","bar":ts,"r_out":round(r,4)}
            gain=b["high"]-signal["entry"] if buy else signal["entry"]-b["low"]
            if be80_on() and old=="OPEN" and armed is None and ts>=BE_ACTIVE_FROM and round(gain,6)>=BE_TRIGGER: armed=ts
            continue
        return {"state":"modelled_transition","status":new,"bar":ts}
    return {"state":"monitoring","last_closed_minute":last,"be80_bar":armed}

def summary(con):
    rows=[dict(r) for r in con.execute("SELECT id,status,tracking_version,tracking_state FROM signals ORDER BY id DESC LIMIT 200")]
    verified=[r for r in rows if r["tracking_version"]==VERSION]
    resolved=[r for r in verified if r["status"] in ("SL","BE","BE0","TP2","EOD")]
    return {"version":VERSION,"scope":"Paper price-level outcomes only; assumed entry, stop-first OHLC ordering; not broker execution. Older results are not re-certified.",
            "recent_verified_closed":len(resolved),"recent_legacy_closed":sum(r["status"] in ("SL","BE","BE0","TP2") and r["tracking_version"]!=VERSION for r in rows),
            "recent_verified_tp2":sum(r["status"]=="TP2" for r in resolved),
            "open_review":[r for r in rows if r["status"] in ("OPEN","TP1")]}
