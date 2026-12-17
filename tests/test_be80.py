import datetime as dt, unittest
import signal_tracking as T
import paper_lineup as PL

import os
from unittest import mock
T0 = T.BE_ACTIVE_FROM + 600

def run(side, moves, t0=T0, **extra):
    s = 1 if side == "BUY" else -1
    sig = {"received": dt.datetime.fromtimestamp(t0 + 10, dt.timezone.utc).isoformat(), "side": side,
           "entry": 4000.0, "sl": 4000 - 9*s, "tp1": 4000 + 18*s, "tp2": 4000 + 27*s,
           "status": "OPEN", "tracking_version": T.VERSION, "upd_bar": None, **extra}
    bars = [dict(time=t0, open=4000, high=4000.5, low=3999.5, close=4000)]
    for i, (worst, best) in enumerate(moves, 1):
        a, b = 4000 + worst*s, 4000 + best*s
        bars.append(dict(time=t0 + 60*i, open=a, high=max(a, b), low=min(a, b), close=a))
    return T.evaluate(sig, bars, t0 + 60*len(bars) + 1)

class BE80(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {'HAZWAY_BE80': '1'}); p.start(); self.addCleanup(p.stop)
    def test_both_sides(self):
        for side in ("BUY", "SELL"):
            self.assertEqual(run(side, [(1, 8.5), (-.5, 3)])["status"], "BE0")
    def test_under_80_keeps_original_stop(self):
        self.assertNotIn("status", run("BUY", [(1, 7.9), (-.5, 3)]))
        self.assertEqual(run("BUY", [(1, 7.9), (-9.5, 3)])["status"], "SL")
    def test_tp1_still_works(self):
        self.assertEqual(run("BUY", [(1, 9), (5, 19)])["status"], "TP1")
    def test_not_retroactive(self):
        self.assertNotIn("status", run("BUY", [(1, 9), (-.5, 3)], t0=T.BE_ACTIVE_FROM - 86400))
    def test_persisted(self):
        self.assertEqual(run("BUY", [(-.5, 3)], be80_bar=T0)["status"], "BE0")
    def test_scratch_is_zero_r(self):
        self.assertEqual(PL.r_of("BE0"), 0)

if __name__ == "__main__": unittest.main()
