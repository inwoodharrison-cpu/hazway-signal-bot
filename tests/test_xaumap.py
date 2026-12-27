"""The owner's XAU Map v4 on the gold chart: never looks ahead, keeps its own rules, and loads prices without gaps."""
import asyncio
import datetime as dt
import random
import unittest
from unittest import mock

import httpx

from scanner import xaumap as X

START = 1795996800          # Monday 30 November 2026, 00:00 UTC


def gold(n=6000, seed=4):
    rnd, px, out, t, drift = random.Random(seed), 3600., [], START, 0.
    while len(out) < n:
        d = dt.datetime.fromtimestamp(t, X.NEW_YORK)
        if d.weekday() == 5 or (d.weekday() == 4 and d.hour >= 17) or (d.weekday() == 6 and d.hour < 18) or d.hour == 17: t += 300; continue
        if rnd.random() < .02: drift = rnd.uniform(-.8, .8)
        c = px + drift + rnd.gauss(0, 1.8); out.append((t, px, max(px, c) + abs(rnd.gauss(0, .8)), min(px, c) - abs(rnd.gauss(0, .8)), c, rnd.randint(50, 400))); px = c; t += 300
    return out


def group(b, key):
    o = {}
    for r in b: k = key(r[0]); g = o.get(k); o[k] = (g[0], g[1], max(g[2], r[2]), min(g[3], r[3]), r[4], g[5] + r[5]) if g else r
    return [o[k] for k in sorted(o)]


def world(m5):
    days = group(m5, X.trade_day); rnd, old, px = random.Random(1), [], 3600.
    for i in range(300): c = px + rnd.gauss(0, 25); old.append((days[0][0] - (300 - i) * 86400, px, max(px, c) + 9, min(px, c) - 9, c, 1)); px = c
    h1 = group(m5, lambda t: t // 3600); h0 = [(h1[0][0] - (300 - i) * 3600, 3600., 3604., 3596., 3600. + i % 3, 1) for i in range(300)]
    h4 = group(m5, lambda t: t // 14400); f0 = [(h4[0][0] - (300 - i) * 14400, 3600., 3608., 3592., 3600. + i % 3, 1) for i in range(300)]
    return h0 + h1, f0 + h4, old + days


class XauMap(unittest.TestCase):
    def run_to(self, m5, end):
        """Only what had closed by then, as it would have been live."""
        b = [r for r in m5 if r[0] + 300 <= end]; h1, h4, d = world(m5); past = lambda x, s: [r for r in x if r[0] + s <= end]
        side = [(r[0], *([r[4] / 80] * 4), 1) for r in b]
        return X.compute(b, 5, past(h1, 3600), past(h4, 14400), past(d, 86400), side, side, [(r[0], *([400 - r[4] / 12] * 4), 1) for r in b])

    def test_signals_never_change_once_given(self):
        m5 = gold(); full = X.compute; seen = {}
        for cut in range(3000, 6001, 250):
            o = self.run_to(m5, m5[cut - 1][0] + 300)
            for t in o["trades"]:
                k = (t["t"], t["d"], t["entry"], t["stop"], t["tag"], t["grade"]); self.assertEqual(seen.setdefault(t["t"], k), k)
        self.assertGreater(len(seen), 5)

    def test_trades_follow_the_indicators_rules(self):
        o = self.run_to(gold(), START + 10 ** 8); self.assertGreater(o["stats"]["n"], 5)
        for t in o["trades"]:
            risk = abs(t["entry"] - t["stop"]); self.assertTrue(5.98 <= risk <= 10.02); self.assertAlmostEqual(abs(t["tp2"] - t["entry"]), 2 * risk, delta=.03)
            self.assertTrue(X.in_hours(t["t"], X.LONDON, 420, 720) or X.in_hours(t["t"], X.NEW_YORK, 480, 720))
            if t["res"] == "SL": self.assertAlmostEqual(t["r"], -1 - X.COST / risk, delta=.02)
        self.assertLessEqual(len(o["bars"]), X.SHOW); self.assertTrue(all(z["top"] > z["bottom"] for z in o["boxes"]))

    def test_gold_day_and_short_history(self):
        self.assertEqual(str(X.trade_day(dt.datetime(2026, 12, 27, 23, 30, tzinfo=X.UTC).timestamp())), "2026-12-28")
        self.assertEqual(str(X.trade_day(dt.datetime(2026, 12, 24, 21, 59, tzinfo=X.UTC).timestamp())), "2026-12-24")
        self.assertIsNone(X.compute(gold(40), 5, [], [], [])); self.assertEqual(X.dollar_index({"EURUSD": []}), [])

    def test_prices_load_in_pages_then_top_up(self):
        rows = gold(9000); calls = []; now = rows[-1][0] + 330
        def reply(req):
            q = req.url.params; end = float(q["to"]) if "to" in q else 1e12; got = [r for r in rows if r[0] < end][-int(q["count"]):]; calls.append(len(got))
            iso = lambda t: dt.datetime.fromtimestamp(t, X.UTC).isoformat().replace("+00:00", "Z")
            return httpx.Response(200, json={"candles": [{"complete": True, "time": iso(r[0]), "volume": r[5], "mid": dict(zip("ohlc", map(str, r[1:5])))} for r in got]})
        async def go():
            m = X.Map(lambda: ("https://x", "t", "a"))
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
                await m._load(c, "XAU_USD", 5, now); self.assertEqual([r[0] for r in m.bars["XAU_USD", 5]], [r[0] for r in rows]); first = len(calls)
                await m._load(c, "XAU_USD", 5, now + 10); self.assertEqual(len(calls), first)          # nothing new is due
                await m._load(c, "XAU_USD", 5, now + 300); self.assertLess(calls[-1], 10)
        asyncio.run(go()); self.assertIsNone(asyncio.run(X.Map(lambda: None).view(5)))


if __name__ == "__main__": unittest.main()
