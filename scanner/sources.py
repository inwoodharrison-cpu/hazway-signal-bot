"""Real prices for every scanned market. Read-only: no order endpoint is ever called from here.

OANDA   most markets: native M15/H1/H4/D candles, and a pricing stream for every live bid/ask
Kraken  crypto: native candles, true volume, WebSocket ticker bid/ask, no key
Yahoo   only when OANDA is unavailable: delayed, no bid/ask, so those markets can be ranked but never ordered

Live quotes stream. REST pricing is only the fallback when a stream is down. Candles stay on REST.
One market is always priced from one source. If its source changes, its history is rebuilt, never spliced.
"""
import asyncio
import datetime as dt
import json
import math
import time

import httpx

from . import universe as U

TF_OANDA = {1: "M1", 5: "M5", 15: "M15", 60: "H1", 240: "H4", 1440: "D"}
DEEP, TOP_UP, KEEP = 320, 12, 400
GOLD_M5_KEEP = 3500       # enough complete M5 bars for last week's M10 volume profile
SETTLE = 6                # seconds after a bar closes before asking for it
OANDA_RETRY = 300
STREAM_IDLE = 30          # OANDA heartbeats every 5 s; reconnect if the stream goes quiet
QUOTE_STALE = 15          # same gold-feed rule: a tradeable tick older than 15 s is not live
QUOTE_FUTURE = 3          # reject a provider timestamp more than 3 s ahead of the clock
KRAKEN_WS = "wss://ws.kraken.com/v2"


def _iso(t):
    return dt.datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()


def clean(rows):
    """Sorted, de-duplicated, sane candles only."""
    good = {}
    for t, o, h, l, c, v in rows:
        if all(math.isfinite(x) and x > 0 for x in (o, h, l, c)) and l <= min(o, c) + 1e-12 and h >= max(o, c) - 1e-12:
            good[int(t)] = (int(t), float(o), float(max(h, o, c)), float(min(l, o, c)), float(c), float(v or 0))
    return [good[t] for t in sorted(good)]


def merge(m, tf, rows, now):
    """Add closed bars only."""
    closed = [r for r in clean(rows) if r[0] + tf * 60 <= now]
    have = {r[0]: r for r in m.bars.get(tf, [])}
    have.update({r[0]: r for r in closed})
    keep = GOLD_M5_KEEP if getattr(m,"sym",None)=="XAUUSD" and tf==5 else KEEP
    m.bars[tf] = [have[t] for t in sorted(have)][-keep:]
    return len(closed)


def resample(rows, minutes, now):
    out, span = {}, minutes * 60
    for t, o, h, l, c, v in rows:
        k = t // span * span
        b = out.get(k)
        out[k] = (k, b[1], max(b[2], h), min(b[3], l), c, b[5] + v) if b else (k, o, h, l, c, v)
    return [b for k, b in sorted(out.items()) if k + span <= now]


def strict_30m(rows, now):
    """A closed M30 requires both exact, closed M15 constituents.

    Shared by scanner display and Jarvis. Don't fabricate a half-candle,
    repair a conflicting observation, or turn unknown volume into zero.
    """
    observed={}; conflicts=set()
    for row in rows or ():
        try:
            t,o,h,l,c=row[:5]
            nums=(t,o,h,l,c)
            if (not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in nums)
                or int(t)!=t or t%900 or t+900>now or not 0<l<=min(o,c)<=max(o,c)<=h):
                continue
            v=row[5] if len(row)>5 else None
            if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or v<0:v=None
            row=(int(t),o,h,l,c,v)
            if t in observed and observed[t]!=row:conflicts.add(t)
            observed[t]=row
        except (TypeError,ValueError,IndexError):continue
    for t in conflicts:observed.pop(t,None)
    out=[]
    for t in sorted(observed):
        if t%1800 or t+1800>now or t+900 not in observed:continue
        a,b=observed[t],observed[t+900]
        out.append((t,a[1],max(a[2],b[2]),min(a[3],b[3]),b[4],a[5]+b[5] if a[5] is not None and b[5] is not None else None))
    return out


