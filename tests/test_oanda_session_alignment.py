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
        self.assertEqual((end-start)//60,1374)
        # This real reported missing interval was entirely in the scheduled break.
        expected=set(range(start,end,60))
        self.assertFalse(expected.intersection(range(1798498800,1798499040,60)))
        self.assertIn(start,expected)
    def test_friday_and_holiday_existing_guards_preserved(self):
        for d in (dt.datetime(2026,12,25,12,tzinfo=NY),dt.datetime(2026,12,25,18,5,tzinfo=NY),dt.datetime(2026,12,26,18,5,tzinfo=NY)):
            self.assertFalse(agents.market_status(d)[0])

    def test_announced_holiday_close_and_reopen_boundaries(self):
        for date,close,reopen in (
            ((2026,12,24), (13,44), (2026,12,27,18,5)),
            ((2026,12,31), (16,59), (2027,1,3,18,5)),
        ):
            end=dt.datetime(*date,*close,tzinfo=NY)
            start=dt.datetime(*reopen,tzinfo=NY)
            for instant,expected in ((end-dt.timedelta(minutes=1),True),(end,False),
                                     (start-dt.timedelta(minutes=1),False),(start,True)):
                self.assertEqual(agents.market_status(instant)[0],expected)
                self.assertEqual(agents.trading_bar(instant.timestamp()),expected)
                self.assertEqual(AM.scheduled_closed(instant.timestamp(),"OANDA practice"),not expected)
        early=dt.datetime(2026,12,24,14,tzinfo=NY)
        self.assertFalse(AM.scheduled_closed(early.timestamp(),"Twelve Data"))
        ordinary=dt.datetime(2026,12,29,14,tzinfo=NY)
        self.assertTrue(agents.market_status(ordinary)[0])

    def test_training_session_bounds_follow_early_close_and_full_closure(self):
        cases=(("2026-12-24",(2026,12,24,13,44),1179),
               ("2026-12-31",(2026,12,31,16,59),1374))
        for day,closing,expected_minutes in cases:
            start,end=TC.bounds(day)
            self.assertEqual(end,int(dt.datetime(*closing,tzinfo=NY).timestamp()))
            self.assertEqual((end-start)//60,expected_minutes)
            self.assertTrue(all(not AM.scheduled_closed(t,"OANDA") for t in range(start,end,60)))
        for day in ("2026-12-25","2027-01-01","2027-01-02"):
            start,end=TC.bounds(day)
            self.assertEqual(start,end)

    def test_training_date_rolls_to_actual_session_and_completed_day(self):
        def stamp(*a):return dt.datetime(*a,tzinfo=NY)
        self.assertEqual(TC.current_day(stamp(2026,12,24,13,43)), "2026-12-24")
        self.assertEqual(TC.current_day(stamp(2026,12,24,13,44)), "2026-12-28")
        self.assertEqual(TC.latest_day(stamp(2026,12,24,13,44)), "2026-12-24")
        self.assertEqual(TC.current_day(stamp(2026,12,31,16,59)), "2027-01-04")
        self.assertEqual(TC.latest_day(stamp(2027,1,1,23,0)), "2026-12-31")
