import unittest
from scanner import liquidity_entry as L

class SweepTests(unittest.TestCase):
    def setUp(self):
        self.prior=[(i*300,100,102,98,100,1) for i in range(12)]
        self.up=(3600,101,104,99,101,1)
        self.down=(3600,99,101,96,99,1)
    def test_no_chasing_high_or_low(self):
        for row,side in ((self.up,"BUY"),(self.down,"SELL")):
            self.assertIn("avoid chasing",L.state(self.prior+[row],side,3900)[0])
    def test_reverse_requires_next_confirmed_close(self):
        for row,side,confirm in ((self.up,"SELL",(3900,101,101.5,97.5,98,1)),(self.down,"BUY",(3900,99,103,98.5,102,1))):
            self.assertIn("follow-through",L.state(self.prior+[row],side,3900)[0])
            self.assertIsNone(L.state(self.prior+[row,confirm],side,4199)[1])
            reason,sw=L.state(self.prior+[row,confirm],side,4200)
            self.assertIsNone(reason);self.assertEqual(sw["side"],side)
    def test_real_breakout_not_sweep(self):
        self.assertEqual(L.state(self.prior+[(3600,101,104,99,103,1)],"BUY",3900),(None,None))
    def test_two_sided_ambiguous(self):
        self.assertIn("Two-sided",L.state(self.prior+[(3600,100,104,96,100,1)],"BUY",3900)[0])
    def test_genuine_later_breakout_clears(self):
        self.assertEqual(L.state(self.prior+[self.up,(3900,101,105,100,104,1)],"BUY",4200),(None,None))
    def test_no_incomplete_candle_or_stale_sweep(self):
        self.assertEqual(L.state(self.prior+[self.up],"BUY",3899),(None,None))
        self.assertEqual(L.state(self.prior+[self.up],"BUY",4900),(None,None))
    def test_unconfirmed_intrabar_break_then_confirmed(self):
        rows=self.prior+[(3600,100,102,98,101,1)]
        self.assertIn("possible liquidity sweep",L.hold({5:rows},"BUY",3901,103))
        rows.append((3900,101,104,100,103,1))
        self.assertIsNone(L.hold({5:rows},"BUY",4201,105))
    def test_existing_confirmed_strategy_can_take_opposite_reclaim(self):
        self.assertIsNone(L.hold({5:self.prior+[self.up]},"SELL",3900,101))
        self.assertIsNone(L.hold({5:self.prior+[self.down]},"BUY",3900,99))
        self.assertIn("follow-through",L.state(self.prior+[self.up],"SELL",3900)[0])
