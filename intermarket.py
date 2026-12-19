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

Data source: OANDA first (the same token and account as the gold feed, read-only pricing and candles), Dukascopy only for a
market OANDA cannot supply. OANDA has no dollar index, so the dollar is built from OANDA's own EUR, JPY, GBP, CAD, SEK and CHF
quotes with the official ICE DXY formula (it tracks the real index within about 0.3%, and only its moves are used). A market never
mixes sources: if its source changes, its history is rebuilt from the new source, and every market reports which source it uses.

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
OANDA_MAP = {"silver": "XAG_USD", "platinum": "XPT_USD", "eurusd": "EUR_USD", "usdjpy": "USD_JPY"}
DXY_PAIRS = {"EUR_USD": -0.576, "USD_JPY": 0.136, "GBP_USD": -0.119, "USD_CAD": 0.091, "USD_SEK": 0.042, "USD_CHF": 0.036}
DXY_CONST = 50.14348112
OANDA_BACKOFF = 300       # after an OANDA failure, wait 5 minutes before trying it again (Dukascopy covers meanwhile)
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

STATE = {"at": 0.0, "ok": False, "err": None, "series": {}, "maps": {}, "attempt": 0.0, "missing": [], "src": {}, "oanda_bad_until": 0.0, "oanda_err": None}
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


def dxy_value(px):
    """Official ICE DXY basket formula from the six pair prices (dict by OANDA name), or None if one is missing."""
    try:
        v = DXY_CONST
        for pair, w in DXY_PAIRS.items():
            v *= float(px[pair]) ** w
        return v if math.isfinite(v) and v > 0 else None
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def oanda_cfg():
    """(root, token, account) for read-only OANDA calls, from the same settings as the gold feed; None if not usable."""
    import os
    try:
        import broker_feed as BF
        env = BF.BROKER.environment
        tok = BF.clean_token(os.getenv("OANDA_PRACTICE_TOKEN") or os.getenv("OANDA_API_TOKEN") or "")
        acct = BF.clean_account(os.getenv("OANDA_PRACTICE_ACCOUNT_ID") or os.getenv("OANDA_ACCOUNT_ID") or "")
        if not (env and tok and acct):
            return None
        return BF.HOSTS[env][0], tok, acct
    except Exception:
        return None


def _oanda_get(path, params, cfg=None):
    import httpx
    root, tok, _ = cfg or oanda_cfg()
    r = httpx.get(root + path, params=params, headers={"Authorization": "Bearer " + tok}, timeout=12)
    r.raise_for_status()
    return r.json()


def _oanda_closes(payload):
    """{bar_start: mid close} from an OANDA candles payload; completed, sane bars only."""
    out = {}
    import datetime as dt
    for x in (payload or {}).get("candles", []):
        try:
            if x.get("complete") is not True:
                continue
            t = int(dt.datetime.fromisoformat(x["time"].replace("Z", "+00:00")).timestamp())
            o, h, l, c = (float(x["mid"][k]) for k in ("o", "h", "l", "c"))
            if t % BAR or not all(math.isfinite(v) and v > 0 for v in (o, h, l, c)) or not l <= min(o, c) <= max(o, c) <= h:
                continue
            out[t] = c
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return out


def oanda_fetch(now, count_by_key, getter=None):
    """Closed 5m mid closes from OANDA for the markets in count_by_key. {key: {bar_start: close}}; raises if OANDA fails outright."""
    getter = getter or _oanda_get
    need = {}
    for k, n in count_by_key.items():
        if k == "dxy":
            for pair in DXY_PAIRS: need[pair] = max(need.get(pair, 0), n)
        elif k in OANDA_MAP:
            need[OANDA_MAP[k]] = max(need.get(OANDA_MAP[k], 0), n)
    raw = {}
    for pair, n in need.items():
        try:
            raw[pair] = _oanda_closes(getter(f"/instruments/{pair}/candles", {"price": "M", "granularity": "M5", "count": min(5000, n)}))
        except Exception:
            raw[pair] = {}                      # one instrument not available on this account does not lose the others
    if not any(raw.values()):
        raise RuntimeError("OANDA returned no candles")
    out = {}
    for k in count_by_key:
        if k == "dxy":
            common = set.intersection(*(set(raw[p]) for p in DXY_PAIRS)) if all(raw.get(p) for p in DXY_PAIRS) else set()
            out[k] = {t: v for t in sorted(common) if (v := dxy_value({p: raw[p][t] for p in DXY_PAIRS})) is not None}
        else:
            out[k] = raw.get(OANDA_MAP.get(k), {})
    return out


