"""Dukascopy XAU/USD spot feed: free, keyless, read-only.

Used as a failover provider. Quotes come from Dukascopy's own tick history
(polled every few seconds, provider timestamps kept), candles from its own
1-minute, 5-minute and daily history. Prices are mid ((bid+ask)/2) so they line
up with OANDA's mid candles. Never spliced with another provider's data.
"""
import asyncio
import datetime as dt
import logging
import math
import time

TICK_EVERY = 3          # seconds between tick polls
MINUTE_DAYS = 8         # ~5,000 trading minutes, like the old Twelve Data request
FIVE_DAYS = 24
DAILY_DAYS = 420


class DukascopyFeed:
    def __init__(self):
        self.state = "not started"
        self.quote = None
        self.history = {}
        self.history_at = {}
        self.received = 0
        self.rejected = 0
        self.polls = 0
        self.errors = 0
        self.last_error = None
        self.last_error_at = None
        self.restarts = 0

    # ── pure helpers (unit tested) ─────────────────────────────
    def ingest_tick(self, ts, bid, ask, now=None):
        now = time.time() if now is None else now
        try:
            ts, bid, ask = float(ts), float(bid), float(ask)
            if not all(map(math.isfinite, (ts, bid, ask))) or not 0 < bid <= ask:
                raise ValueError("invalid quote")
            if ask - bid > 5:          # $5 spread on gold is a broken print, not a market
                raise ValueError("spread")
            if not -3 <= now - ts <= 15:
                raise ValueError("stale or future")
            if self.quote and ts < self.quote["timestamp"]:
                raise ValueError("out of order")
        except (TypeError, ValueError, OverflowError):
            self.rejected += 1
            return False
        self.received += 1
        self.quote = {"bid": bid, "ask": ask, "price": round((bid + ask) / 2, 3),
                      "timestamp": ts, "received_at": now, "seq": self.received}
        return True

    def merge(self, tf, bids, asks, now=None):
        """tf in minutes (1440 = daily). bids/asks: lists of (t, o, h, l, c)."""
        now = time.time() if now is None else now
        span = tf * 60
        ask_by = {int(r[0]): r for r in asks}
        rows = {}
        for r in bids:
            t = int(r[0])
            a = ask_by.get(t)
            if a is None or t % span:
                continue
            try:
                o, h, l, c = ((float(r[i]) + float(a[i])) / 2 for i in (1, 2, 3, 4))
            except (TypeError, ValueError):
                continue
            if not all(math.isfinite(v) and v > 0 for v in (o, h, l, c)):
                continue
            # Mid high/low can sit inside open/close by rounding; clamp, never invent range.
            h, l = max(h, o, c), min(l, o, c)
            rows[t] = dict(time=t, open=round(o, 3), high=round(h, 3), low=round(l, 3),
                           close=round(c, 3), complete=t + span <= now)
        if not rows:
            return False
        merged = {x["time"]: x for x in self.history.get(tf, [])}
        merged.update(rows)
        keep = {1: 6000, 5: 6000, 1440: 500}.get(tf, 2000)
        self.history[tf] = [merged[t] for t in sorted(merged)][-keep:]
        self.history_at[tf] = now
        return True

    def snapshot(self, now=None):
        now = time.time() if now is None else now
        q = self.quote
        age = now - q["timestamp"] if q else None
        fresh = bool(q and -3 <= age <= 15 and 0 <= now - q["received_at"] <= 15)
        m1 = self.history.get(1) or []
        closed = [x for x in m1 if x["complete"]]
        return {"source": "Dukascopy spot XAU/USD", "state": "STREAMING" if fresh else self.state,
                "fresh": fresh, "quote": dict(q) if q else None,
                "age_s": round(age, 3) if age is not None else None,
                "valid": self.received, "rejected": self.rejected, "polls": self.polls,
                "errors": self.errors, "last_error": self.last_error, "restarts": self.restarts,
                "history_minutes": len(closed),
                "last_closed_minute_age_s": round(now - closed[-1]["time"] - 60, 1) if closed else None,
                "history_timeframes": sorted(self.history)}

    def forming_bars(self, now=None):
        """Live display bars built from this provider's own minutes + latest tick."""
        snap = self.snapshot(now)
        if not snap["fresh"]:
            return {}
        px = snap["quote"]["price"]; ts = int(snap["quote"]["timestamp"])
        out = {}
        for tf in (1, 5, 15, 60, 240):
            span = tf * 60; start = ts // span * span
            rows = [x for x in (self.history.get(1) or []) if start <= x["time"] < start + span]
            o = rows[0]["open"] if rows else px
            h = max([x["high"] for x in rows] + [px]); l = min([x["low"] for x in rows] + [px])
            out[str(tf)] = {"time": start, "open": o, "high": h, "low": l, "close": px}
        return out

    # ── network loops ──────────────────────────────────────────
    @staticmethod
    def _lib():
        import dukascopy_python as D
        logging.getLogger("dukascopy").setLevel(logging.WARNING)
        return D

    def _fail(self, exc):
        self.errors += 1
        self.last_error = type(exc).__name__
        self.last_error_at = time.time()

    def _candles(self, tf, start, end):
        D = self._lib()
        unit, n = (D.TimeUnit.DAY, 1) if tf == 1440 else (D.TimeUnit.MINUTE, tf)
        def rows(side):
            return [(int(b.timestamp.timestamp()), b.open, b.high, b.low, b.close)
                    for b in D.fetch_candles("XAU-USD", n, unit, side, start, end)]
        return rows(D.OfferSide.BID), rows(D.OfferSide.ASK)

    def _ticks(self, start, end):
        D = self._lib()
        ticks = list(D.fetch_ticks("XAU-USD", start, end))
        return ticks[-1] if ticks else None

    async def tick_loop(self, market_open):
        delay = TICK_EVERY
        while True:
            if not market_open():
                self.state = "market closed"; self.quote = None
                await asyncio.sleep(30); continue
            end = dt.datetime.now(dt.timezone.utc)
            try:
                t = await asyncio.wait_for(asyncio.to_thread(self._ticks, end - dt.timedelta(seconds=30), end), 20)
                self.polls += 1
                if t is not None:
                    self.ingest_tick(t.timestamp.timestamp(), t.bid, t.ask)
                self.state = "polling ticks"
                delay = TICK_EVERY
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._fail(e); self.state = "tick request failed"
                delay = min(60, delay * 2)
            await asyncio.sleep(delay)

    async def candle_loop(self, market_open):
        last = {1: 0, 5: 0, 1440: 0}
        while True:
            now = time.time()
            end = dt.datetime.now(dt.timezone.utc)
            plan = ((1, MINUTE_DAYS, 5, dt.timedelta(minutes=10)),
                    (5, FIVE_DAYS, 60, dt.timedelta(hours=3)),
                    (1440, DAILY_DAYS, 3600, dt.timedelta(days=5)))
            for tf, days, every, recent in plan:
                if now - last[tf] < every and self.history.get(tf):
                    continue
                window = dt.timedelta(days=days) if not self.history.get(tf) else recent
                try:
                    bids, asks = await asyncio.wait_for(asyncio.to_thread(self._candles, tf, end - window, end), 60)
                    if self.merge(tf, bids, asks):
                        last[tf] = now
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self._fail(e)
            await asyncio.sleep(5 if market_open() else 120)


DUKAS = DukascopyFeed()
