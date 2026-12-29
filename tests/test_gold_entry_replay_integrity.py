"""Tests actual exploratory gold replay execution; no market or broker network."""
import unittest
from unittest.mock import patch
import numpy as np
from tools.gold_entry_replay import exit_trade, HOLD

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

if __name__=="__main__":
    unittest.main()
