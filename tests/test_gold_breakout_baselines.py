import datetime as dt
import unittest
import numpy as np
from tools import gold_breakout_baselines as G, gold_entry_replay as E

MON=dt.datetime(2026,11,9,0,tzinfo=dt.timezone.utc).timestamp()


class Baselines(unittest.TestCase):
    def test_swing_waits_until_right_confirmation_precedes_signal(self):
        h=np.array([100.]*50);l=h-1
        h[21]=110.
        # Pivot at 21 needs 22,23 completed, strictly before signal 24.
        self.assertIsNone(G.confirmed_levels(h,l,23)[0])
        self.assertEqual(G.confirmed_levels(h,l,24)[0],110.)
        h[24:]=999
        self.assertEqual(G.confirmed_levels(h,l,24)[0],110.)
        h[22]=110
        self.assertIsNone(G.confirmed_levels(h,l,24)[0]) # no equal-high ambiguity

    def test_reference_seed_parity_and_causal_prefix(self):
        t=np.arange(200)*900+MON
        c=100+np.sin(np.arange(200)/3)*2+np.arange(200)*.03
        c[80]+=6;c[130]-=7
        b=np.c_[t,c-.1,c+.3,c-.3,c,np.ones(len(t))]
        old=list(E.seeds(b))
        self.assertTrue(old)
        self.assertEqual(old,list(G.seeds(b,15,"rolling_high_low",10.)))
        for kind in G.KINDS:
            prefix=list(G.seeds(b[:140],15,kind,10.))
            self.assertTrue(prefix)
            self.assertEqual(prefix,[x for x in G.seeds(b,15,kind,10.) if x[0]<140])
            gap=np.delete(b,79,axis=0)
            self.assertFalse(any(x[1]["setup_at"]==t[80]+900 for x in G.seeds(gap,15,kind,10.)))

    def test_spread_stop_first_and_missing_path(self):
        a=np.array([[MON,100,123,88,100,1],
                    [MON+60,100,101,99,100,1]],float)
        g={"side":"BUY"}
        r=G.stats(a,[(0,100.225,g)],MON,MON+120)
        self.assertEqual(r["resolved"],1)
        self.assertEqual(r["net_R_resolved"],-1.005)
        # Target after split must not appear in previous segment, and gap is
        # unresolved, not a later target or artificially free position slot.
        a=np.array([[MON,100,101,99,100,1],
                    [MON+60,100,121,99,120,1]],float)
        r=G.stats(a,[(0,100.225,g)],MON,MON+60)
        self.assertEqual((r["resolved"],r["unresolved_reasons"]["data_end"]),(0,1))
        a[1,0]+=60
        r=G.stats(a,[(0,100.225,g)],MON,MON+180)
        self.assertEqual((r["resolved"],r["unresolved_reasons"]["data_gap"]),(0,1))
        self.assertFalse(r["complete_outcomes"])

if __name__=="__main__":
    unittest.main()
