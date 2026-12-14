"""Conservative, versioned paper-call price tracking; not broker fills."""
import datetime as dt
from strong_policy import closed_minutes
VERSION="post-publication-minute-v1"

def evaluate(signal, minutes, now):
    """Return one transition or an explicit unresolved reason. No pre-call extrema."""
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
    if verified and signal.get("upd_bar") is not None:
        start=max(first,int(signal["upd_bar"])+60)
    else:
        initial=by.get(first-60)
        if initial is None: return {"state":"missing_publication_minute"}
        if touched(initial): return {"state":"ambiguous_publication_minute"}
    for ts in range(start,last+1,60):
        b=by.get(ts)
        if b is None: return {"state":"data_gap","missing_minute":ts}
        hit_sl=b["low"]<=stop if buy else b["high"]>=stop
        hit_tp1=b["high"]>=signal["tp1"] if buy else b["low"]<=signal["tp1"]
        hit_tp2=b["high"]>=signal["tp2"] if buy else b["low"]<=signal["tp2"]
        if hit_sl: new="BE" if old=="TP1" else "SL"
        elif hit_tp2: new="TP2"
        elif hit_tp1 and old=="OPEN": new="TP1"
        else: continue
        return {"state":"modelled_transition","status":new,"bar":ts}
    return {"state":"monitoring","last_closed_minute":last}

def summary(con):
    rows=[dict(r) for r in con.execute("SELECT id,status,tracking_version,tracking_state FROM signals ORDER BY id DESC LIMIT 200")]
    verified=[r for r in rows if r["tracking_version"]==VERSION]
    resolved=[r for r in verified if r["status"] in ("SL","BE","TP2")]
    return {"version":VERSION,"scope":"Paper price-level outcomes only; assumed entry, stop-first OHLC ordering; not broker execution. Older results are not re-certified.",
            "recent_verified_closed":len(resolved),"recent_legacy_closed":sum(r["status"] in ("SL","BE","TP2") and r["tracking_version"]!=VERSION for r in rows),
            "recent_verified_tp2":sum(r["status"]=="TP2" for r in resolved),
            "open_review":[r for r in rows if r["status"] in ("OPEN","TP1")]}
