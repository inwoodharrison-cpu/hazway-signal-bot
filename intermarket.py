"""Intermarket confirmation for gold: silver, platinum, the dollar, the euro and the yen.

Traders rarely trust a gold move that the rest of the metals and currencies do not agree with. This module reads
five markets on closed 5-minute bars and says, for a BUY or a SELL on gold, whether they back it up:

    silver     moves WITH gold   (weight 3)   the first thing most gold traders check
    dollar     moves AGAINST it  (weight 3)   DXY
    platinum   moves WITH gold   (weight 1)
    EUR/USD    moves WITH gold   (weight 1)   the euro is most of the dollar index
    USD/JPY    moves AGAINST it  (weight 1)   safe-haven yen

A market has a direction when its last hour moved clearly (at least half a typical hour for that market) and the
last four hours did not point the other way. A trade is CONFIRMED when silver agrees and at least 4 of the 9 weight
points agree and no more than 1 disagrees. It is DIVERGENT when 4 or more disagree.

Same rules as confluence.py: it can only ADD support (one extra council vote and +1 on the score, paper mode only).
It never vetoes, never lowers a score and never lowers the 8/10 minimum. A divergent read is recorded and shown, nothing more.

Honesty rules (the same as cross_markets.py):
  * only bars that have fully closed are read, never the bar in progress
  * a market whose last closed bar is older than 15 minutes is "unknown", never guessed
  * a failed or slow download never blocks scanning: the cache keeps serving what it has
"""
import bisect
import logging
import math
import threading
import time

MARKETS = {
    "silver":   dict(sym="XAG-USD",        rel=+1, w=3, name="Silver"),
    "dxy":      dict(sym="DOLLAR.IDX-USD", rel=-1, w=3, name="Dollar index"),
    "platinum": dict(sym="XPT.CMD-USD",    rel=+1, w=1, name="Platinum"),
    "eurusd":   dict(sym="EUR-USD",        rel=+1, w=1, name="EUR/USD"),
    "usdjpy":   dict(sym="USD-JPY",        rel=-1, w=1, name="USD/JPY"),
}
BAR = 300
FRESH_BARS = 3            # newest closed bar may be at most 3 bars (15 min) old
MIN_Z = 0.5               # last hour must move at least half a typical hour
VOL_BARS = 288            # one day of 5-minute bars to learn what "typical" means
NEED_SUPPORT = 4          # of 9 weight points
MAX_OPPOSE = 1
DIVERGENT_OPPOSE = 4
REFRESH_S = 60            # closed bars are topped up every minute (only the last few hours are downloaded)
HISTORY_DAYS = 3
TOP_UP_HOURS = 4
TICK_EVERY = 10           # live quotes are polled every 10 seconds
LIVE_MAX_AGE = 60         # a quote older than this is not "live"
RECENT_MAX_AGE = 300

STATE = {"at": 0.0, "ok": False, "err": None, "series": {}, "maps": {}, "attempt": 0.0, "missing": []}
LIVE = {}                  # key -> {"bid","ask","mid","ts","got"}  newest tick per market
TICKS = {"at": 0.0, "running": False, "err": None, "polls": 0}
_LOCK = threading.Lock()


class Series:
    """Sorted 5-minute bars: start times and closes."""
    def __init__(self, times, closes):
        self.t = list(times); self.c = list(closes)

    @classmethod
    def from_rows(cls, rows):
        rows = sorted(rows, key=lambda r: r[0])
        return cls([r[0] for r in rows], [r[4] for r in rows])

    @classmethod
    def from_map(cls, m):
        ks = sorted(m)
        return cls(ks, [m[k] for k in ks])


