"""Real prices for every scanned market. Read-only: no order endpoint is ever called from here.

OANDA   most markets: native M15/H1/H4/D candles and one pricing call for every live bid/ask
Kraken  crypto: native candles, true volume, live bid/ask, no key
Yahoo   only when OANDA is unavailable: delayed, no bid/ask, so those markets can be ranked but never ordered

One market is always priced from one source. If its source changes, its history is rebuilt, never spliced.
"""
import asyncio
import datetime as dt
import math
import time

import httpx

from . import universe as U

TF_OANDA = {15: "M15", 60: "H1", 240: "H4", 1440: "D"}
DEEP, TOP_UP, KEEP = 320, 12, 400
SETTLE = 6                # seconds after a bar closes before asking for it
OANDA_RETRY = 300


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
    m.bars[tf] = [have[t] for t in sorted(have)][-KEEP:]
    return len(closed)


def resample(rows, minutes, now):
    out, span = {}, minutes * 60
    for t, o, h, l, c, v in rows:
        k = t // span * span
        b = out.get(k)
        out[k] = (k, b[1], max(b[2], h), min(b[3], l), c, b[5] + v) if b else (k, o, h, l, c, v)
    return [b for k, b in sorted(out.items()) if k + span <= now]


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


class Sources:
    def __init__(self, oanda_cfg):
        self.oanda_cfg = oanda_cfg               # callable -> (root, token, account) or None
        self.markets = {}
        self.mode = None                         # "oanda" | "yahoo"
        self.status = {"oanda": "not tried", "kraken": "not tried", "yahoo": "standby"}
        self.oanda_retry_at = 0
        self.discovered_at = 0
        self._crypto_task = None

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
        due, edge = self.due(m, tf, now)
        if not due: return
        rows = m.bars.get(tf) or []
        gap = int((now - rows[-1][0]) // (tf * 60)) + 3 if rows else DEEP
        r = await client.get(f"{cfg[0]}/instruments/{m.code}/candles", headers={"Authorization": "Bearer " + cfg[1]},
                             params={"price": "M", "granularity": TF_OANDA[tf], "count": min(DEEP, max(TOP_UP, gap)), "alignmentTimezone": "UTC", "dailyAlignment": 0})
        r.raise_for_status()
        merge(m, tf, parse_oanda_candles(r.json()), now); m.fetched[tf] = edge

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
            jobs = [one(self._oanda_candles(client, cfg, m, tf, now)) for m in self.markets.values() if m.source == "oanda" for tf in TF_OANDA if self.due(m, tf, now)[0]]
        elif self.mode == "yahoo":
            jobs = [one(self._yahoo_candles(client, m, now)) for m in self.markets.values() if m.source == "yahoo" if any(self.due(m, tf, now)[0] for tf in (15, 60, 1440))]
        await asyncio.gather(*jobs)
        if self._crypto_task is None or self._crypto_task.done():
            self._crypto_task = asyncio.create_task(self._crypto(client))
        await self.refresh_quotes(client)
        if errors: self.status["candles"] = f"{len(errors)} of {len(jobs)} downloads failed ({errors[0]})"
        elif jobs: self.status["candles"] = "ok"

    async def refresh_quotes(self, client):
        """Live bid/ask only. Used between scans so open paper trades are not left on a once-a-minute mark."""
        cfg = self.oanda_cfg() if self.mode == "oanda" else None
        await asyncio.gather(self._oanda_quotes(client, cfg), self._kraken_quotes(client))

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
