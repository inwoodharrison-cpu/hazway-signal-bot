"""Hazway Quant: the owner's chart app, served at /quant, with live prices.

Prices come from Dukascopy's public history (spot gold, with volume). If that
returns nothing for a market, Yahoo is used for the whole series; the two are
never mixed inside one series. Read only: nothing here can place an order.
"""
import datetime as dt
import gzip
import os
import tempfile
import logging
import re
import threading
import time
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

HERE = Path(__file__).parent / "quant"
# app symbol -> (Dukascopy instrument, Yahoo ticker)
SYMS = {
    "XAUUSD": ("XAU-USD", "GC=F"), "XAGUSD": ("XAG-USD", "SI=F"),
    "NAS100": ("USATECH.IDX-USD", "NQ=F"), "SPX500": ("USA500.IDX-USD", "ES=F"),
    "US30": ("USA30.IDX-USD", "YM=F"), "US2000": ("USSC2000.IDX-USD", "RTY=F"),
    "GER40": ("DEU.IDX-EUR", "^GDAXI"), "UK100": ("GBR.IDX-GBP", "^FTSE"),
    "USOIL": ("LIGHT.CMD-USD", "CL=F"), "DXY": ("DOLLAR.IDX-USD", "DX-Y.NYB"),
    "EURUSD": ("EUR-USD", "EURUSD=X"), "GBPUSD": ("GBP-USD", "GBPUSD=X"),
    "USDJPY": ("USD-JPY", "JPY=X"), "BTCUSD": ("BTC-USD", "BTC-USD"), "ETHUSD": ("ETH-USD", "ETH-USD"),
}
DAYS = {1: 6, 5: 60, 15: 370, 60: 730, 1440: 2900}
STALE = {1: 8, 5: 20, 15: 30, 60: 120, 1440: 900}
YAHOO = {1: ("7d", "1m"), 5: ("60d", "5m"), 15: ("60d", "15m"), 60: ("730d", "1h"), 1440: ("10y", "1d")}
NAME = re.compile(r"^(?:xau(1|5|15)|([A-Z0-9]{3,6})_(1|5|15|60|1440))$")

CACHE, LOCKS, GUARD = {}, {}, threading.Lock()


def _lock(key):
    with GUARD:
        return LOCKS.setdefault(key, threading.Lock())


def _duka(sym, res, start, end):
    import dukascopy_python as D
    logging.getLogger("dukascopy").setLevel(logging.WARNING)
    unit, n = ((D.TimeUnit.DAY, 1) if res == 1440 else (D.TimeUnit.HOUR, 1) if res == 60
               else (D.TimeUnit.MINUTE, res))
    out = {}
    for b in D.fetch_candles(SYMS[sym][0], n, unit, D.OfferSide.BID, start, end):
        if min(b.open, b.high, b.low, b.close) > 0:
            out[int(b.timestamp.timestamp())] = (b.open, b.high, b.low, b.close, float(b.volume or 0))
    return out


def _yahoo(sym, res):
    import yfinance as yf
    period, interval = YAHOO[res]
    d = yf.download(SYMS[sym][1], period=period, interval=interval, progress=False, auto_adjust=False)
    if d is None or not len(d):
        return {}
    d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
    d = d.dropna(subset=["Open", "High", "Low", "Close"])
    return {int(t.timestamp()): (float(r.Open), float(r.High), float(r.Low), float(r.Close), float(r.Volume or 0))
            for t, r in d.iterrows()}


QUICK = {1: 2, 5: 10, 15: 45, 60: 180, 1440: 2900}   # days fetched first, so a cold chart is not left blank
REFRESHING = set()


def series(sym, res, now=None):
    """{"rows": {time: (o,h,l,c,v)}, "source": str, "at": fetch time}. Cached. Candles already held are returned at
    once and topped up behind, so nobody waits on the price provider twice."""
    key = (sym, res)
    now = time.time() if now is None else now
    have = CACHE.get(key)
    if have:
        age = now - have["at"]
        if age < STALE[res] and not have.get("part"):
            return have
        if age < max(900, STALE[res] * 4):
            _behind(key, now)
            return have
    return _fetch(key, now)


def _behind(key, now):
    with GUARD:
        if key in REFRESHING:
            return
        REFRESHING.add(key)

    def run():
        try:
            _fetch(key, now)
        except Exception as e:
            logging.warning("quant refresh %s %s: %s", key[0], key[1], type(e).__name__)
        finally:
            REFRESHING.discard(key)

    threading.Thread(target=run, daemon=True).start()