def direction(ser, now, live=None):
    """What one market is doing as of `now` (unix seconds). Uses closed bars; if a live tick no older than
    LIVE_MAX_AGE is supplied, that tick is the latest price (so the read is not held back by the bar in progress).
    Returns {"dir": 1|-1|0|None, "z", "chg1h", "chg4h", "basis"}; dir None = unknown (missing or stale)."""
    unknown = {"dir": None, "z": None, "chg1h": None, "chg4h": None, "basis": None}
    if ser is None or not ser.t:
        return unknown
    i = bisect.bisect_right(ser.t, now - BAR)          # bars whose start <= now-300 have closed
    if i < 60:
        return unknown
    use_live = bool(live and live.get("mid") and 0 <= now - live["ts"] <= LIVE_MAX_AGE and now - (ser.t[i - 1] + BAR) <= 2 * 3600)
    if not use_live and now - (ser.t[i - 1] + BAR) > FRESH_BARS * BAR:
        return unknown
    if use_live:
        last, last_t = float(live["mid"]), now
    else:
        last_t, last = ser.t[i - 1], ser.c[i - 1]
    # reference closes: the last bar that had fully closed an hour / four hours before the latest price
    j1 = bisect.bisect_right(ser.t, last_t - 3600 - (BAR if use_live else 0)) - 1
    j4 = bisect.bisect_right(ser.t, last_t - 4 * 3600 - (BAR if use_live else 0)) - 1
    if j1 < 0 or j4 < 0 or last_t - ser.t[j1] > 3600 + 3 * BAR or last_t - ser.t[j4] > 4 * 3600 + 3 * BAR:
        return unknown
    r1 = ser.c[j1]
    r4 = ser.c[j4]
    if not (last > 0 and r1 > 0 and r4 > 0):
        return unknown
    lo = max(1, i - VOL_BARS)
    rets = [math.log(ser.c[k] / ser.c[k - 1]) for k in range(lo, i) if ser.c[k] > 0 and ser.c[k - 1] > 0]
    if len(rets) < 30:
        return unknown
    mean = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
    basis = "live tick" if use_live else "closed 5m bar"
    if sd <= 0:
        return {"dir": 0, "z": 0.0, "chg1h": 0.0, "chg4h": 0.0, "basis": basis}
    c1 = math.log(last / r1); c4 = math.log(last / r4)
    z = c1 / (sd * math.sqrt(12))
    d = 0
    if abs(z) >= MIN_Z and c4 * c1 >= 0:
        d = 1 if z > 0 else -1
    return {"dir": d, "z": round(z, 2), "chg1h": round(c1 * 100, 3), "chg4h": round(c4 * 100, 3), "basis": basis}


def read_all(series, now, live=None):
    live = live or {}
    return {k: direction(series.get(k), now, live.get(k)) for k in MARKETS}


def evaluate(side, reads, gold=None):
    """Do the other markets back a BUY/SELL on gold? `gold` is a direction() result for gold itself (optional)."""
    s = 1 if side == "BUY" else -1
    support = oppose = 0
    lines = []
    status = {}
    for k, m in MARKETS.items():
        r = reads.get(k) or {"dir": None}
        d = r["dir"]
        if d is None:
            status[k] = "unknown"; lines.append(f"{m['name']}: no fresh data"); continue
        v = d * m["rel"] * s
        if v > 0:
            support += m["w"]; status[k] = "agrees"
        elif v < 0:
            oppose += m["w"]; status[k] = "against"
        else:
            status[k] = "flat"
        move = "up" if d > 0 else "down" if d < 0 else "flat"
        lines.append(f"{m['name']} {move} ({r['chg1h']:+.2f}% 1h) {'backs it' if v > 0 else 'opposes it' if v < 0 else 'neutral'}")
    total = sum(m["w"] for m in MARKETS.values())
    silver_ok = status.get("silver") == "agrees"
    if silver_ok and support >= NEED_SUPPORT and oppose <= MAX_OPPOSE:
        grade = "CONFIRMED"
    elif oppose >= DIVERGENT_OPPOSE:
        grade = "DIVERGENT"
    else:
        grade = "MIXED"
    div = None
    sd = (reads.get("silver") or {}).get("dir")
    if gold and gold.get("dir") and sd and gold["dir"] != sd:
        div = f"gold is moving {'up' if gold['dir'] > 0 else 'down'} but silver is moving {'up' if sd > 0 else 'down'}"
    return {"grade": grade, "support": support, "oppose": oppose, "total": total, "status": status,
            "lines": lines, "divergence": div}


