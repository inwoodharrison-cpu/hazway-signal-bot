import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import execution


class Execution(unittest.TestCase):
    def test_flow_against_a_buy(self):
        bars = {60: [(i, 10, 11, 9, 9.5, 100) for i in range(8)]}
        got = execution.flow(bars, None, "BUY")
        self.assertTrue(got["against"])
        self.assertFalse(execution.flow(bars, None, "SELL")["against"])

    def test_gap_needs_two_quotes(self):
        m = type("M", (), {"quote": {"bid": 10, "ask": 10.1, "mid": 10.05}, "source": "oanda"})()
        self.assertEqual(execution.gaps({"EURUSD": m}, None), [])
        got = execution.gaps({"EURUSD": m}, {"symbols": {"EURUSD": {"bid": 10.4, "ask": 10.5}}})
        self.assertEqual(got[0]["s"], "EURUSD")

    def test_heat_caps_correlated_risk(self):
        card = {"sym": "GBPUSD", "side": "BUY", "size": {"size": 1}}
        ctx = {"rules": {"risk_pct": 0.5}, "bridge": {"positions": [{"sym": "EURUSD", "side": "BUY"}, {"sym": "AUDUSD", "side": "BUY"}, {"sym": "NZDUSD", "side": "BUY"}]},
               "active": [], "paper_open": [],
               "corr": lambda a, b: 0.9}
        why = execution.heat(card, ctx)
        self.assertIn("portfolio heat", why)
        solo = execution.heat({"sym": "USDJPY", "side": "BUY", "size": {"size": 1}},
                              {"rules": {"risk_pct": 0.5}, "bridge": None, "active": [], "paper_open": [], "corr": lambda a, b: 0})
        self.assertIsNone(solo)

    def test_rescale_stays_inside_atr_limits(self):
        from scanner import engine as E
        plan = {"side": "BUY", "entry": 100, "stop": 99.0, "target": 102, "rr": 2, "atr": 1.0}
        quiet = {60: [(i, 100, 100.05, 99.95, 100, 1) for i in range(50)]}
        execution.rescale(plan, quiet)
        dist = abs(plan["entry"] - plan["stop"])
        self.assertGreaterEqual(dist, E.MIN_STOP_ATR * plan["atr"] - 1e-9)
        self.assertLessEqual(dist, E.MAX_STOP_ATR * plan["atr"] + 1e-9)
        wild = {60: [(i, 100, 104, 96, 101, 1) for i in range(50)]}
        plan2 = {"side": "BUY", "entry": 100, "stop": 99.0, "target": 102, "rr": 2, "atr": 1.0}
        start = plan2["stop"]
        got = execution.rescale(plan2, wild)
        dist2 = abs(plan2["entry"] - plan2["stop"])
        self.assertLessEqual(dist2, E.MAX_STOP_ATR * plan2["atr"] + 1e-9)
        if got["changed"]:
            self.assertNotEqual(plan2["stop"], start)

    def test_heat_stops_at_risk_caps_without_same_bet(self):
        from scanner import book as B
        card = {"sym": "GBPUSD", "side": "BUY", "strength": 80,
                "plan": {"side": "BUY", "tag": "PULLBACK", "ready": True, "wait": None, "held": True, "level": 99, "entry": 100, "stop": 98, "target": 106, "rr": 3, "problem": None},
                "origin": "scanner", "source": "oanda", "spread": .1, "spread_atr": .03, "held": None, "verify": None, "live": True,
                "size": {"size": 1}}
        # Manual exposures still consume portfolio heat without taking scanner slots.
        ctx = {"rules": B.rules(), "bridge": {"at": 1, "demo": True, "algo": True, "balance": 1000, "equity": 1000, "day_start": 1000,
                                             "positions": [{"sym": "EURUSD", "side": "BUY", "magic": 20270202, "comment": "HZS1"},
                                                           {"sym": "AUDUSD", "side": "BUY", "magic": 0, "comment": "manual"},
                                                           {"sym": "NZDUSD", "side": "BUY", "magic": 0, "comment": "manual"}],
                                             "symbols": {}, "login_hash": "abc", "hedging": True, "stop_latched": False},
               "active": [], "gold_open": False, "gold_limit": None, "corr": lambda a, b: 0.7, "paused": False, "in_flight": 0,
               "proof": {}, "signal_proof": {}, "paper_open": []}
        v = B.run_gates(card, ctx)
        self.assertEqual(v["gate"], 3)
        self.assertFalse(v["pass"])
        self.assertIn("portfolio heat", v["why"])

    def test_flow_against_stops_at_code_checks(self):
        from scanner import book as B
        card = {"sym": "EURUSD", "side": "BUY", "strength": 80,
                "plan": {"side": "BUY", "tag": "PULLBACK", "ready": True, "wait": None, "held": True, "level": 99, "entry": 100, "stop": 98, "target": 106, "rr": 3, "problem": None},
                "origin": "scanner", "source": "oanda", "spread": .1, "spread_atr": .03, "held": None, "verify": None, "live": True,
                "flow_block": "order flow is against this side"}
        ctx = {"rules": B.rules(), "bridge": None, "active": [], "gold_open": False, "gold_limit": None, "corr": lambda a, b: 0,
               "paused": False, "in_flight": 0, "proof": {}, "signal_proof": {}}
        v = B.run_gates(card, ctx)
        self.assertEqual((v["gate"], v["pass"], v["why"]), (2, False, "order flow is against this side"))