def _fetch(key, now):
    sym, res = key
    with _lock(key):
        have = CACHE.get(key)
        if have and now - have["at"] < STALE[res] and not have.get("part"):
            return have
        end = dt.datetime.fromtimestamp(now, dt.timezone.utc)
        part = False
        try:
            if have and have["source"] == "Dukascopy" and not have.get("part"):
                start = dt.datetime.fromtimestamp(max(have["rows"]) - res * 120, dt.timezone.utc)
                rows, source = {**have["rows"], **_duka(sym, res, start, end)}, "Dukascopy"
            else:
                part = not have and QUICK[res] < DAYS[res]
                days = QUICK[res] if part else DAYS[res]
                rows, source = _duka(sym, res, end - dt.timedelta(days=days), end), "Dukascopy"
            if not rows:
                raise ValueError("no rows")
        except Exception as e:
            logging.warning("quant prices %s %s: %s", sym, res, type(e).__name__)
            part = False
            if have:
                have["at"] = now - STALE[res] / 2
                return have
            try:
                rows, source = _yahoo(sym, res), "Yahoo (delayed)"
            except Exception as e2:
                logging.warning("quant backup prices %s %s: %s", sym, res, type(e2).__name__)
                rows = {}
            if not rows:
                raise HTTPException(503, "Prices are not available right now")
        cut = now - DAYS[res] * 86400
        rows = {t: r for t, r in rows.items() if t >= cut}
        CACHE[key] = {"rows": rows, "source": source, "at": now, "part": part}
        return CACHE[key]


def warm(syms=("XAUUSD",), sizes=(15, 5, 1, 60, 1440)):
    """Fetch gold's candles as the server starts, before anyone opens the chart."""
    for sym in syms:
        for res in sizes:
            try:
                series(sym, res)
                series(sym, res)        # the second call fills in the full range behind a quick first one
            except Exception as e:
                logging.warning("quant warm %s %s: %s", sym, res, type(e).__name__)


TICKS = {}


def ticks(sym, now=None):
    """Recent real ticks [time, bid, ask], for second and tick charts. Cached for 3 seconds."""
    now = time.time() if now is None else now
    with _lock(("ticks", sym)):
        have = TICKS.get(sym)
        if have and now - have["at"] < 3:
            return have["rows"]
        import dukascopy_python as D
        logging.getLogger("dukascopy").setLevel(logging.WARNING)
        end = dt.datetime.fromtimestamp(now, dt.timezone.utc)
        start = dt.datetime.fromtimestamp(have["rows"][-1][0] if have and have["rows"] else now - 3600, dt.timezone.utc)
        rows = list(have["rows"]) if have else []
        try:
            last = rows[-1][0] if rows else 0
            for t in D.fetch_ticks(SYMS[sym][0], start, end):
                at = round(t.timestamp.timestamp(), 3)
                if at > last:
                    rows.append([at, t.bid, t.ask])
        except Exception as e:
            logging.warning("quant ticks %s: %s", sym, type(e).__name__)
        TICKS[sym] = {"rows": rows[-30000:], "at": now}
        return TICKS[sym]["rows"]


def csv_text(rows):
    return "time,open,high,low,close,volume\n" + "".join(
        f"{t},{r[0]:.6g},{r[1]:.6g},{r[2]:.6g},{r[3]:.6g},{r[4]:.6g}\n" if r[0] < 1000 else
        f"{t},{r[0]:.3f},{r[1]:.3f},{r[2]:.3f},{r[3]:.3f},{r[4]:.6g}\n" for t, r in sorted(rows.items()))


def parse_name(name):
    m = NAME.match(name)
    if not m:
        return None
    if m.group(1):
        return "XAUUSD", int(m.group(1))
    return (m.group(2), int(m.group(3))) if m.group(2) in SYMS else None


# ---- Long history, served in blocks so the browser can walk back to 2003 -------------
HIST = Path(os.getenv("HAZVIEW_CACHE", tempfile.gettempdir())) / "hazview-history"
HIST_CAP = 500 * 2**20          # temporary disk only: never the volume that holds the trading database
FIRST_YEAR = {"XAUUSD": 2003, "XAGUSD": 2003, "EURUSD": 2003, "GBPUSD": 2003, "USDJPY": 2003}
HOT = {}


def chunk_ids(sym, res, now=None):
    """Oldest first. One-minute candles come a month at a time, 5 and 15 minute a year at a time,
    hourly five years at a time, daily all at once."""
    today = dt.datetime.fromtimestamp(time.time() if now is None else now, dt.timezone.utc)
    first = FIRST_YEAR.get(sym, 2012)
    if res == 1:
        return [f"{y}-{m:02d}" for y in range(first, today.year + 1) for m in range(1, 13)
                if (y, m) <= (today.year, today.month)]
    if res == 1440:
        return ["all"]
    step = 5 if res == 60 else 1
    return [str(y) for y in range(first, today.year + 1, step)]


