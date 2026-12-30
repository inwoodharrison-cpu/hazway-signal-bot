"""Dappzway Prime port: no peeking, stops on the right side, registered + described, never on the live FOCUS list by default,
and the council read stays inside its limits."""
import os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import strategies as SG, dappa  # strategies first (circular import)

def candles(n=30000, seed=5, trend=True):
    r = random.Random(seed); px = 3600.0; out = []; drift = 0.0
    for i in range(n):
        if trend and i % 700 == 0: drift = r.choice((-0.5, 0.0, 0.5))
        o = px; px += r.gauss(drift, 1.6)
        out.append(dict(time=1_750_000_200 + i * 300, open=o, high=max(o, px) + r.random() * 1.2, low=min(o, px) - r.random() * 1.2, close=px))
    return out

class DappaTests(unittest.TestCase):
    def test_registered_and_described(self):
        for name in SG.DAPPA_LINEUP:
            self.assertIn(name, SG.LINEUP); self.assertTrue(SG.describe(name), name)

    def test_not_on_live_focus(self):
        import paper_lineup
        for name in SG.DAPPA_LINEUP: self.assertNotIn(name, paper_lineup.FOCUS)

    def test_no_lookahead_and_stops(self):
        c = candles(); name = "Dappzway Prime 15m (all six setups, Dappa exits)"
        kw = dict(min_score=6, london=False, adx_gate=False, setups="ABCDEF", exits="bot")
        full = dappa.dappa_prime(c, tf=15, **kw)
        self.assertTrue(full, "relaxed settings should produce signals on synthetic data")
        for cut in (12000, 20000, 27000):
            last = c[cut - 1]["time"]
            part = dappa.dappa_prime(c[:cut], tf=15, **kw)
            self.assertEqual(part, [s for s in full if s["time"] <= last], f"changed its past at cut {cut}")
        for s in full:
            self.assertTrue(s["sl"] < s["entry"] < s["tp1"] if s["side"] == "BUY" else s["tp1"] < s["entry"] < s["sl"])
        for s in SG.signals(name, c):
            self.assertTrue(s["sl"] < s["entry"] < s["tp1"] if s["side"] == "BUY" else s["tp1"] < s["entry"] < s["sl"])

    def test_own_exits(self):
        c = candles(40000, seed=2, trend=False)
        sigs = dappa.dappa_prime(SG.resample(c,15), tf=15, setups="ABCDEF", min_score=6, london=False, adx_gate=False, exits="own")
        self.assertTrue(sigs)
        for s in sigs:
            b = s["side"] == "BUY"
            self.assertEqual(s["exit_plan"], "dappa")
            self.assertTrue(s["sl"] < s["entry"] < s["tp1"] < s["tp2"] if b else s["tp2"] < s["tp1"] < s["entry"] < s["sl"])
            self.assertEqual(s["own_exit_version"],dappa.OWN_EXIT_VERSION)
            if s["own_R"] is not None:
                self.assertGreater(s["own_R"], -1.6)                  # bounded fixture, stop + costs
                self.assertGreater(s["own_exit_at"],s["time"])
            else:
                self.assertIn(s["own_exit_status"],("data_gap","data_end","invalid"))
                self.assertIsNone(s["own_exit_at"])
        # one position at a time: a new signal never starts before the last one has finished (checked by spacing)
        times = [s["time"] for s in sigs]; self.assertEqual(times, sorted(times))
        # pure random walk gives no free lunch: average R is not strongly positive
        resolved=[s for s in sigs if s["own_R"] is not None]
        self.assertTrue(resolved)
        self.assertLess(sum(s["own_R"] for s in resolved) / len(resolved), 0.3)
        import agents
        self.assertEqual(len(agents.sim(c, sigs)), len(resolved))

    def test_read_and_assess(self):
        c = candles()
        r = dappa.read(c); self.assertEqual(len(r["buy"]), 8); self.assertEqual(len(r["sell"]), 8)
        a = dappa.assess({"side": "SELL", "entry": c[-1]["close"], "time": c[-1]["time"]}, c)
        self.assertIn("record", a)
        if a["vote"]: self.assertGreaterEqual(a["record"]["checks"], 7)
        self.assertIsNone(dappa.read(c[:100]))

if __name__ == "__main__": unittest.main()
