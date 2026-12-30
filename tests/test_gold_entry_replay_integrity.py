"""Tests actual exploratory gold replay execution; no market or broker network."""
import unittest
from unittest.mock import patch
import numpy as np
from tools.gold_entry_replay import exit_trade, paired_exit_trade, paired_exit_evaluate, HOLD, SLIPPAGE

def candle(t, o=100, h=101, l=99, c=100):
    return (t,o,h,l,c,1)

class EntryReplayIntegrity(unittest.TestCase):
    def replay(self, rows, side="BUY", risk=6):
        with patch("tools.gold_entry_replay.B.friday_flatten_at", return_value=100000):
            return exit_trade(np.array(rows,float),{"side":side},0,100,risk,"2R")

    def test_missing_minute_does_not_award_later_target(self):
        result=self.replay([candle(600),candle(720,h=114)])
        self.assertEqual(result,{"status":"data_gap","blocked_until":600+HOLD})

    def test_missing_minute_does_not_award_later_stop(self):
        result=self.replay([candle(600),candle(720,l=90)])
        self.assertEqual(result["status"],"data_gap")
        self.assertNotIn("r",result)

    def test_end_of_dataset_is_unresolved(self):
        result=self.replay([candle(600),candle(660)])
        self.assertEqual(result,{"status":"data_end","blocked_until":600+HOLD})

    def test_contiguous_target_resolves(self):
        result=self.replay([candle(600),candle(660,h=114)])
        self.assertEqual(result["status"],"resolved")
        self.assertEqual(result["closed"],660)
        self.assertGreater(result["r"],1.9)

    def test_contiguous_ambiguous_bar_stops_first(self):
        result=self.replay([candle(600),candle(660,h=114,l=90)])
        self.assertEqual(result["status"],"resolved")
        self.assertLess(result["r"],-1)

    def test_sell_contiguous_target_resolves(self):
        result=self.replay([candle(600),candle(660,l=86)],side="SELL")
        self.assertEqual(result["status"],"resolved")
        self.assertGreater(result["r"],1.9)

    def test_gap_before_forced_flatten_stays_unknown(self):
        result=self.replay([candle(600),candle(600+HOLD)])
        self.assertEqual(result["status"],"data_gap")

class PairedExitIntegrity(unittest.TestCase):
    def replay(self, rows, policy):
        with patch("tools.gold_entry_replay.B.friday_flatten_at", return_value=100000):
            return paired_exit_trade(np.array(rows,float),{"side":"BUY"},0,100,6,policy)

    def test_partial_be_same_bar_is_conservative(self):
        result=self.replay([candle(600,h=107,l=99)],"partials_40_40_20")
        self.assertAlmostEqual(result,.4-SLIPPAGE/6)

    def test_partial_plan_does_not_award_outcome_over_gap(self):
        self.assertIsNone(self.replay([candle(600),candle(720,h=125)],"partials_40_40_20"))

    def test_full_four_target_ladder(self):
        result=self.replay([candle(600),candle(660,o=101,h=125,l=101,c=120)],"scanner_25x4")
        self.assertAlmostEqual(result,2.5-SLIPPAGE/6)

    def test_fixed_100_pip_trail_uses_previous_bar_and_gap_open(self):
        with patch("tools.gold_entry_replay.B.friday_flatten_at", return_value=100000):
            rows=np.array([candle(600,h=112,l=95,c=111),candle(660,o=101,h=102,l=101,c=101)],float)
            result=paired_exit_trade(rows,{"side":"BUY"},0,100,15,"scanner_25x4_trail100")
            # First bar has no TP1; its executable high raises next bar's stop.
            self.assertAlmostEqual(result,(101-.175-.05-100)/15)
    def test_fixed_trail_does_not_award_after_missing_bar(self):
        self.assertIsNone(self.replay([candle(600),candle(720,h=125)],"scanner_25x4_trail100"))
    def test_stop_comparison_uses_identical_complete_candidates(self):
        a=np.array([candle(600),candle(660)],float)
        choices={"legacy_retest":[((0,100,6),{"side":"BUY"}),((1,100,6),{"side":"BUY"})]}
        def outcome(a,g,i,e,risk,policy):
            return None if i==1 and risk==15 else risk/10
        with patch("tools.gold_entry_replay.collect_choices",return_value=([],choices)),              patch("tools.gold_entry_replay.paired_exit_trade",side_effect=outcome):
            out=paired_exit_evaluate(a,a)["stop_width_matched"]["legacy_retest"]
        self.assertEqual((out["eligible"],out["paired"],out["unclassified"]),(2,1,1))
        self.assertTrue(all(v["n"]==1 for v in out["results"].values()))
        self.assertEqual(out["results"]["fixed_150|partials_40_40_20"]["net_R"],1.5)
    def test_runner_stop_uses_only_previous_bar_best(self):
        result=self.replay([candle(600),candle(660,o=101,h=121,l=101,c=120),
            candle(720,o=115,h=116,l=114,c=115)],"partials_40_30_20_runner10")
        # 90% at 1R/2R/3R; runner's previous high determines its stop,
        # and a gap through the stop uses the next executable open.
        self.assertAlmostEqual(result,1.6+.1*(115-.175-100)/6-SLIPPAGE/6)

if __name__=="__main__":
    unittest.main()