def chunk_span(sym, res, chunk, now=None):
    u = dt.timezone.utc
    end_now = dt.datetime.fromtimestamp(time.time() if now is None else now, u)
    if res == 1:
        y, m = map(int, chunk.split("-"))
        start, end = dt.datetime(y, m, 1, tzinfo=u), dt.datetime(y + m // 12, m % 12 + 1, 1, tzinfo=u)
    elif res == 1440:
        start, end = dt.datetime(FIRST_YEAR.get(sym, 2012), 1, 1, tzinfo=u), end_now
    else:
        y = int(chunk)
        start, end = dt.datetime(y, 1, 1, tzinfo=u), dt.datetime(y + (5 if res == 60 else 1), 1, 1, tzinfo=u)
    return start, min(end, end_now), end <= end_now - dt.timedelta(days=2)


def _trim_cache():
    files = sorted(HIST.glob("*.gz"), key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files)
    while files and total > HIST_CAP:
        f = files.pop(0)
        total -= f.stat().st_size
        f.unlink(missing_ok=True)


def history_bytes(sym, res, chunk, now=None):
    """Gzipped CSV for one block. Finished blocks are kept on disk; the running one for five minutes."""
    now = time.time() if now is None else now
    start, end, done = chunk_span(sym, res, chunk, now)
    name = f"{sym}_{res}_{chunk}.gz"
    with _lock(("hist", name)):
        path = HIST / name
        if done and path.exists():
            return path.read_bytes(), True
        hot = HOT.get(name)
        if hot and now - hot[0] < 300:
            return hot[1], False
        try:
            rows = _duka(sym, res, start, end)
        except Exception as e:
            logging.warning("quant history %s %s %s: %s", sym, res, chunk, type(e).__name__)
            raise HTTPException(503, "That stretch of history did not load. Try again.")
        rows = {t: r for t, r in rows.items() if start.timestamp() <= t < end.timestamp()}
        body = gzip.compress(csv_text(rows).encode(), 6)
        if done and rows:
            HIST.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(body)
            tmp.replace(path)
            _trim_cache()
        else:
            if len(HOT) > 24:
                HOT.clear()
            HOT[name] = (now, body)
        return body, done


QUOTES, BUSY = {}, set()


def _quote(sym):
    try:
        last = series(sym, 5)["rows"]
        day = series(sym, 1440)["rows"]
        t = max(last)
        today = t - t % 86400
        prev = [day[k][3] for k in sorted(day) if k < today]
        QUOTES[sym] = {"price": last[t][3], "prev": prev[-1] if prev else None, "time": t, "at": time.time()}
    except Exception as e:
        logging.warning("quant quote %s: %s", sym, type(e).__name__)
    finally:
        BUSY.discard(sym)


def quotes():
    """What is known now; anything older than 30s is refreshed in the background."""
    now = time.time()
    due = [s for s in SYMS if s not in BUSY and now - (QUOTES.get(s) or {}).get("at", 0) > 30]
    if due and not BUSY:
        BUSY.update(due)
        threading.Thread(target=lambda: [_quote(s) for s in due], daemon=True).start()
    return {s: {k: v for k, v in q.items() if k != "at"} for s, q in list(QUOTES.items())}


def asset(path):
    """A file inside quant/, or None. No hidden files, no climbing out."""
    if not re.fullmatch(r"(?:lib/)?[A-Za-z0-9][A-Za-z0-9._-]*\.(?:html|js|css|txt|wav|woff2|png|webmanifest)", path):
        return None
    f = HERE / path
    return f if f.is_file() else None


def install(app):
    if os.getenv("RAILWAY_ENVIRONMENT"):
        threading.Thread(target=warm, daemon=True).start()
    @app.get("/quant/history-index")
    def history_index(sym: str, res: int):
        if sym not in SYMS or res not in DAYS:
            raise HTTPException(404, "Unknown market or timeframe")
        return {"chunks": chunk_ids(sym, res)}

    @app.get("/quant/history")
    def history(sym: str, res: int, chunk: str):
        if sym not in SYMS or res not in DAYS or chunk not in chunk_ids(sym, res):
            raise HTTPException(404, "Unknown block of history")
        body, done = history_bytes(sym, res, chunk)
        return Response(body, media_type="text/csv", headers={"Content-Encoding": "gzip",
                        "Cache-Control": "public, max-age=604800" if done else "no-store"})

    fresh = {"Cache-Control": "no-store"}

    @app.get("/quant")
    @app.get("/quant/")
    def quant_page():
        return FileResponse(HERE / "index.html", headers=fresh, media_type="text/html")

    @app.get("/quant/data/{name}.csv")
    def quant_prices(name: str):
        got = parse_name(name)
        if not got:
            raise HTTPException(404, "Not found")
        s = series(*got)
        return PlainTextResponse(csv_text(s["rows"]), headers={**fresh, "X-Price-Source": s["source"]})

    @app.get("/quant/live")
    def quant_live(sym: str, res: int, since: int = 0):
        if sym not in SYMS or res not in DAYS:
            raise HTTPException(404, "Not found")
        s = series(sym, res)
        rows = [[t, *s["rows"][t]] for t in sorted(s["rows"]) if t >= since][-500:]
        return JSONResponse({"source": s["source"], "rows": rows}, headers=fresh)

    @app.get("/quant/ticks")
    def quant_ticks(sym: str, since: float = 0):
        if sym not in SYMS:
            raise HTTPException(404, "Not found")
        return JSONResponse({"rows": [r for r in ticks(sym) if r[0] > since]}, headers=fresh)

    @app.get("/quant/quotes")
    def quant_quotes():
        return JSONResponse(quotes(), headers=fresh)

    @app.get("/quant/{path:path}")
    def quant_file(path: str):
        f = asset(path)
        if not f:
            raise HTTPException(404, "Not found")
        return FileResponse(f, headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})
