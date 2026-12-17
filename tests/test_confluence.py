import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import confluence, strong_policy as SP

def trend(step, n=1500):
    out = []; px = 3600.0; t0 = 1_750_003_200
    for i in range(n):
        o = px; px += step
        out.append(dict(time=t0 + i * 300, open=o, high=max(o, px) + .2, low=min(o, px) - .2, close=px))
    return out

class Confluence(unittest.TestCase):
    def sig(self, c, side): return {"side": side, "time": c[-1]["time"]}
    def test_fires_with_the_trend(self):
        for step, side in ((.6, "BUY"), (-.6, "SELL")):
            c = trend(step); self.assertEqual(confluence.vote(self.sig(c, side), c)["dir"], side)
    def test_silent_against_the_trend(self):
        c = trend(.6); self.assertIsNone(confluence.vote(self.sig(c, "SELL"), c))
    def test_silent_without_history(self):
        c = trend(.6, 200); self.assertIsNone(confluence.vote(self.sig(c, "BUY"), c))
    def test_ignores_future_candles(self):
        c = trend(.6); future = c + [dict(time=c[-1]["time"] + 300 * (i + 1), open=1, high=2, low=.5, close=1) for i in range(300)]
        self.assertEqual(confluence.vote(self.sig(c, "BUY"), c), confluence.vote(self.sig(c, "BUY"), future))
    def test_counts_as_one_technical_agreement_but_still_needs_a_location(self):
        cv = {"agent": "confluence", "dir": "BUY", "conf": 70, "veto": False}
        risk = {"agent": "risk", "dir": "NEUTRAL", "conf": 0, "veto": False}
        liq = {"agent": "liquidity", "dir": "BUY", "conf": 70, "veto": False}
        d = {"verdict": "TAKE", "support": 90}
        self.assertFalse(SP.strong_review({"side": "BUY"}, [risk, cv], d, 9, 8)["approved"])
        self.assertTrue(SP.strong_review({"side": "BUY"}, [risk, cv, liq], d, 9, 8)["approved"])

if __name__ == "__main__": unittest.main()
