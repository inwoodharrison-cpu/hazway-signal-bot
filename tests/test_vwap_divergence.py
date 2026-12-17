import os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import strategies as SG

def candles(n=2500, seed=7):
    r = random.Random(seed); px = 3600.0; out = []
    for i in range(n):
        o = px; px += r.gauss(0, 2.2)
        out.append(dict(time=1_750_000_200 + i * 300, open=o, high=max(o, px) + r.random() * 1.5, low=min(o, px) - r.random() * 1.5, close=px))
    return out

class NewStrategies(unittest.TestCase):
    def check(self, f):
        c = candles(); full = f(c)
        self.assertTrue(full)
        for cut in (900, 1600, 2100):
            last = c[cut - 1]["time"]
            self.assertEqual(f(c[:cut]), [s for s in full if s["time"] <= last])
        for s in full:
            self.assertTrue(s["sl"] < s["entry"] < s["tp1"] if s["side"] == "BUY" else s["tp1"] < s["entry"] < s["sl"])
    def test_vwap_no_lookahead(self): self.check(SG.vwap_pullback)
    def test_divergence_no_lookahead(self): self.check(SG.rsi_divergence)
    def test_registered(self):
        for name in ("VWAP pullback 5m", "VWAP pullback 15m", "RSI divergence 5m", "RSI divergence 15m"):
            self.assertIn(name, SG.LINEUP); self.assertTrue(SG.describe(name))

if __name__ == "__main__": unittest.main()
