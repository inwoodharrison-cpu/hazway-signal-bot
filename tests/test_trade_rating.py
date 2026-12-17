import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trade_rating as TR
from test_confluence import trend

def sig(c, side, support=95, agree=3):
    names = ["structure", "liquidity", "smc", "atlas"][:agree]
    return {"side": side, "time": c[-1]["time"], "council": {"support": support,
            "votes": [{"agent": a, "dir": side, "conf": 70} for a in names]}}

class Rating(unittest.TestCase):
    def test_best_case(self):
        c = trend(.6); self.assertEqual(TR.rate(sig(c, "BUY"), c), 10)
    def test_against_trend_is_low(self):
        c = trend(.6); self.assertLessEqual(TR.rate(sig(c, "SELL"), c), 4)
    def test_weaker_team_lowers_it(self):
        c = trend(.6); self.assertLess(TR.rate(sig(c, "BUY", 76, 2), c), TR.rate(sig(c, "BUY"), c))
    def test_no_evidence_no_number(self):
        c = trend(.6, 200); self.assertIsNone(TR.rate(sig(c, "BUY"), c))
        c = trend(.6); self.assertIsNone(TR.rate({"side": "BUY", "time": c[-1]["time"]}, c))

if __name__ == "__main__": unittest.main()