# ── live data ─────────────────────────────────────────────────
def _lib():
    import dukascopy_python as D
    logging.getLogger("dukascopy").setLevel(logging.ERROR)
    return D


def fetch(now=None, days=HISTORY_DAYS, hours=None):
    """Download the five 5m series (the last `hours` hours if given, else `days` days). One market failing does not lose the others."""
    import datetime as dt
    D = _lib()
    now = time.time() if now is None else now
    end = dt.datetime.fromtimestamp(now, dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=1)
    start = end - (dt.timedelta(hours=hours) if hours else dt.timedelta(days=days))
    out = {}
    for k, m in MARKETS.items():
        try:
            rows = D.fetch_candles(m["sym"], 5, D.TimeUnit.MINUTE, D.OfferSide.BID, start, end)
            out[k] = {int(b.timestamp.timestamp()): float(b.close) for b in rows}
        except Exception:
            out[k] = {}
    return out


def refresh(now=None, force=False, fetcher=fetch):
    """Keep the closed-bar history current. First call downloads days of history; later calls only the last few hours and merge."""
    now = time.time() if now is None else now
    if not force and now - STATE["at"] < REFRESH_S:
        return STATE["ok"]
    if not _LOCK.acquire(blocking=False):
        return STATE["ok"]
    try:
        if not force and now - STATE["attempt"] < 20:
            return STATE["ok"]
        STATE["attempt"] = now
        have = STATE["maps"]
        raw = fetcher(now) if not have else fetcher(now, hours=TOP_UP_HOURS)
        maps = {k: dict(have.get(k, {})) for k in MARKETS}
        for k, v in (raw or {}).items():
            if v: maps[k].update(v)
        keep_from = now - (HISTORY_DAYS + 1) * 86400
        maps = {k: {t: c for t, c in v.items() if t >= keep_from} for k, v in maps.items() if v}
        if "silver" not in maps:
            raise RuntimeError("silver series came back empty")
        series = {k: Series.from_map(v) for k, v in maps.items()}
        STATE.update(at=now, ok=True, err=None, maps=maps, series=series, missing=[k for k in MARKETS if k not in series])
    except Exception as exc:
        STATE.update(ok=False, err=type(exc).__name__)
    finally:
        _LOCK.release()
    return STATE["ok"]


def ingest_tick(key, ts, bid, ask, now=None):
    """Store a live quote if it is sane. Returns True if kept."""
    now = time.time() if now is None else now
    try:
        ts, bid, ask = float(ts), float(bid), float(ask)
        if not all(map(math.isfinite, (ts, bid, ask))) or not 0 < bid <= ask or ts > now + 5:
            return False
        if bid > 0 and (ask - bid) / bid > 0.01:         # a 1% spread is a bad quote, not a market
            return False
        old = LIVE.get(key)
        if old and ts < old["ts"]:
            return False
        LIVE[key] = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "ts": ts, "got": now}
        return True
    except (TypeError, ValueError):
        return False


def _last_tick(sym, now):
    import datetime as dt
    D = _lib()
    end = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    ticks = list(D.fetch_ticks(sym, end - dt.timedelta(minutes=2), end))
    return ticks[-1] if ticks else None


def poll_ticks(now=None, getter=_last_tick):
    """One live-quote pass over all five markets (blocking). A failed market keeps its last quote, which then ages out honestly."""
    now = time.time() if now is None else now
    n = 0
    for k, m in MARKETS.items():
        try:
            t = getter(m["sym"], now)
            if t is not None and ingest_tick(k, t.timestamp.timestamp(), t.bid, t.ask, now):
                n += 1
        except Exception as exc:
            TICKS["err"] = type(exc).__name__
    TICKS["at"] = now; TICKS["polls"] += 1
    return n


