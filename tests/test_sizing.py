import os, sqlite3, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import book as B, sizing


class Sizing(unittest.TestCase):
    def test_size_ignores_rank_and_cuts_when_record_is_missing(self):
        rules = {"risk_pct": 0.5, "daily_stop_pct": 2}
        blank = sizing.size_factor({"ready": False, "pct": None}, 0, 0, rules)
        self.assertEqual(blank["size"], 0.5)
        strong = sizing.size_factor({"ready": True, "pct": 72, "avg": 0.22}, 0, 0, rules)
        self.assertEqual(strong["size"], 1)
        drawn = sizing.size_factor({"ready": True, "pct": 72, "avg": 0.22}, -3.2, 0, rules)
        self.assertLess(drawn["size"], strong["size"])
        self.assertGreaterEqual(drawn["size"], 0.15)

    def test_thin_touch_and_unknown_depth(self):
        self.assertIsNone(sizing.thin({"venue": "oanda", "depth": None}))
        self.assertEqual(sizing.thin({"venue": "kraken", "depth": 0.2}), "thin book at the touch")
        routed = sizing.route("BTCUSD", "BUY", {"source": "kraken", "bid": 10, "ask": 10.2, "bid_size": 4, "ask_size": 1},
                              {"symbols": {"BTCUSD": {"bid": 10, "ask": 10.1, "bid_size": 9, "ask_size": 8}}})
        self.assertEqual(routed["venue"], "mt5")
        self.assertEqual(routed["fill"], "mt5")
        skip = sizing.route("BTCUSD", "BUY", {"source": "kraken", "bid": 10, "ask": 10.05, "bid_size": 40, "ask_size": 40},
                            {"symbols": {"BTCUSD": {"bid": 10, "ask": 10.2, "bid_size": 1, "ask_size": 1}}})
        self.assertEqual(skip["venue"], "kraken")
        self.assertIn("cannot leave on the feed", skip["skip"])

    def test_adverse_needs_a_move_against_the_side(self):
        hist = [(1, 100), (2, 99.9), (3, 99.5)]
        self.assertIsNotNone(sizing.adverse("BUY", 1.0, hist))
        self.assertIsNone(sizing.adverse("SELL", 1.0, hist))
        self.assertIsNone(sizing.adverse("BUY", 1.0, [(1, 100), (2, 100.01)]))

    def test_decay_flags_a_weaker_recent_run(self):
        fd, path = tempfile.mkstemp(); os.close(fd)
        def db():
            con = sqlite3.connect(path); con.row_factory = sqlite3.Row; return con
        B.init(db)
        with db() as con:
            for i, r in enumerate([0.4] * 10 + [-0.2] * 10):
                con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,score,entry,stop,target,rr,level,spread,source,origin,close_by,last_bar,status,r,closed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (i, "EURUSD", "BUY", "TREND UP", 80, 1, 0.9, 1.2, 2, 1, 0.0001, "oanda", "scanner", i + 10, i, "TARGET" if r > 0 else "STOP", r, i + 1))
        got = sizing.decay(db)
        self.assertEqual(got[0]["setup"], "TREND UP")
        os.unlink(path)

    def test_thin_book_stops_at_code_checks(self):
        fd, path = tempfile.mkstemp(); os.close(fd)
        def db():
            con = sqlite3.connect(path); con.row_factory = sqlite3.Row; return con
        B.init(db)
        card = {"sym": "EURUSD", "side": "BUY", "strength": 80, "plan": {"side": "BUY", "tag": "PULLBACK", "ready": True, "wait": None, "held": True, "level": 99, "entry": 100, "stop": 98, "target": 106, "rr": 3, "problem": None},
                "origin": "scanner", "source": "oanda", "spread": .1, "spread_atr": .03, "held": None, "verify": None, "live": True, "thin": "thin book at the touch"}
        ctx = {"rules": B.rules(), "bridge": None, "active": [], "gold_open": False, "gold_limit": None, "corr": lambda a, b: 0, "paused": False, "in_flight": 0, "proof": {}, "signal_proof": {}}
        v = B.run_gates(card, ctx)
        self.assertEqual((v["gate"], v["pass"], v["why"]), (2, False, "thin book at the touch"))
        os.unlink(path)

    def test_oanda_quote_keeps_touch_size(self):
        from scanner import sources as SRC
        q = SRC.parse_oanda_prices({"prices": [{"instrument": "EUR_USD", "time": "2026-12-23T15:00:00.123456789Z", "status": "tradeable",
                                                "bids": [{"price": "1.1", "liquidity": 2500000}], "asks": [{"price": "1.1002", "liquidity": 1800000}]}]})
        self.assertEqual(q["EUR_USD"]["bid_size"], 2500000)
        self.assertEqual(q["EUR_USD"]["ask_size"], 1800000)

    def test_confidence_is_blank_until_thirty_closed_trades(self):
        fd, path = tempfile.mkstemp(); os.close(fd)
        def db():
            con = sqlite3.connect(path); con.row_factory = sqlite3.Row; return con
        B.init(db)
        got = sizing.confidence(db, "PULLBACK")
        self.assertFalse(got["ready"])
        os.unlink(path)