def oanda_quotes(now, getter=None, cfg=None):
    """One pricing call for every OANDA-sourced instrument. Returns {key: (ts, bid, ask)}; the dollar is built from its six pairs."""
    cfg = cfg or oanda_cfg()
    if getter is None:
        getter = lambda path, params: _oanda_get(path, params, cfg)
    names = sorted(set(OANDA_MAP.values()) | set(DXY_PAIRS))
    data = getter(f"/accounts/{cfg[2] if cfg else ''}/pricing", {"instruments": ",".join(names)})
    import datetime as dt
    got = {}
    for p in (data or {}).get("prices", []):
        try:
            if p.get("status") != "tradeable":
                continue
            ts = dt.datetime.fromisoformat(p["time"].replace("Z", "+00:00")).timestamp()
            got[p["instrument"]] = (ts, float(p["bids"][0]["price"]), float(p["asks"][0]["price"]))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    out = {k: got[v] for k, v in OANDA_MAP.items() if v in got}
    if all(p in got for p in DXY_PAIRS):
        mids = {p: (got[p][1] + got[p][2]) / 2 for p in DXY_PAIRS}
        v = dxy_value(mids)
        if v:
            out["dxy"] = (min(got[p][0] for p in DXY_PAIRS), v, v)      # oldest component time: the index is only as fresh as its stalest pair
    return out


def _duka_fetch(keys, now, days=None, hours=None):
    import datetime as dt
    D = _lib()
    end = dt.datetime.fromtimestamp(now, dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=1)
    start = end - (dt.timedelta(hours=hours) if hours else dt.timedelta(days=days or HISTORY_DAYS))
    out = {}
    for k in keys:
        try:
            rows = D.fetch_candles(MARKETS[k]["sym"], 5, D.TimeUnit.MINUTE, D.OfferSide.BID, start, end)
            out[k] = {int(b.timestamp.timestamp()): float(b.close) for b in rows}
        except Exception:
            out[k] = {}
    return out


def fetch(now=None, days=HISTORY_DAYS, hours=None, oanda_getter=None, duka=None):
    """Closed 5m bars for the five markets: OANDA first, Dukascopy for any market OANDA cannot supply.
    A market whose source changed (or that has no history yet) gets a full download from its source; the rest only the last
    few hours. Records which source each market used in STATE["src_new"]."""
    now = time.time() if now is None else now
    duka = duka or _duka_fetch
    full_n = min(5000, int(days * 288) + 12)
    top_n = int(TOP_UP_HOURS * 12) + 4
    out, src = {}, {}
    cfg = oanda_cfg() if oanda_getter is None else True
    if cfg and now >= STATE["oanda_bad_until"]:
        counts = {k: (top_n if hours and STATE["maps"].get(k) and STATE["src"].get(k) == "OANDA" else full_n) for k in MARKETS}
        try:
            got = oanda_fetch(now, counts, oanda_getter)
            for k, v in got.items():
                if v:
                    out[k] = v; src[k] = "OANDA"
            STATE["oanda_err"] = None
        except Exception as exc:
            STATE["oanda_bad_until"] = now + OANDA_BACKOFF
            STATE["oanda_err"] = type(exc).__name__
    rest = [k for k in MARKETS if k not in out]
    if rest:
        full = [k for k in rest if not hours or not STATE["maps"].get(k) or STATE["src"].get(k) != "Dukascopy"]
        part = [k for k in rest if k not in full]
        if full: out.update(duka(full, now, days=days))
        if part: out.update(duka(part, now, hours=hours))
        for k in rest:
            if out.get(k): src[k] = "Dukascopy"
    STATE["src_new"] = src
    return out


