"""V7 indicator strategies: signals must never change when later bars are added (no peeking), and
every trade must have its stop on the right side of the entry."""
import os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import strategies as SG

def candles(n=4000, seed=11):
    r = random.Random(seed); px = 3600.0; out = []; drift = 0.0
    for i in range(n):
        if i % 300 == 0: drift = r.choice((-0.6, 0.0, 0.6))
        o = px; px += r.gauss(drift, 2.4)
        out.append(dict(time=1_750_000_200 + i * 300, open=o, high=max(o, px) + r.random() * 1.6, low=min(o, px) - r.random() * 1.6, close=px))
    return out

class V7Strategies(unittest.TestCase):
    def check(self, name):
        c = candles(); full = SG.signals(name, c)
        for cut in (1500, 2600, 3500):
            last = c[cut - 1]["time"]
            part = SG.signals(name, c[:cut])
            self.assertEqual(part, [s for s in full if s["time"] <= last], f"{name} changed its past at cut {cut}")
        for s in full:
            self.assertTrue(s["sl"] < s["entry"] < s["tp1"] if s["side"] == "BUY" else s["tp1"] < s["entry"] < s["sl"], name)
        return full

    def test_all_registered_and_described(self):
        for name in SG.V7_LINEUP:
            self.assertIn(name, SG.LINEUP); self.assertTrue(SG.describe(name), name)

    def test_no_lookahead(self):
        fired = 0
        for name in SG.V7_LINEUP:
            fired += bool(self.check(name))
        self.assertGreaterEqual(fired, 2, "V7 strategies should fire on random data")

if __name__ == "__main__": unittest.main()
