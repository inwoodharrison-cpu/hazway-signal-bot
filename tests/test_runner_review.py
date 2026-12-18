import datetime as dt, pathlib, sqlite3, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import paper_lineup as PL, review, strategies as SG


class Runner(unittest.TestCase):
    def test_focus_targets(self):
        name = PL.FOCUS[1]
        old = SG.ALL
        SG.ALL = {name: (lambda c, **kw: [SG.make(1, "BUY", 4000, 3994), SG.make(2, "SELL", 4000, 4006)], {}, 5)}
        try:
            s = SG.signals(name, [{"time": i*300, "open": 4000., "high": 4001., "low": 3999., "close": 4000.} for i in range(12)])
        finally:
            SG.ALL = old
        self.assertEqual([(x["tp1"], x["tp2"]) for x in s], [(4012, 4030), (3988, 3970)])

    def test_r(self):
        self.assertAlmostEqual(PL.r_of("TP2", "STRATEGY DIRECT · " + PL.FOCUS[0]), 13.6667, 3)
        self.assertEqual(PL.r_of("TP2", "x Hazway SDP 5m (swing 7)"), 4.0)
        self.assertEqual(PL.r_of("TP2", "x London breakout 15m (midpoint stop)"), 3.5)
        self.assertEqual(PL.r_of("EOD", "x", 1.25), 1.25)
        self.assertEqual(PL.r_of("TP2", "TradingView"), 2.5)
        self.assertEqual(PL.r_of("BE", "x Hazway SDP 5m (swing 7)"), 1.0)
        self.assertEqual(PL.r_of("BE", PL.FOCUS[0]), 0.0)

    def test_review(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, setup, status, received, side, entry, sl, raw, upd_bar, r_out)")
        now = dt.datetime(2026, 12, 18, 12, tzinfo=dt.timezone.utc)
        for _ in range(11):
            con.execute("INSERT INTO signals(setup,status,received,side,entry,sl,raw) VALUES(?,?,?,?,?,?,?)", (PL.FOCUS[1], "SL", "2026-12-17T08:00:00+00:00", "BUY", 4000, 3980, '{"rating":8}'))
        out = review.build(con, now)
        rows = {r["name"]: r for r in out["rows"]}
        self.assertEqual(rows["London Breakout"]["state"], "flag")
        self.assertEqual(rows["Donchian"]["state"], "wait")
        self.assertEqual(len(out["losses"]), 11)