def refresh(now=None, force=False, fetcher=fetch):
    """Keep the closed-bar history current. First call downloads days of history; later calls only the last few hours and merge.
    A market whose source changed is rebuilt from the new source alone (never spliced)."""
    now = time.time() if now is None else now
    if not force and now - STATE["at"] < REFRESH_S:
        return STATE["ok"]
    if not _LOCK.acquire(blocking=False):
        return STATE["ok"]
    try:
        if not force and now - STATE["attempt"] < 20:
            return STATE["ok"]
        STATE["attempt"] = now
        STATE["src_new"] = {}
        have = STATE["maps"]
        raw = fetcher(now) if not have else fetcher(now, hours=TOP_UP_HOURS)
        srcs = STATE.get("src_new") or {}
        maps, newsrc = {k: dict(have.get(k, {})) for k in MARKETS}, dict(STATE["src"])
        for k, v in (raw or {}).items():
            if not v:
                continue
            sk = srcs.get(k, "Dukascopy")
            if newsrc.get(k) not in (None, sk):
                maps[k] = {}                       # different source: start that market's history again
            maps[k].update(v); newsrc[k] = sk
        keep_from = now - (HISTORY_DAYS + 1) * 86400
        maps = {k: {t: c for t, c in v.items() if t >= keep_from} for k, v in maps.items() if v}
        if "silver" not in maps:
            raise RuntimeError("silver series came back empty")
        series = {k: Series.from_map(v) for k, v in maps.items()}
        STATE.update(at=now, ok=True, err=None, maps=maps, series=series, src=newsrc, missing=[k for k in MARKETS if k not in series])
    except Exception as exc:
        STATE.update(ok=False, err=type(exc).__name__)
    finally:
        _LOCK.release()
    return STATE["ok"]


def ingest_tick(key, ts, bid, ask, now=None, src=None):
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
        LIVE[key] = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "ts": ts, "got": now, "src": src or STATE["src"].get(key) or "Dukascopy"}
        return True
    except (TypeError, ValueError):
        return False


def _last_tick(sym, now):
    import datetime as dt
    D = _lib()
    end = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    ticks = list(D.fetch_ticks(sym, end - dt.timedelta(minutes=2), end))
    return ticks[-1] if ticks else None


def poll_ticks(now=None, getter=_last_tick, oanda_getter=None):
    """One live-quote pass. Markets sourced from OANDA are read with one OANDA pricing call, the rest from Dukascopy ticks (blocking).
    A failed market keeps its last quote, which then ages out honestly (LIVE -> RECENT -> STALE)."""
    now = time.time() if now is None else now
    n = 0
    on = [k for k in MARKETS if STATE["src"].get(k) == "OANDA"]
    if on and (oanda_getter or oanda_cfg()):
        try:
            for k, (ts, bid, ask) in oanda_quotes(now, oanda_getter).items():
                if k in on and ingest_tick(k, ts, bid, ask, now, "OANDA"):
                    n += 1
        except Exception as exc:
            TICKS["err"] = "oanda " + type(exc).__name__
    for k, m in MARKETS.items():
        if k in on:
            continue
        try:
            t = getter(m["sym"], now)
            if t is not None and ingest_tick(k, t.timestamp.timestamp(), t.bid, t.ask, now, "Dukascopy"):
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
                         "price": fs["price"], "feed": fs["state"], "age_s": fs["age_s"], "basis": r.get("basis"),
                         "source": (STATE["src"].get(k) or "—") + (" (synthetic basket)" if k == "dxy" and STATE["src"].get(k) == "OANDA" else "")})
        buy = evaluate("BUY", reads); sell = evaluate("SELL", reads)
        lean = "BUY" if buy["support"] - buy["oppose"] >= 3 else "SELL" if sell["support"] - sell["oppose"] >= 3 else "NONE"
        return {"at": int(now), "ok": STATE["ok"], "err": STATE["err"], "markets": rows, "buy": buy["grade"], "sell": sell["grade"],
                "lean": lean, "source": ", ".join(sorted(set(STATE["src"].values()))) or "none yet", "oanda_err": STATE["oanda_err"], "tick_polls": TICKS["polls"]}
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
