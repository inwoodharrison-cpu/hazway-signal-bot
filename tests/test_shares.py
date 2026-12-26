import asyncio, os, random, sqlite3, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from scanner import shares as H

D0 = 20000 - (20000 + 3) % 7                    # a Monday


def series(seed, n=300, drift=.001, dip=False):
    r = random.Random(seed); day = D0 - 7 * 100; out = []; p = 100.0
    while len(out) < n:
        if (day + 3) % 7 < 5:
            o = p * (1 + r.gauss(0, .001)); p = p * (1 + drift + r.gauss(0, .004)); out.append([day, o, max(o, p) * 1.002, min(o, p) * .998, p, 1e9 + seed * 1e6, p])
        day += 1
    x = np.array(out)
    if dip:
        for i, f in ((-2, .97), (-1, .94)): x[i, 1:5] = x[-3, 4] * f; x[i, 2] *= 1.002; x[i, 3] *= .998
        x[:, 6] = x[:, 4]
    return x


class Shares(unittest.TestCase):
    def setUp(self):
        f = tempfile.mktemp(suffix=".db"); self.db = lambda: sqlite3.connect(f)
        with self.db() as c: c.execute("CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT)")
        self.names = [f"S{i}" for i in range(120)]; self.full = {s: series(i + 1, drift=.0004 + i * .00002, dip=i in (117, 118)) for i, s in enumerate(self.names)}; self.spy = series(999)
        self.patch = mock.patch.multiple(H, LIST=[(s, s, "") for s in self.names], NAMES={s: (s, "") for s in self.names}); self.patch.start(); self.addCleanup(self.patch.stop); self.h = H.Shares(self.db)

    def at(self, k, full=None, spy=None, late=7.5):
        """Run the night of the k-th last session."""
        full = full or self.full; spy = self.spy if spy is None else spy; d = spy[k, 0]; self.h.data = {s: x[x[:, 0] <= d] for s, x in full.items()}; self.h.spy = spy[spy[:, 0] <= d]; self.h.step(H.opens(d) + late * 3600); return d

    def more(self, moves):
        """Add sessions after the dip: each move is (open, low, close) against the last close."""
        full = {}
        for s, x in self.full.items():
            rows = list(x)
            for o, l, c in moves:
                p, day = rows[-1][4], rows[-1][0] + 1
                while (day + 3) % 7 > 4: day += 1
                rows.append([day, p * o, p * max(o, c) * 1.001, p * l, p * c, 1e9, p * c])
            full[s] = np.array(rows)
        spy = list(self.spy)
        for _ in moves:
            day = spy[-1][0] + 1
            while (day + 3) % 7 > 4: day += 1
            spy.append([day, *(spy[-1][4],) * 4, 1e9, spy[-1][4]])
        return full, np.array(spy)

    def test_picks_the_dips_only_and_uses_nothing_later(self):
        d = self.spy[-1, 0]; p = H.picks(self.full, self.spy, d); self.assertEqual({q["s"] for q in p["list"]}, {"S117", "S118"}); self.assertEqual(len(p["busy"]), 100)
        full, spy = self.more([(1.1, 1.0, 1.2)]); q = H.picks(full, spy, d); self.assertEqual([x["s"] for x in p["list"]], [x["s"] for x in q["list"]])
        self.assertIsNone(H.picks(self.full, self.spy, d + 1)); down = self.spy.copy(); down[-1, 4] *= .5; self.assertEqual(H.picks(self.full, down, d)["list"], [])

    def test_buys_next_open_sells_on_the_bounce(self):
        self.at(-1); self.assertEqual(self.h.view()["open"], []); full, spy = self.more([(1.0, .99, 1.0), (1.0, 1.0, 1.1), (1.02, 1.0, 1.0)]); x = full["S118"]
        self.at(-3, full, spy); o = {r["s"]: r for r in self.h.view()["open"]}; self.assertEqual(set(o), {"S117", "S118"}); self.assertAlmostEqual(o["S118"]["entry"], round(x[-3, 1], 2)); self.assertFalse(o["S118"]["selling"])
        self.at(-2, full, spy); self.assertTrue(self.h.view()["open"][0]["selling"]); self.at(-1, full, spy); c = [r for r in self.h.view()["closed"] if r["s"] == "S118"][0]
        self.assertEqual(c["how"], "bounce"); days = x[-1, 0] - x[-3, 0]; self.assertAlmostEqual(c["ret"], round(x[-1, 1] / x[-3, 1] - 1 - H.COST - H.FIN * days / 365, 4), places=4)

    def test_stop_and_gap_through_it(self):
        self.at(-1); full, spy = self.more([(1.0, .99, 1.0), (.5, .45, .5)]); self.at(-2, full, spy); self.at(-1, full, spy); c = [r for r in self.h.view()["closed"] if r["s"] == "S118"][0]
        self.assertEqual(c["how"], "emergency stop"); self.assertLess(c["ret"], -.49)                 # filled at the open, not at the stop

    def test_a_missed_night_is_never_filled_in_later(self):
        d = self.spy[-1, 0]; self.h.data = self.full; self.h.spy = self.spy; self.h.step(H.opens(d) + 30 * 3600 + 72 * 3600)
        full, spy = self.more([(1, .99, 1)]); self.at(-1, full, spy); self.assertEqual(self.h.view()["open"], [])

    def test_same_night_twice_and_restart_change_nothing(self):
        self.at(-1); full, spy = self.more([(1.0, .99, 1.0)]); self.at(-1, full, spy); a = self.h.view(); self.at(-1, full, spy); self.assertEqual(a, self.h.view()); again = H.Shares(self.db); self.assertEqual((again.done, len(again.view()["open"])), (self.h.done, 2))

    def test_split_while_holding(self):
        self.at(-1); full, spy = self.more([(1.0, .99, 1.0), (1.0, .99, 1.0)]); self.at(-2, full, spy); half = {s: np.column_stack([x[:, 0], x[:, 1:5] / 2, x[:, 5], x[:, 6] / 2]) for s, x in full.items()}
        self.at(-1, half, spy); self.assertEqual(self.h.view()["closed"], []); self.assertLess(abs(self.h.view()["open"][0]["now"]), .02)

    def test_too_few_prices_does_nothing(self):
        self.h.data = dict(list(self.full.items())[:50]); self.h.spy = self.spy
        with self.assertRaises(RuntimeError): self.h.step(H.opens(self.spy[-1, 0]) + 27000)
        self.assertIsNone(self.h.done)

    def test_spreads_only_in_market_hours_and_only_the_same_company(self):
        self.h.data = self.full; p = self.full["S1"][-1, 6]; q = {"S1": {"bid": p * .999, "ask": p}, "S2": {"bid": 1.0, "ask": 1.001}}; t = H.opens(D0) + 3600
        for _ in range(25): self.h.quotes(q, t)
        self.assertEqual(set(self.h.costs()), {"S1"}); self.assertAlmostEqual(self.h.costs()["S1"], .001, places=6); self.h.quotes({"S3": {"bid": 1, "ask": 1.1}}, H.opens(D0) - 3600); self.assertEqual(len(self.h.costs()), 1)

    def test_dips_just_after_results_are_left_out(self):
        day = lambda k: H.iso(self.spy[k, 0]); f = lambda at, form="8-K", items="2.02,9.01": {"form": [form], "items": [items], "acceptanceDateTime": [at]}
        self.assertEqual(H.reacts(f(day(-3) + "T21:30:00.000Z")), [self.spy[-3, 0] + 1]); self.assertEqual(H.reacts(f(day(-3) + "T12:00:00.000Z")), [self.spy[-3, 0]]); self.assertEqual(H.reacts(f(day(-3) + "T12:00:00.000Z", items="5.02")), [])
        def ask(filing):
            class R:
                def raise_for_status(s): pass
                def json(s): return {"filings": {"recent": filing}}
            self.h.spy = self.spy
            with mock.patch.object(H.httpx, "get", return_value=R()), mock.patch.dict(H.CIK, {"S117": 1}): return self.h.fresh_results("S117", self.spy[-1, 0])
        self.assertTrue(ask(f(day(-1) + "T12:00:00.000Z"))); self.assertTrue(ask(f(day(-3) + "T12:00:00.000Z"))); self.assertFalse(ask(f(day(-4) + "T12:00:00.000Z"))); self.assertTrue(ask(f(day(-4) + "T21:30:00.000Z")))
        with mock.patch.object(H.httpx, "get", side_effect=OSError), mock.patch.dict(H.CIK, {"S117": 1}): self.assertIsNone(self.h.fresh_results("S117", self.spy[-1, 0]))
        with mock.patch.object(self.h, "fresh_results", side_effect=lambda s, d: s == "S117"): self.at(-1)
        v = self.h.view(); self.assertEqual(([p["s"] for p in v["picks"]], [p["s"] for p in v["left"]]), (["S118"], ["S117"]))

    def test_countries_are_kept_apart(self):
        jp = H.Shares(self.db, "JP"); self.assertEqual(jp.names["7203.T"], "Toyota Motor"); self.at(-1); full, spy = self.more([(1.0, .99, 1.0)]); self.at(-1, full, spy)
        self.assertEqual((self.h.short()["open"], jp.short()["open"], len(jp.view()["open"]), jp.view()["slots"]), (2, 0, 0, 10)); self.assertIsNone(H.Shares(self.db, "JP").done); self.assertIsNotNone(H.Shares(self.db).done)
        self.assertNotIn("UK", H.REGIONS); fri = D0 + 4; self.assertEqual(H.last_done(H.opens(fri, "JP") + 8 * 3600, "JP"), fri); self.assertLess(H.opens(fri, "JP"), H.opens(fri, "DE")); self.assertLess(H.opens(fri, "DE"), H.opens(fri))
        for k in H.WORLD: self.assertGreater(H.REGIONS[k]["test"]["b"]["year"], 0)

    def test_shares_with_a_day_the_index_lacks(self):
        full, spy = self.more([(1.0, .99, 1.0)]); got = {**full, "SPY": self.spy}
        class R:
            def __init__(s, k): s.k = k
            def raise_for_status(s): pass
            def json(s): return s.k
        class K:
            async def get(s, u, **k): return R(u.split("/chart/")[1].split("?")[0])
        real = asyncio.sleep
        with mock.patch.object(H, "parse", side_effect=lambda k: got[k]), mock.patch.object(H.asyncio, "sleep", lambda *_: real(0)): asyncio.run(self.h.refresh(K(), H.opens(spy[-1, 0]) + 30 * 3600))
        self.assertIsNone(self.h.error); self.assertEqual((self.h.done, len(self.h.next["list"])), (self.spy[-1, 0], 2))

    def test_old_table_gains_the_country_column(self):
        f = tempfile.mktemp(suffix=".db"); db = lambda: sqlite3.connect(f)
        with db() as c:
            c.execute("CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT)")
            c.execute("CREATE TABLE scanner_shares(id INTEGER PRIMARY KEY AUTOINCREMENT, sym TEXT, made REAL, signal INTEGER, day INTEGER, entry REAL, stop REAL, cost REAL, rsi REAL, year REAL, age INTEGER DEFAULT 0, selling INTEGER DEFAULT 0, live REAL DEFAULT 0, status TEXT DEFAULT 'OPEN', closed INTEGER, how TEXT, ret REAL)")
            c.execute("INSERT INTO scanner_shares(sym,day,entry,stop,cost) VALUES('S1',20000,10,.9,.0015)")
        self.assertEqual(H.Shares(db).short()["open"], 1); self.assertEqual(H.Shares(db, "DE").short()["open"], 0)

    def test_last_finished_session(self):
        fri = D0 + 4; self.assertEqual(H.last_done(H.opens(fri) + 3600), fri - 1); self.assertEqual(H.last_done(H.opens(fri) + 7 * 3600), fri); self.assertEqual(H.last_done(H.opens(D0 + 6)), fri); self.assertEqual(H.last_done(H.opens(D0 + 7) + 60), fri)

    def test_holiday_costs_one_request(self):
        self.at(-1); self.h.data = self.full; calls = []
        class C:
            async def get(s, u, **k): calls.append(u); raise ValueError
        async def go():
            with mock.patch.object(H, "parse", return_value=self.spy), mock.patch.object(H, "last_done", return_value=int(self.spy[-1, 0]) + 1):
                class R:
                    def raise_for_status(s): pass
                    def json(s): return {}
                class K:
                    async def get(s, u, **k): calls.append(u); return R()
                await self.h.refresh(K(), H.opens(self.spy[-1, 0]) + 30 * 3600)
        asyncio.run(go()); self.assertEqual(len(calls), 1); self.assertIsNone(self.h.error); self.assertFalse(self.h.busy)


if __name__ == "__main__": unittest.main()
