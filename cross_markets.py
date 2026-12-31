"""Dollar index (DXY), silver and gold quote activity on every 5-minute candle.

The Hazway SDP V4/V7 indicator scores each setup on three things the bot's price feed does not carry:
the dollar index trend, the silver trend and whether volume is above average. This module fetches them
from OANDA (the same source as the live feed; the dollar index is computed from its six pairs) and
attaches them to the candles the strategies read:

    xag  silver 5-minute close          dxy  dollar index 5-minute close        vol  gold 5-minute broker quote activity

Rules that keep it honest:
  * Values are matched on the 5-minute bar start, never from a bar that has not closed yet.
  * If a value is missing for a bar the key is still present, set to NaN. Strategies that need it then fail
    closed (no signal) instead of quietly trading looser rules.
  * A failed or slow download never blocks scanning; the cache keeps serving what it has.
"""
import datetime as dt
import logging
import math
import threading
import time

SYMBOLS = {"vol": "XAU_USD", "xag": "XAG_USD", "dxy": "six dollar pairs"}
REFRESH_S = 300          # one successful fetch per newly closed five-minute candle
SETTLE_S = 6             # give the provider time to mark the previous candle complete
HISTORY_DAYS = 4         # enough 5-minute bars to warm up a 20-bar average with room to spare
FILL_BARS = 3            # a gap of up to three bars (15 minutes) reuses the last known value

STATE = {"at": 0.0, "ok": False, "err": None, "bars": {}, "attempt": 0.0}
_LOCK = threading.Lock()


def fetch(now=None, days=HISTORY_DAYS):
    """Download the three series. Returns {key: {bar_start: (close, volume)}} (blocking network call)."""
    import oanda_data as OD
    from intermarket import DXY_PAIRS, dxy_value
    now = time.time() if now is None else now
    start = now - days * 86400
    def series(pair):
        # A forming snapshot must never be cached under a timestamp which
        # will later be treated as confirmed. Trust the provider flag AND
        # the frozen decision clock; don't ask for future candles.
        return {c["time"]: (c["close"], c["volume"])
                for c in OD.candles(pair, 5, start, now, price="B")
                if c.get("complete") is True and c["time"] % REFRESH_S == 0
                and c["time"] + REFRESH_S <= now
                and math.isfinite(c["close"]) and c["close"] > 0
                and math.isfinite(c["volume"]) and c["volume"] >= 0
                and (pair!="XAU_USD" or c["volume"]>0)}
    out = {"vol": series("XAU_USD"), "xag": series("XAG_USD")}
    legs = {p: series(p) for p in DXY_PAIRS}
    dxy = {}
    for t in sorted(set.intersection(*(set(v) for v in legs.values()))):
        v = dxy_value({p: legs[p][t][0] for p in DXY_PAIRS})
        if v is not None: dxy[t] = (v, 0.0)
    out["dxy"] = dxy
    return out


def refresh(now=None, force=False, fetcher=fetch):
    """Update the cache if it is older than REFRESH_S. Safe to call from a worker thread."""
    now = time.time() if now is None else now
    # Align refreshes with actual M5 closes instead of arbitrary wall-clock
    # intervals. At most one successful fetch per settled M5 boundary, with
    # the same 30-second retry throttle after failures.
    boundary = int((now - SETTLE_S) // REFRESH_S)
    if not force and STATE["ok"] and int((STATE["at"] - SETTLE_S) // REFRESH_S) == boundary:
        return True
    if not _LOCK.acquire(blocking=False):      # another refresh is already running
        return STATE["ok"]
    try:
        if not force and (STATE["ok"] and int((STATE["at"] - SETTLE_S) // REFRESH_S) == boundary
                          or now - STATE["attempt"] < 30):
            return STATE["ok"]
        STATE["attempt"] = now
        bars = fetcher(now)
        if not all(bars.get(k) for k in SYMBOLS):
            raise RuntimeError("a cross-market series came back empty")
        STATE.update(at=now, ok=True, err=None, bars=bars)
    except Exception as exc:
        STATE.update(ok=False, err=type(exc).__name__)
    finally:
        _LOCK.release()
    return STATE["ok"]


def _lookup(series, t):
    """Value for bar start t, reusing the latest earlier bar for a short gap."""
    for k in range(FILL_BARS + 1):
        v = series.get(t - 300 * k)
        if v is not None:
            return v
    return None


def enrich(c, bars=None):
    """Copy of the 5-minute candles with xag, dxy and vol on each (NaN where unknown). Never raises."""
    bars = STATE["bars"] if bars is None else bars
    out = []
    for x in c or []:
        y = dict(x)
        t = int(x["time"])
        for key in SYMBOLS:
            source = bars.get(key) or {}
            # Prior observed prices may bridge the existing short context
            # gap, but each volume count belongs to its exact candle only.
            v = source.get(t) if key == "vol" else _lookup(source, t)
            if v is None:
                y[key] = math.nan
            else:
                y[key] = v[1] if key == "vol" else v[0]
        out.append(y)
    return out


def coverage(c):
    """Share of the last 100 candles that carry all three values (None when the keys are absent)."""
    if not c or "dxy" not in c[-1]:
        return None
    tail = c[-100:]
    ok = sum(1 for x in tail if all(not math.isnan(x.get(k, math.nan)) for k in SYMBOLS))
    return round(ok / len(tail), 3)


def read(c, side=None):
    """Plain-English state of the three markets at the last closed candle, for scores and messages.

    Uses the bar before the last for DXY and silver, exactly as the indicator does (close[1] against its
    20-bar EMA), and the last bar's volume against its 20-bar average."""
    if not c or "dxy" not in c[-1] or len(c) < 25:
        return None
    def ema(vals, n=20):
        k, e = 2 / (n + 1), None
        for v in vals:
            if not math.isnan(v):
                e = v if e is None else e + k * (v - e)
        return e
    dx, ag = [x["dxy"] for x in c[-80:-1]], [x["xag"] for x in c[-80:-1]]
    vs = [x["vol"] for x in c[-21:]]
    if any(math.isnan(v) for v in (dx[-1], ag[-1])) or any(math.isnan(v) for v in vs):
        return None
    de, se = ema(dx), ema(ag)
    avg = sum(vs[:-1]) / 20
    out = {"dxy": "falling" if dx[-1] < de else "rising", "silver": "rising" if ag[-1] > se else "falling",
           "volume": "above average" if vs[-1] > avg else "below average"}
    out["gold_friendly"] = (out["dxy"] == "falling") + (out["silver"] == "rising")   # 0..2, buy-side agreement
    if side:
        buy = side == "BUY"
        agree = (out["dxy"] == "falling") == buy, (out["silver"] == "rising") == buy
        out["agree"] = int(agree[0]) + int(agree[1])
    return out
