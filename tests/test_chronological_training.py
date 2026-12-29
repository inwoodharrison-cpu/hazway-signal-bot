"""Replay must respect the frozen paper-mode configuration."""
import unittest
from unittest.mock import patch, Mock
import chronological_training as CT
import strategies as SG

class PaperCapReplay(unittest.TestCase):
    def run_replay(self, cap):
        strategy=next(n for n,v in SG.LINEUP.items() if v[2]==5)
        # A real closed-minute prefix, at a non-thin-hour UTC time.
        start=12*3600
        rows=[dict(time=t,open=2000,high=2001,low=1999,close=2000)
              for t in range(start-45*300,start+600,60)]
        sig=dict(strat=strategy,side="BUY",tf=5,risk_pips=80,
                 time=start,entry=2000,sl=1992,tp1=2016,tp2=2024)
        seen=[]
        def collect(sig,ctx):
            seen.append(ctx["risk_block"])
            return {}
        with patch("smc.structure",return_value={}),patch("smc.liquidity",return_value={}),patch("smc.smc",return_value={}),patch("council.regime",return_value={}),patch("council.collect",side_effect=collect),patch("council.decide",return_value={"support":1}),patch("chronological_training.strong_review",return_value={"approved":False,"reasons":[]}),patch("execution_plan.review",return_value={"state":"reviewed","flags":[]}):
            report=CT.simulate(rows,start,start+600,{"before_session":True,"settings":{"by_session":{"LONDON":[strategy]},"max_per_day":cap}},Mock(return_value=(8,{})),Mock(side_effect=[[sig],[]]))
        self.assertGreater(report["checkpoints"],0)
        self.assertEqual(report["cases"],1)
        return seen

    def test_frozen_null_cap_is_unlimited(self):
        self.assertEqual(self.run_replay(None),[None])

    def test_explicit_legacy_cap_is_preserved(self):
        self.assertEqual(self.run_replay(0),["daily cap"])
