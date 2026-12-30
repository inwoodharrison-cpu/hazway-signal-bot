"""Fill live tracker holes with same-provider native OANDA MID history."""
import asyncio
import math
from strong_policy import closed_minutes

RETRY_S = 180
MAX_LOOKBACK = 10 * 86400
SETTLE_S = 30 * 60
BASIS = "oanda_native_mid"
_bars, _settled, _conflicts, _seen, _last_try = {}, set(), set(), set(), 0.0


def _inspect(rows, cutoff):
    """Keep evidence of row presence, even if incomplete/invalid/conflicting.

    A dropped invalid row is not evidence the provider returned no candle.
    Exact identical duplicates are harmless; conflicting valid completed
    observations quarantine the minute rather than selecting the last value.
    """
    got, mentioned, conflicts = {}, set(), set()
    for r in rows or []:
        try:
            t = r["time"]
            if isinstance(t,bool): continue
            raw = float(t)
            if not math.isfinite(raw) or raw % 60 or raw+60>cutoff: continue
            t=int(raw); mentioned.add(t)
        except (KeyError,TypeError,ValueError,OverflowError):
            continue
        valid=closed_minutes([r],cutoff)
        if not valid: continue
        b=valid[0]
        if t in got and got[t]!=b: conflicts.add(t)
        got[t]=b
    for t in conflicts: got.pop(t,None)
    return got,mentioned,conflicts


def _quarantine(conflicts):
    _conflicts.update(conflicts)
    _settled.difference_update(conflicts)
    for t in conflicts: _bars.pop(t,None)


def _prune(now):
    for t in [t for t in _bars if t<now-MAX_LOOKBACK]:del _bars[t]
    for bucket in (_settled,_conflicts,_seen):
        bucket.difference_update(t for t in list(bucket) if t<now-MAX_LOOKBACK)


def merged(minutes, now=None):
    """Merge canonical live MID with repaired MID; conflicts remain gaps."""
    live,present,conflicts=_inspect(minutes,float("inf") if now is None else now)
    _seen.update(present)
    _settled.difference_update(present)
    conflicts.update(t for t,b in live.items() if t in _bars and _bars[t]!=b)
    _quarantine(conflicts)
    if now is not None:_prune(now)
    out={**_bars,**live}
    for t in _conflicts: out.pop(t,None)
    return [out[t] for t in sorted(out)]


def settled():
    return frozenset(_settled-_conflicts-_seen-set(_bars))


def _fetch(start,end):
    import oanda_data as OD
    # Preserve the existing request/pagination count. Use raw MID so an
    # invalid/incomplete returned minute cannot be lost by OHLC filtering.
    out=[]
    for c in OD.raw("XAU_USD","M1",start,end,price="M"):
        t=float(c["time"])
        m=c.get("mid")
        if not isinstance(m,dict):m={}
        out.append({"time":t,"open":m.get("o"),"high":m.get("h"),"low":m.get("l"),"close":m.get("c"),
                    "complete":c.get("complete") is True})
    return out


async def fill(missing,now,fetch=None):
    """One existing bounded history request; no inferred absent conflict."""
    global _last_try
    if now-_last_try<RETRY_S or missing<now-MAX_LOOKBACK:return False
    _last_try=now
    start=int(missing)-3600
    try:
        raw=await asyncio.wait_for(asyncio.to_thread(fetch or _fetch,start,int(now)),timeout=25)
    except Exception as exc:
        print("HAZWAY_GAP_FILL_ERROR",type(exc).__name__,flush=True);return False
    got,present,conflicts=_inspect(raw,now)
    got={t:b for t,b in got.items() if start<=t<now}
    present={t for t in present if start<=t<now}
    conflicts={t for t in conflicts if start<=t<now}
    conflicts.update(t for t,b in got.items() if t in _bars and _bars[t]!=b)
    _seen.update(present)
    _settled.difference_update(present)
    _quarantine(conflicts)
    got={t:b for t,b in got.items() if t not in _conflicts}
    _bars.update(got)
    if got:
        lo,hi=min(got),min(max(got),int(now)-SETTLE_S)
        _settled.update(t for t in range(lo,hi,60) if t not in _seen and t not in _bars and t not in _conflicts)
    _prune(now)
    return bool(got or present or conflicts)
