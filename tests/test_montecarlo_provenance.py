"""The Monte Carlo display is a fixed-return shuffle, never a trade gate."""
import unittest
from unittest.mock import patch
import numpy as np
import smc
import agents
import strategies as SG

class MonteCarloProvenance(unittest.TestCase):
    def test_initial_peak_included(self):
        out=smc.monte_carlo([-1]*8,runs=20)
        self.assertEqual((out["dd95_R"],out["streak95"]),(8.,8))
        self.assertEqual((out["sample_n"],out["runs"],out["version"]),(8,20,smc.MC_VERSION))
        self.assertEqual(smc.monte_carlo([1]*8,runs=20)["dd95_R"],0.)
        self.assertIn("not a portfolio",out["scope"])
        self.assertIn("independent holdout",out["scope"])

    def test_matches_reference_nearest_rank_and_zero_baseline(self):
        rs=[-1,2,-1,-1,3,-1,0,1]
        seed=47; runs=39; rng=np.random.default_rng(seed); dds=[]; streaks=[]
        for _ in range(runs):
            peak=eq=dd=streak=max_streak=0
            for v in rng.permutation(rs):
                eq+=v;peak=max(peak,eq);dd=max(dd,peak-eq)
                streak=streak+1 if v<0 else 0
                max_streak=max(max_streak,streak)
            dds.append(dd);streaks.append(max_streak)
        rank=(95*runs+99)//100-1
        out=smc.monte_carlo(rs,runs,seed)
        self.assertEqual(out["dd95_R"],sorted(dds)[rank])
        self.assertEqual(out["streak95"],sorted(streaks)[rank])
        self.assertEqual(out,smc.monte_carlo(rs,runs,seed))

    def test_invalid_data_not_silently_filtered(self):
        for rows in ([],[-1]*7,[-1]*8+[float("nan")],[-1]*8+[float("inf")],[[1]]*8,[-1]*8+["bad"]):
            self.assertIsNone(smc.monte_carlo(rows))
        self.assertIsNone(smc.monte_carlo([-1]*8,runs=0))

    def test_report_version_and_no_mode_or_qualification_effect(self):
        b=[dict(time=1800000000,open=100,high=101,low=99,close=100)]
        rs=[(-1,1800000000)]*8
        with patch.object(SG,"tf_of",return_value=5),patch.object(SG,"signals",return_value=[]),patch.object(agents,"sim",return_value=rs):
            result=agents.test_variant("test",b,1800000000)
            with patch.object(smc,"monte_carlo",return_value=None):
                unavailable=agents.test_variant("test",b,1800000000)
        self.assertEqual(result["mc_dd95_R"],8.)
        self.assertEqual(result["mc_evidence"]["version"],smc.MC_VERSION)
        self.assertIsNone(unavailable["mc_evidence"])
        for k in ("entry","qualified","total_R","market_R","fib_R","sessions"):
            self.assertEqual(result[k],unavailable[k])

    def test_explanation_hides_legacy_and_labels_current(self):
        row=dict(strategy="fixture", trades=8,win_rate=.5,total_R=2.,entry="market",mc_dd95_R=7.,mc_streak95=4)
        with patch.object(agents,"vault_ok",return_value=False):
            out=agents.build_why("fixture",{"side":"BUY","entry":100},{},{"leaderboard":{"rows":[row]}})
            self.assertNotIn("mc",out)
            row["mc_evidence"]={"version":smc.MC_VERSION}
            current=agents.build_why("fixture",{"side":"BUY","entry":100},{},{"leaderboard":{"rows":[row]}})
            self.assertIn("not a forecast",current["mc"])
            self.assertNotIn("worst likely",current["mc"])
