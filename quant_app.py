"""HazView's server side. Every price comes from OANDA (see oanda_data.py).

OANDA prices are licensed to the account holder, so the page and every price route are for the signed-in
owner only. The dollar index is not an OANDA instrument: it is calculated from its six OANDA pairs.
"""
import datetime as dt
import gzip
import os
import tempfile
import logging
import math
import re
import threading
import time
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, RedirectResponse

import oanda_data as OD

HERE = Path(__file__).parent / "quant"
# app symbol -> OANDA instrument ("DXY" is calculated)
SYMS = {**OD.INSTRUMENTS, "DXY": "DXY"}
DAYS = {1: 6, 5: 60, 15: 370, 60: 730, 1440: 2900}
STALE = {1: 8, 5: 20, 15: 30, 60: 120, 1440: 900}
NAME = re.compile(r"^(?:xau(1|5|15)|([A-Z0-9]{3,6})_(1|5|15|60|1440))$")

CACHE, LOCKS, GUARD = {}, {}, threading.Lock()


def _lock(key):
    with GUARD:
        return LOCKS.setdefault(key, threading.Lock())


def _load(sym, res, start, end):
    """{time: (o,h,l,c,v,complete)} from OANDA mid candles."""
    if sym != "DXY":
        return {c["time"]: (c["open"], c["high"], c["low"], c["close"], c["volume"], c["complete"])
                for c in OD.candles(OD.INSTRUMENTS[sym], res, start, end)}
    from intermarket import DXY_PAIRS, dxy_value
    legs = {p: {c["time"]: c for c in OD.candles(p, res, start, end)} for p in DXY_PAIRS}
    out = {}
    for t in sorted(set.intersection(*(set(v) for v in legs.values()))):
        o = dxy_value({p: legs[p][t]["open"] for p in DXY_PAIRS})
        c = dxy_value({p: legs[p][t]["close"] for p in DXY_PAIRS})
        if o and c:            # the six pairs do not peak together, so no high or low is invented
            out[t] = (o, max(o, c), min(o, c), c, 0.0, all(v[t]["complete"] for v in legs.values()))
    return out


QUICK = {1: 2, 5: 10, 15: 45, 60: 180, 1440: 2900}   # days fetched first, so a cold chart is not left blank
REFRESHING = set()


def series(sym, res, now=None):
    """{"rows": {time: (o,h,l,c,v,complete)}, "source": str, "at": successful fetch time}. Cached. Candles already held are returned at
    once and topped up behind, so nobody waits on the price provider twice."""
    key = (sym, res)
    now = time.time() if now is None else now
    have = CACHE.get(key)
    if have:
        if now < have.get("retry_after", 0):
            return have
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
            if have and not have.get("part"):
                start = dt.datetime.fromtimestamp(max(have["rows"]) - res * 120, dt.timezone.utc)
                rows = {**have["rows"], **_load(sym, res, start, end)}
            else:
                part = not have and QUICK[res] < DAYS[res]
                days = QUICK[res] if part else DAYS[res]
                rows = _load(sym, res, end - dt.timedelta(days=days), end)
            if not rows:
                raise ValueError("no rows")
        except Exception as e:
            logging.warning("quant prices %s %s: %s", sym, res, type(e).__name__)
            if have:
                have["retry_after"] = now + STALE[res] / 2
                return have
            raise HTTPException(503, "OANDA prices are not available right now")
        source = "OANDA"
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
    """Recent prices [time, bid, ask] for second charts, from OANDA's five-second candles. Cached for 3 seconds."""
    now = time.time() if now is None else now
    with _lock(("ticks", sym)):
        have = TICKS.get(sym)
        if have and now - have["at"] < 3:
            return have["rows"]
        rows = list(have["rows"]) if have else []
        try:
            if sym != "DXY":
                last = rows[-1][0] if rows else now - 3600
                for x in OD.raw(OD.INSTRUMENTS[sym], "S5", int(last) - 5, now, price="BA"):
                    at = float(x["time"])
                    if x.get("complete") is True and at > last:
                        bid, ask = float(x["bid"]["c"]), float(x["ask"]["c"])
                        if 0 < bid <= ask and math.isfinite(ask):
                            rows.append([at, bid, ask])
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
            rows = _load(sym, res, start, end)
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


