"""Fill holes in the live minute feed for the trade tracker, from Dukascopy spot history."""
import asyncio, datetime as dt, time
from strong_policy import closed_minutes

RETRY_S = 180        # at most one history request per this many seconds
MAX_LOOKBACK = 10 * 86400
SETTLE_S = 30 * 60   # history must extend this far past a minute before we call it empty
_bars, _settled, _last_try = {}, set(), 0.0

def merged(minutes):
    if not _bars: return minutes
    out = dict(_bars)
    out.update({int(b["time"]): b for b in minutes or []})   # live candles win
    return [out[t] for t in sorted(out)]

def settled():
    return frozenset(_settled)

def _fetch(start, end):
    import dukascopy_python as D
    utc = dt.timezone.utc
    bars = D.fetch_candles("XAU-USD", 1, D.TimeUnit.MINUTE, D.OfferSide.BID,
                           dt.datetime.fromtimestamp(start, utc), dt.datetime.fromtimestamp(end, utc))
    return [{"time": int(b.timestamp.timestamp()), "open": float(b.open), "high": float(b.high),
             "low": float(b.low), "close": float(b.close)} for b in bars]

async def fill(missing, now, fetch=None):
    """Try to cover everything from `missing` to now. True if a request succeeded."""
    global _last_try
    if now - _last_try < RETRY_S or missing < now - MAX_LOOKBACK: return False
    _last_try = now
    start = int(missing) - 3600
    try:
        raw = await asyncio.wait_for(asyncio.to_thread(fetch or _fetch, start, int(now)), timeout=25)
    except Exception as exc:
        print("HAZWAY_GAP_FILL_ERROR", type(exc).__name__, flush=True); return False
    got = {b["time"]: b for b in closed_minutes(raw, now)}
    if not got: return False
    _bars.update(got)
    lo, hi = min(got), min(max(got), int(now) - SETTLE_S)
    _settled.update(t for t in range(lo, hi, 60) if t not in got)
    for t in [t for t in _bars if t < now - MAX_LOOKBACK]: del _bars[t]
    _settled.difference_update([t for t in _settled if t < now - MAX_LOOKBACK])
    return True
