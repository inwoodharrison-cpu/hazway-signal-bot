"""Normal OANDA gold schedule is aligned across paper market gating and research coverage."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo
import agents
import agent_market_data as AM
import training_center as TC
from scanner import gold_guard
NY=ZoneInfo("America/New_York")

class OandaSessionAlignment(unittest.TestCase):
    def test_winter_and_summer_reopen_times(self):
        for y,m,d in ((2026,12,28),(2026,7,6),(2026,12,27)):
            before=dt.datetime(y,m,d,18,4,tzinfo=NY)
            opened=dt.datetime(y,m,d,18,5,tzinfo=NY)
            self.assertTrue(AM.scheduled_closed(before.timestamp(),"oanda"))
            self.assertFalse(agents.trading_bar(before.timestamp()))
            self.assertFalse(agents.market_status(before)[0])
            self.assertTrue(agents.market_status(opened)[0])
            self.assertTrue(agents.trading_bar(opened.timestamp()))
            self.assertFalse(AM.scheduled_closed(opened.timestamp(),"oanda"))
            self.assertEqual(gold_guard.opening(opened.timestamp()),opened.timestamp())
    def test_training_expected_schedule_excludes_actual_preopen_gap(self):
        start,end=TC.bounds("2026-12-29")
        self.assertEqual(dt.datetime.fromtimestamp(start,dt.timezone.utc),dt.datetime(2026,12,28,23,5,tzinfo=dt.timezone.utc))
        self.assertEqual((end-start)//60,1375)
        # This real reported missing interval was entirely in the scheduled break.
        expected=set(range(start,end,60))
        self.assertFalse(expected.intersection(range(1798498800,1798499040,60)))
        self.assertIn(start,expected)
    def test_friday_and_holiday_existing_guards_preserved(self):
        for d in (dt.datetime(2026,12,25,12,tzinfo=NY),dt.datetime(2026,12,25,18,5,tzinfo=NY),dt.datetime(2026,12,26,18,5,tzinfo=NY)):
            self.assertFalse(agents.market_status(d)[0])