def build_version():
    """Identify the actual loaded deployment, not whatever happens to be live later."""
    sha = os.getenv("RAILWAY_GIT_COMMIT_SHA", "").strip().lower()
    build = sha[:7] if re.fullmatch(r"[0-9a-f]{7,64}", sha) else "dev"
    # Squash merges include (#PR) in the first line; use that monotonic
    # release number when present. For other deploys the commit is unique.
    message = os.getenv("RAILWAY_GIT_COMMIT_MESSAGE", "").splitlines()
    pr = re.search(r"\(#([0-9]{1,8})\)\s*$", message[0]) if message else None
    version = "V1." + (pr.group(1) if pr and build != "dev" else build)
    return version, build


def quant_html():
    version, build = build_version()
    html = (HERE / "index.html").read_text(encoding="utf-8")
    html = html.replace('data-build="dev" title="Build dev">V1.dev</span>',
                        f'data-build="{build}" title="Build {build}">{version}</span>')
    # A new document requests fresh scripts and styles from the same build.
    # The embedded version never changes under a still-open app.
    html = re.sub(r'((?:src|href)="[A-Za-z0-9._-]+\.(?:js|css))"',
                  lambda m: m.group(1) + "?v=" + build + '"', html)
    return Response(html, media_type="text/html", headers={
        "Cache-Control": "no-store", "X-HazView-Version": version,
        "X-HazView-Build": build, "X-Content-Type-Options": "nosniff"})


def install(app, allowed=None):
    """allowed(request) -> may this viewer see prices? (None: yes, for local tests.)"""
    if os.getenv("RAILWAY_ENVIRONMENT"):
        threading.Thread(target=warm, daemon=True).start()

    def gate(request):
        if allowed is not None and not allowed(request):
            raise HTTPException(401, "Sign in to see OANDA prices")

    @app.get("/quant/history-index")
    def history_index(request: Request, sym: str, res: int):
        gate(request)
        if sym not in SYMS or res not in DAYS:
            raise HTTPException(404, "Unknown market or timeframe")
        return {"chunks": chunk_ids(sym, res)}

    @app.get("/quant/history")
    def history(request: Request, sym: str, res: int, chunk: str):
        gate(request)
        if sym not in SYMS or res not in DAYS or chunk not in chunk_ids(sym, res):
            raise HTTPException(404, "Unknown block of history")
        body, done = history_bytes(sym, res, chunk)
        return Response(body, media_type="text/csv", headers={"Content-Encoding": "gzip",
                        "Cache-Control": "private, max-age=604800" if done else "no-store"})

    fresh = {"Cache-Control": "no-store"}

    @app.get("/quant")
    @app.get("/quant/")
    def quant_page(request: Request):
        if allowed is not None and not allowed(request):
            return RedirectResponse("/broker-access?next=quant", status_code=303)
        return quant_html()

    @app.get("/quant/data/{name}.csv")
    def quant_prices(request: Request, name: str):
        gate(request)
        got = parse_name(name)
        if not got:
            raise HTTPException(404, "Not found")
        s = series(*got)
        closed = max((t for t, r in s["rows"].items() if len(r) > 5 and r[5] is True), default=-1)
        return PlainTextResponse(csv_text(s["rows"]), headers={**fresh, "X-Price-Source": s["source"],
                                 "X-Completed-Through": str(closed), "X-Price-Fetched-At": str(s["at"])})

    @app.get("/quant/live")
    def quant_live(request: Request, sym: str, res: int, since: int = 0, overlap: int = 0):
        gate(request)
        if sym not in SYMS or res not in DAYS:
            raise HTTPException(404, "Not found")
        s = series(sym, res)
        start = max(0, since - 60 * res * min(max(overlap, 0), 10))
        rows = [[t, *s["rows"][t]] for t in sorted(s["rows"]) if t >= start][-500:]
        return JSONResponse({"source": s["source"], "fetched_at": s["at"], "rows": rows}, headers=fresh)

    @app.get("/quant/ticks")
    def quant_ticks(request: Request, sym: str, since: float = 0):
        gate(request)
        if sym not in SYMS:
            raise HTTPException(404, "Not found")
        return JSONResponse({"rows": [r for r in ticks(sym) if r[0] > since], "sample_seconds": 5}, headers=fresh)

    @app.get("/quant/quotes")
    def quant_quotes(request: Request):
        gate(request)
        return JSONResponse(quotes(), headers=fresh)

    @app.get("/quant/{path:path}")
    def quant_file(path: str):
        f = asset(path)
        if not f:
            raise HTTPException(404, "Not found")
        if path == "index.html":
            return quant_html()
        return FileResponse(f, headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})