def kick(now=None):
    """Start a background refresh of bars and live quotes if they are due. Returns at once; never blocks a scan."""
    now = time.time() if now is None else now
    if TICKS["running"] or now - TICKS["at"] < TICK_EVERY:
        return False
    TICKS["running"] = True
    def run():
        try:
            refresh(now)
            poll_ticks(now)
        finally:
            TICKS["running"] = False
    threading.Thread(target=run, daemon=True, name="intermarket").start()
    return True


def feed_status(key, now, market_open=None):
    """LIVE / RECENT / STALE / CLOSED for one market, from its newest quote."""
    q = LIVE.get(key)
    if not q:
        return {"state": "NO DATA", "age_s": None, "price": None}
    age = now - q["ts"]
    if market_open is False:
        state = "CLOSED"
    elif age <= LIVE_MAX_AGE:
        state = "LIVE"
    elif age <= RECENT_MAX_AGE:
        state = "RECENT"
    else:
        state = "STALE"
    return {"state": state, "age_s": int(max(0, age)), "price": round(q["mid"], 5)}


def gold_series(candles):
    try:
        rows = [(int(b["time"]), float(b["close"])) for b in candles if b.get("complete") is not False]
        return Series([r[0] for r in rows], [r[1] for r in rows]) if rows else None
    except Exception:
        return None


def assess(side, candles=None, now=None, series=None):
    """Full read for a side right now. Never raises; returns None when there is no usable data."""
    try:
        now = time.time() if now is None else now
        ser = series if series is not None else STATE["series"]
        if not ser:
            return None
        reads = read_all(ser, now, LIVE)
        gold = direction(gold_series(candles), now) if candles else None
        out = evaluate(side, reads, gold)
        out["at"] = int(now)
        out["reads"] = reads
        return out
    except Exception:
        return None


def board(now=None, series=None, market_open=None):
    """Side-neutral snapshot for the dashboards: what each market is doing and what it means for gold."""
    try:
        now = time.time() if now is None else now
        ser = series if series is not None else STATE["series"]
        reads = read_all(ser, now, LIVE)
        rows = []
        for k, m in MARKETS.items():
            r = reads[k]
            bias = None if r["dir"] is None else ("BULLISH" if r["dir"] * m["rel"] > 0 else "BEARISH" if r["dir"] * m["rel"] < 0 else "NEUTRAL")
            fs = feed_status(k, now, market_open)
            rows.append({"key": k, "name": m["name"], "relation": "with gold" if m["rel"] > 0 else "against gold", "weight": m["w"],
                         "dir": r["dir"], "chg1h_pct": r["chg1h"], "chg4h_pct": r["chg4h"], "for_gold": bias,
                         "price": fs["price"], "feed": fs["state"], "age_s": fs["age_s"], "basis": r.get("basis")})
        buy = evaluate("BUY", reads); sell = evaluate("SELL", reads)
        lean = "BUY" if buy["support"] - buy["oppose"] >= 3 else "SELL" if sell["support"] - sell["oppose"] >= 3 else "NONE"
        return {"at": int(now), "ok": STATE["ok"], "err": STATE["err"], "markets": rows, "buy": buy["grade"], "sell": sell["grade"],
                "lean": lean, "source": "Dukascopy live ticks + closed 5m bars", "tick_polls": TICKS["polls"]}
    except Exception:
        return {"at": int(time.time()), "ok": False, "markets": []}


def vote(sig, candles=None, now=None, series=None):
    """A council vote for the trade's side when silver and the rest back it, otherwise None."""
    a = assess(sig["side"], candles, now, series)
    if not a or a["grade"] != "CONFIRMED":
        return None
    nice = "; ".join(l for l in a["lines"] if "backs it" in l)
    return {"agent": "intermarket", "dir": sig["side"], "conf": 65, "veto": False, "until": "",
            "reason": f"{a['support']}/{a['total']} market weight agrees: {nice}"[:240]}
