"""Causal coverage for the active complete-UK-range midpoint detector."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo
import strategies as SG

UK = ZoneInfo("Europe/London")
STEP = 900
OFFSET = 600  # final five-minute constituent start, not M15 bucket start


def session(day):
    midnight = int(dt.datetime.combine(day, dt.time(0), UK).timestamp())
    finish = int(dt.datetime.combine(day, dt.time(7), UK).timestamp())
    return list(range(midnight, finish, STEP)), finish


def candle(start, o=1900.0, h=1904.0, l=1896.0, c=1900.0):
    return dict(time=start + OFFSET, open=o, high=h, low=l, close=c)


def fixture(day=dt.date(2026, 12, 30)):
    times, finish = session(day)
    asia = [candle(t) for t in times]
    quiet = candle(finish)
    sell = candle(finish+STEP, 1900.0, 1900.1, 1894.0, 1895.0)
    buy = candle(finish+STEP, 1900.0, 1906.0, 1899.9, 1905.0)
    return asia, quiet, buy, sell, finish


class LondonMidpointCoverage(unittest.TestCase):
    def test_complete_range_keeps_original_buy_sell_geometry(self):
        asia, quiet, buy, sell, _ = fixture()
        self.assertEqual(len(asia), 28)
        for bar, side, target1, target2 in ((buy, "BUY", 1915.0, 1920.0),
                                           (sell, "SELL", 1885.0, 1880.0)):
            with self.subTest(side=side):
                self.assertEqual(SG.london_range_mid(asia+[quiet,bar]),[
                    {"time":bar["time"],"side":side,"entry":bar["close"],"sl":1900.0,
                     "tp1":target1,"tp2":target2,"risk_pips":50.0}])

    def test_partial_or_gapped_range_not_certified_even_with_20_bars(self):
        asia, quiet, buy, _, _ = fixture()
        for incomplete in (asia[8:], asia[:-1], asia[:9]+asia[10:]):
            with self.subTest(count=len(incomplete)):
                self.assertGreaterEqual(len(incomplete), 20)
                self.assertEqual(SG.london_range_mid(incomplete+[quiet,buy]), [])

    def test_london_prefix_gap_invalidates_first_breakout(self):
        asia, quiet, buy, _, _ = fixture()
        self.assertEqual(SG.london_range_mid(asia+[buy]), [])
        # A gap later in the decision window cannot be skipped either.
        late = dict(buy,time=buy["time"]+STEP)
        self.assertEqual(SG.london_range_mid(asia+[quiet,late]), [])

    def test_duplicate_and_off_grid_cannot_hide_missing_bucket(self):
        asia, quiet, buy, _, _ = fixture()
        dupe=asia+[dict(asia[5])]
        self.assertEqual(SG.london_range_mid(dupe+[quiet,buy]), [])
        bad=asia.copy()
        bad[5]=dict(bad[5],time=bad[5]["time"]+60)
        self.assertEqual(SG.london_range_mid(bad+[quiet,buy]), [])
        self.assertEqual(SG.london_range_mid(asia+[quiet,dict(quiet),buy]), [])
        self.assertEqual(SG.london_range_mid(asia+[dict(quiet,time=quiet["time"]+60),buy]), [])

    def test_uk_clock_expected_coverage_on_summer_and_dst_transition_days(self):
        # Transition-day fixtures are calendar mathematics, not claims of
        # actual Sunday gold market availability.
        for day, count in ((dt.date(2026,3,29),24),(dt.date(2026,6,30),28),
                           (dt.date(2026,10,25),32)):
            with self.subTest(day=day):
                asia,quiet,buy,_,_=fixture(day)
                self.assertEqual(len(asia),count)
                self.assertEqual(len(SG.london_range_mid(asia+[quiet,buy])),1)
                self.assertEqual(SG.london_range_mid(asia[:-1]+[quiet,buy]),[])

    def test_weak_break_unchanged_and_future_cannot_rewrite_first_decision(self):
        asia, quiet, buy, _, finish = fixture()
        weak=candle(finish,1904.9,1906.0,1898.0,1905.0)
        selected=SG.london_range_mid(asia+[weak,buy])
        self.assertEqual(len(selected),1)
        self.assertEqual(selected[0]["time"],buy["time"])
        future=candle(finish+2*STEP,1905.0,1909.0,1800.0,1801.0)
        later_gap=candle(finish+4*STEP)
        self.assertEqual(SG.london_range_mid(asia+[weak,buy,future,later_gap]),selected)
        self.assertEqual(SG.london_range_mid(asia+[weak]),[])
        cutoff=candle(finish+12*STEP,1900.0,1906.0,1899.9,1905.0)
        preceding=[candle(finish+i*STEP) for i in range(12)]
        self.assertEqual(SG.london_range_mid(asia+preceding+[cutoff]),[])


if __name__=="__main__":
    unittest.main()