def parse_oanda_candles(payload):
    out = []
    for x in (payload or {}).get("candles", []):
        try:
            if x.get("complete") is True:
                out.append((_iso(x["time"]), *(float(x["mid"][k]) for k in "ohlc"), float(x.get("volume") or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def parse_oanda_prices(payload):
    out = {}
    for p in (payload or {}).get("prices", []):
        try:
            bid, ask = float(p["bids"][0]["price"]), float(p["asks"][0]["price"])
            if 0 < bid <= ask:
                q = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "ts": _iso(p["time"]), "tradeable": p.get("status") == "tradeable"}
                try:
                    if p["bids"][0].get("liquidity") is not None: q["bid_size"] = float(p["bids"][0]["liquidity"])
                    if p["asks"][0].get("liquidity") is not None: q["ask_size"] = float(p["asks"][0]["liquidity"])
                except (TypeError, ValueError):
                    pass
                out[p["instrument"]] = q
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return out


def stream_root(rest_root):
    """OANDA serves the pricing stream on stream-*, not api-*."""
    return (rest_root or "").replace("://api-", "://stream-", 1)


def parse_oanda_stream_event(event):
    """('heartbeat', None), ('price', (code, quote)), or (None, None). Stream PRICE lines may omit type."""
    if not isinstance(event, dict):
        return None, None
    if event.get("type") == "HEARTBEAT":
        return "heartbeat", None
    got = parse_oanda_prices({"prices": [event]})
    if not got:
        return None, None
    code = next(iter(got))
    return "price", (code, got[code])


def accept_stream_quote(prev, quote, now):
    """Keep a streamed bid/ask only when it is sane. Same age window as the gold OANDA feed.

    Tradeable ticks must be no more than 3 s in the future and must not go backwards. A later
    tradeable tick older than 15 s is refused, same as gold. The first last price may be older so
    the scanner can still rank a closed market; quote_live then refuses it.
    """
    if not quote:
        return None
    try:
        ts, bid, ask = float(quote["ts"]), float(quote["bid"]), float(quote["ask"])
    except (KeyError, TypeError, ValueError):
        return None
    if not all(map(math.isfinite, (ts, bid, ask))) or not 0 < bid <= ask:
        return None
    age = now - ts
    if age < -QUOTE_FUTURE:
        return None
    if prev and ts < float(prev.get("ts") or 0):
        return None
    if prev and quote.get("tradeable") and age > QUOTE_STALE:
        return None
    out = dict(quote)
    out["received_at"] = now
    out["streaming"] = True
    return out


def quote_live(q, now, rest_age=300):
    """True when a quote may be used as a live two-sided price.

    A stream only sends a price when it changes, so a quiet market can go a minute without one. Every heartbeat confirms the
    prices already held (see confirm), so a streamed quote is live when the stream spoke for it within 15 s and the price itself
    is inside the same window a polled one gets. If the stream goes quiet, its quotes stop being live 15 s later.
    """
    if not isinstance(q,dict) or q.get("tradeable") is not True:return False
    try:
        raw=(q["ts"],q["bid"],q["ask"],now,rest_age)
        if any(isinstance(v,bool) for v in raw):return False
        ts,bid,ask,clock,age=map(float,raw)
        if not all(math.isfinite(x) for x in (ts,bid,ask,clock,age)) or not 0<bid<=ask or age<0:return False
        if not -QUOTE_FUTURE<=clock-ts<=age:return False
        if q.get("streaming"):
            if isinstance(q["received_at"],bool):return False
            rec=float(q["received_at"])
            return math.isfinite(rec) and -QUOTE_FUTURE<=clock-rec<=QUOTE_STALE
        return True
    except (KeyError,TypeError,ValueError,OverflowError):return False


def parse_kraken_ticker(msg, now=None):
    """Quotes keyed by our symbol (BTCUSD) from a Kraken WebSocket v2 ticker snapshot or update."""
    now = time.time() if now is None else now
    out = {}
    if not isinstance(msg, dict) or msg.get("channel") != "ticker":
        return out
    for row in msg.get("data") or []:
        try:
            ws = str(row["symbol"])
            bid, ask = float(row["bid"]), float(row["ask"])
            if not (0 < bid <= ask):
                continue
            ts = _iso(row["timestamp"]) if row.get("timestamp") else now
            q = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "ts": ts, "tradeable": True}
            try:
                if row.get("bid_qty") is not None: q["bid_size"] = float(row["bid_qty"])
                if row.get("ask_qty") is not None: q["ask_size"] = float(row["ask_qty"])
            except (TypeError, ValueError):
                pass
            out[ws.replace("/", "")] = q
        except (KeyError, TypeError, ValueError):
            continue
    return out


class Sources:
    def __init__(self, oanda_cfg):
        self.oanda_cfg = oanda_cfg               # callable -> (root, token, account) or None
        self.markets = {}
        self.mode = None                         # "oanda" | "yahoo"
        self.status = {"oanda": "not tried", "kraken": "not tried", "yahoo": "standby"}
        self.oanda_retry_at = 0
        self.discovered_at = 0
        self._crypto_task = None
        self._oanda_stream_task = None
        self._kraken_stream_task = None
        self.oanda_stream_at = 0
        self.kraken_stream_at = 0
        self._gold_candle_locks = {}
        self._gold_candle_attempt = {}

    # ── which markets ─────────────────────────────────────────
    async def discover(self, client, now):
        cfg = self.oanda_cfg() if now >= self.oanda_retry_at else None
        found, mode = [], "yahoo"
        if cfg:
            try:
                r = await client.get(f"{cfg[0]}/accounts/{cfg[2]}/instruments", headers={"Authorization": "Bearer " + cfg[1]})
                r.raise_for_status()
                found = U.from_oanda(r.json().get("instruments"))
                if len(found) < 20: raise RuntimeError(f"only {len(found)} instruments on this account")
                mode = "oanda"; self.status["oanda"] = f"{len(found)} instruments available"
            except Exception as exc:
                self.status["oanda"] = "unavailable: " + type(exc).__name__
                self.oanda_retry_at = now + OANDA_RETRY; found = []
        else:
            self.status["oanda"] = "waiting to retry" if self.oanda_retry_at > now else "not connected"
        if mode == "yahoo":
            if self.mode == "oanda" and self.markets:
                return                            # a short OANDA fault keeps its own history; stale quotes block orders meanwhile
            found = U.from_yahoo()
        self.status["yahoo"] = "standby" if mode == "oanda" else "in use (delayed, no spreads)"
        fresh = {m.sym: m for m in U.select(found + U.from_kraken())}
        for sym, m in fresh.items():
            old = self.markets.get(sym)
            if old and (old.source, old.code) == (m.source, m.code):
                m.bars, m.fetched, m.quote = old.bars, old.fetched, old.quote
        self.markets, self.mode, self.discovered_at = fresh, mode, now

    def due(self, m, tf, now):
        edge = int((now - SETTLE) // (tf * 60))
        return m.fetched.get(tf) != edge, edge

    # ── candles ───────────────────────────────────────────────
    async def _oanda_candles(self, client, cfg, m, tf, now):
        if m.sym=="XAUUSD" and tf in (1,5,15):
            lock=self._gold_candle_locks.setdefault(tf,asyncio.Lock())
            async with lock:
                await self._fetch_oanda_candles(client,cfg,m,tf,now)
        else:
            await self._fetch_oanda_candles(client,cfg,m,tf,now)

    async def _fetch_oanda_candles(self,client,cfg,m,tf,now):
        due, edge = self.due(m, tf, now)
        if not due: return
        rows = m.bars.get(tf) or []
        deep = GOLD_M5_KEEP if m.sym == "XAUUSD" and tf == 5 else KEEP if m.sym == "XAUUSD" else DEEP                 # gold's 200-day average wants the longer history
        gap = int((now - rows[-1][0]) // (tf * 60)) + 3 if rows else deep
        if m.sym == "XAUUSD" and tf==5 and len(rows)<KEEP+100: gap=deep
        r = await client.get(f"{cfg[0]}/instruments/{m.code}/candles", headers={"Authorization": "Bearer " + cfg[1]},
                             params={"price": "M", "granularity": TF_OANDA[tf], "count": min(deep, max(TOP_UP, gap)), "alignmentTimezone": "UTC", "dailyAlignment": 0})
        r.raise_for_status()
        merge(m, tf, parse_oanda_candles(r.json()), now)
        # If the expected just-closed candle hasn't arrived, let the targeted
        # gold loop retry, but throttle retries and never synthesize a bar.
        got=m.bars.get(tf) or []
        if m.sym!="XAUUSD" or tf not in (1,5,15) or got and got[-1][0]>= (edge-1)*tf*60:
            m.fetched[tf]=edge

    async def _yahoo_candles(self, client, m, now):
        async def get(interval, rng):
            r = await client.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{m.code}", params={"interval": interval, "range": rng}, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            x = r.json()["chart"]["result"][0]; q = x["indicators"]["quote"][0]
            rows = [(t, *vals, v or 0) for t, *vals, v in zip(x.get("timestamp") or [], q["open"], q["high"], q["low"], q["close"], q["volume"]) if None not in vals]
            return rows, x["meta"]
        due, edge = self.due(m, 15, now)
        if due:
            rows, meta = await get("15m", "1mo")
            merge(m, 15, [r for r in rows if r[0] % 900 == 0], now); m.fetched[15] = edge
            px = meta.get("regularMarketPrice")
            if px: m.quote = {"bid": None, "ask": None, "mid": float(px), "ts": float(meta.get("regularMarketTime") or 0), "tradeable": False}
        due, edge = self.due(m, 60, now)
        if due:
            rows, _ = await get("60m", "6mo")
            rows = resample(rows, 60, now)           # exchanges that open at half past are aligned to the hour
            merge(m, 60, rows, now); merge(m, 240, resample(rows, 240, now), now); m.fetched[60] = edge
        due, edge = self.due(m, 1440, now)
        if due:
            rows, _ = await get("1d", "2y")
            merge(m, 1440, [(t // 86400 * 86400, *r) for t, *r in rows], now); m.fetched[1440] = edge

    async def _crypto(self, client):
        """Kraken allows about one public candle request a second, so crypto fills in the background."""
        for m in [m for m in self.markets.values() if m.source == "kraken"]:
            for tf in (15, 60, 240, 1440):
                now = time.time(); due, edge = self.due(m, tf, now)
                if not due: continue
                try:
                    r = await client.get("https://api.kraken.com/0/public/OHLC", params={"pair": m.code, "interval": tf})
                    r.raise_for_status(); j = r.json()
                    if j.get("error"): raise RuntimeError(str(j["error"])[:80])
                    rows = next(v for k, v in j["result"].items() if k != "last")
                    merge(m, tf, [(x[0], float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[6])) for x in rows], now); m.fetched[tf] = edge
                    self.status["kraken"] = "live"
                except Exception as exc:
                    self.status["kraken"] = "candle error: " + type(exc).__name__
                await asyncio.sleep(1.2)

    # ── one pass ──────────────────────────────────────────────
    async def refresh(self, client, now=None):
        now = time.time() if now is None else now
        if not self.markets or now - self.discovered_at > 6 * 3600 or (self.mode == "yahoo" and self.oanda_cfg() and now >= self.oanda_retry_at):
            await self.discover(client, now)
        gate, errors = asyncio.Semaphore(8 if self.mode == "oanda" else 4), []
        cfg = self.oanda_cfg() if self.mode == "oanda" else None

        async def one(coro):
            async with gate:
                try: await coro
                except Exception as exc: errors.append(type(exc).__name__)
        jobs = []
        if cfg:
            jobs = [one(self._oanda_candles(client, cfg, m, tf, now)) for m in self.markets.values() if m.source == "oanda" for tf in TF_OANDA if tf != 1 and (tf != 5 or m.sym == "XAUUSD") and self.due(m, tf, now)[0]]   # only gold has a 5-minute rule
        elif self.mode == "yahoo":
            jobs = [one(self._yahoo_candles(client, m, now)) for m in self.markets.values() if m.source == "yahoo" if any(self.due(m, tf, now)[0] for tf in (15, 60, 1440))]
        await asyncio.gather(*jobs)
        if self._crypto_task is None or self._crypto_task.done():
            self._crypto_task = asyncio.create_task(self._crypto(client))
        await self._quotes(client, cfg, now)
        if errors: self.status["candles"] = f"{len(errors)} of {len(jobs)} downloads failed ({errors[0]})"
        elif jobs: self.status["candles"] = "ok"

    async def refresh_gold_candles(self,client,now=None):
        """One instrument; only close-boundary M1/M5/M15 REST requests.
        The existing OANDA stream remains the sole source of executable prices."""
        now=time.time() if now is None else now
        m=self.markets.get("XAUUSD")
        cfg=self.oanda_cfg() if self.mode=="oanda" else None
        if not cfg or not m or m.source!="oanda" or not m.quote or not m.quote.get("streaming") or not quote_live(m.quote,now,30):
            return
        jobs=[]
        for tf in (1,5,15):
            if self.due(m,tf,now)[0] and now-self._gold_candle_attempt.get(tf,0)>=5:
                self._gold_candle_attempt[tf]=now
                jobs.append(self._oanda_candles(client,cfg,m,tf,now))
        if jobs:
            await asyncio.gather(*jobs,return_exceptions=True)

    async def refresh_quotes(self, client):
        """Live bid/ask only, between scans, so open paper trades are not left on a once-a-minute mark. Costs nothing while the streams are up."""
        await self._quotes(client, self.oanda_cfg() if self.mode == "oanda" else None, time.time())

    def start_streams(self):
        """Keep one OANDA pricing stream and one Kraken ticker socket. Safe to call more than once."""
        if self._oanda_stream_task is None or self._oanda_stream_task.done():
            self._oanda_stream_task = asyncio.create_task(self._oanda_stream())
        if self._kraken_stream_task is None or self._kraken_stream_task.done():
            self._kraken_stream_task = asyncio.create_task(self._kraken_stream())

    async def stop_streams(self):
        tasks = [t for t in (self._oanda_stream_task, self._kraken_stream_task) if t]
        for t in tasks:
            t.cancel()
        for t in tasks:
            try: await t
            except asyncio.CancelledError: pass
        self._oanda_stream_task = self._kraken_stream_task = None
        self.oanda_stream_at = self.kraken_stream_at = 0

    def oanda_streaming(self, now=None):
        now = time.time() if now is None else now
        if not self.oanda_stream_at or now - self.oanda_stream_at > STREAM_IDLE:
            return False
        ms = [m for m in self.markets.values() if m.source == "oanda"]
        return bool(ms) and all(m.quote for m in ms)

    def kraken_streaming(self, now=None):
        now = time.time() if now is None else now
        if not self.kraken_stream_at or now - self.kraken_stream_at > STREAM_IDLE:
            return False
        ms = [m for m in self.markets.values() if m.source == "kraken"]
        return bool(ms) and all(m.quote for m in ms)

    def confirm(self, source, now):
        """The stream has just spoken, so every price it gave us still stands."""
        for m in self.markets.values():
            if m.source == source and m.quote and m.quote.get("streaming"): m.quote["received_at"] = now

    def apply_oanda_event(self, event, now=None):
        now = time.time() if now is None else now
        kind, payload = parse_oanda_stream_event(event)
        if kind == "heartbeat":
            self.oanda_stream_at = now
            self.confirm("oanda", now)
            return True
        if kind != "price":
            return False
        code, quote = payload
        for m in self.markets.values():
            if m.source == "oanda" and m.code == code:
                kept = accept_stream_quote(m.quote, quote, now)
                if not kept:
                    return False
                m.quote = kept
                self.oanda_stream_at = now
                n = sum(1 for x in self.markets.values() if x.source == "oanda" and x.quote)
                self.status["oanda"] = f"live, streaming {n} prices"
                return True
        return False

    def apply_kraken_ticker(self, msg, now=None):
        now = time.time() if now is None else now
        got = parse_kraken_ticker(msg, now)
        n = 0
        for m in self.markets.values():
            if m.source == "kraken" and m.sym in got:
                kept = accept_stream_quote(m.quote, got[m.sym], now)
                if kept:
                    m.quote = kept
                    n += 1
        if n:
            self.kraken_stream_at = now
            self.status["kraken"] = "streaming"
        return n

    async def _quotes(self, client, cfg, now):
        """Use streamed quotes while the sockets are healthy; REST poll only as the drop fallback."""
        jobs = []
        if self.mode == "oanda" and self.oanda_streaming(now):
            n = sum(1 for m in self.markets.values() if m.source == "oanda" and m.quote)
            self.status["oanda"] = f"live, streaming {n} prices"
        else:
            jobs.append(self._oanda_quotes(client, cfg))
        if self.kraken_streaming(now):
            self.status["kraken"] = "streaming"
        else:
            jobs.append(self._kraken_quotes(client))
        if jobs:
            await asyncio.gather(*jobs)

    async def _oanda_stream(self):
        delay = 2
        while True:
            cfg = self.oanda_cfg() if self.mode == "oanda" else None
            codes = tuple(sorted(m.code for m in self.markets.values() if m.source == "oanda"))
            if not cfg or not codes:
                self.oanda_stream_at = 0
                await asyncio.sleep(2)
                continue
            url = stream_root(cfg[0]) + "/accounts/" + cfg[2] + "/pricing/stream"
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=10)) as client:
                    async with client.stream("GET", url, params={"instruments": ",".join(codes), "snapshot": "true"},
                                             headers={"Authorization": "Bearer " + cfg[1]}) as response:
                        if response.status_code in (401, 403, 404):
                            self.oanda_stream_at = 0
                            self.status["oanda"] = "stream unavailable"
                            await asyncio.sleep(60)
                            continue
                        response.raise_for_status()
                        delay = 2
                        async for line in response.aiter_lines():
                            now_codes = tuple(sorted(m.code for m in self.markets.values() if m.source == "oanda"))
                            if now_codes != codes or self.mode != "oanda":
                                break
                            if not line:
                                continue
                            try:
                                event = json.loads(line)
                            except ValueError:
                                continue
                            self.apply_oanda_event(event)
            except asyncio.CancelledError:
                self.oanda_stream_at = 0
                raise
            except Exception as exc:
                # Never log credentials, account IDs or request headers.
                self.oanda_stream_at = 0
                self.status["oanda"] = "stream error: " + type(exc).__name__
            await asyncio.sleep(delay)
            delay = min(60, delay * 2)

    async def _kraken_stream(self):
        delay = 2
        while True:
            ms = [m for m in self.markets.values() if m.source == "kraken"]
            codes = tuple(sorted(m.code for m in ms))
            if not codes:
                self.kraken_stream_at = 0
                await asyncio.sleep(2)
                continue
            symbols = [U.kraken_ws(m.sym) for m in ms]
            try:
                import websockets
                async with websockets.connect(KRAKEN_WS, open_timeout=10, ping_interval=20, close_timeout=5) as ws:
                    await ws.send(json.dumps({"method": "subscribe", "params": {
                        "channel": "ticker", "symbol": symbols, "event_trigger": "bbo", "snapshot": True}}))
                    delay = 2
                    while True:
                        raw = await asyncio.wait_for(ws.recv(), timeout=STREAM_IDLE)
                        now_codes = tuple(sorted(m.code for m in self.markets.values() if m.source == "kraken"))
                        if now_codes != codes:
                            break
                        try:
                            msg = json.loads(raw)
                        except (TypeError, ValueError):
                            continue
                        if self.apply_kraken_ticker(msg):
                            continue
                        if isinstance(msg, dict) and (msg.get("channel") == "heartbeat" or msg.get("method") == "pong"):
                            self.kraken_stream_at = time.time(); self.confirm("kraken", self.kraken_stream_at)
            except asyncio.CancelledError:
                self.kraken_stream_at = 0
                raise
            except Exception as exc:
                self.kraken_stream_at = 0
                self.status["kraken"] = "stream error: " + type(exc).__name__
            await asyncio.sleep(delay)
            delay = min(60, delay * 2)

    async def _oanda_quotes(self, client, cfg):
        ms = [m for m in self.markets.values() if m.source == "oanda"]
        if not cfg or not ms: return
        try:
            r = await client.get(f"{cfg[0]}/accounts/{cfg[2]}/pricing", headers={"Authorization": "Bearer " + cfg[1]}, params={"instruments": ",".join(m.code for m in ms)})
            r.raise_for_status()
            got = parse_oanda_prices(r.json())
            for m in ms:
                if m.code in got: m.quote = got[m.code]
            self.status["oanda"] = f"live, {len(got)} prices"
        except Exception as exc:
            self.status["oanda"] = "price error: " + type(exc).__name__

    async def _kraken_quotes(self, client):
        ms = [m for m in self.markets.values() if m.source == "kraken"]
        if not ms: return
        try:
            # The public ticker answers with Kraken's own altnames or legacy names, so ask pair by pair in one call and match on both.
            r = await client.get("https://api.kraken.com/0/public/Ticker", params={"pair": ",".join(m.code for m in ms)})
            r.raise_for_status(); res = r.json().get("result") or {}
            now = time.time()
            for m in ms:
                legacy = "X" + m.code[:3] + "Z" + m.code[3:]
                x = res.get(m.code) or res.get(legacy)
                if x:
                    b, a = float(x["b"][0]), float(x["a"][0])
                    if 0 < b <= a:
                        q = {"bid": b, "ask": a, "mid": (a + b) / 2, "ts": now, "tradeable": True}
                        try: q["bid_size"], q["ask_size"] = float(x["b"][2]), float(x["a"][2])
                        except (KeyError, IndexError, TypeError, ValueError): pass
                        m.quote = q
        except Exception as exc:
            self.status["kraken"] = "price error: " + type(exc).__name__
