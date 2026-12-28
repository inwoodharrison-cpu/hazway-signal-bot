import unittest
from scanner import book as B
from scanner.service import gold_state, gold_lists


class GoldModeTests(unittest.TestCase):
    def test_only_gold_can_trade(self):
        ctx = {"rules": B.rules(), "gold_mode": True}
        self.assertEqual(B.risk_block({"sym": "EURUSD", "side": "BUY", "origin": "scanner"}, ctx), "Gold mode is on")

    def test_scan_is_cut_to_gold(self):
        class M: group = "METALS"
        card = lambda s: {"sym": s}
        s = {"markets": {"XAUUSD": M(), "EURUSD": M()}, "score": {"XAUUSD": 1, "EURUSD": 2}, "paths": {"XAUUSD": [1], "EURUSD": [2]},
             "rank": {"order": ["EURUSD", "XAUUSD"], "longs": ["EURUSD"], "shorts": ["XAUUSD"], "dropped": {"EURUSD": "x"}},
             "cards": [card("EURUSD"), card("XAUUSD")], "rest": [card("EURUSD")], "missing": ["EURUSD"]}
        g = gold_state(s)
        self.assertEqual((list(g["markets"]), g["rank"]["order"], g["rank"]["longs"], [c["sym"] for c in g["cards"]], g["rest"]), (["XAUUSD"], ["XAUUSD"], [], ["XAUUSD"], []))

    def test_other_open_trades_are_counted(self):
        base = {"paper_open": [{"s": "XAUUSD"}, {"s": "EURUSD"}]}
        gold_lists(base); gold_lists(base)
        self.assertEqual((base["other_open"], len(base["paper_open"])), (1, 1))
