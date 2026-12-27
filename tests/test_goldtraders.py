import datetime as dt
import unittest

from scanner import goldrules as R


def ts(h, m, day=4):          # March 2026: New York is UTC-5, broker time is UTC+2
    return int(dt.datetime(2026, 3, day, h - 2, m, tzinfo=dt.timezone.utc).timestamp())


def candles(extra=()):
    rows = [(ts(3, 5) + i * 300, 100.0, 101.0, 99.0, 100.0, 1) for i in range(36)]
    for i, (hi, lo) in enumerate(extra):
        rows.append((ts(6, 5) + i * 300, 100.0, hi, lo, 100.0, 1))
    return rows


def got(rows, now, price):
    return R._range_signals(R.RULES["gold-range"], "gold-range", {5: rows}, now, price)


class RangeBreakout(unittest.TestCase):
    def test_live_price_through_the_range(self):
        out = got(candles(), ts(6, 6), (101.2, 101.4))
        self.assertEqual([x["side"] for x in out], ["BUY"])
        self.assertAlmostEqual(out[0]["risk"], 1.014)
        self.assertEqual(out[0]["until"], ts(18, 55))

    def test_one_order_a_side_a_day(self):
        rows = candles([(101.5, 99.5), (100.5, 99.5)])
        self.assertEqual(got(rows, ts(6, 16), (101.2, 101.4)), [])
        self.assertEqual([x["side"] for x in got(rows, ts(6, 16), (98.5, 98.7))], ["SELL"])

    def test_outside_the_window(self):
        self.assertEqual(got(candles(), ts(19, 0), (101.2, 101.4)), [])
        self.assertEqual(got(candles(), ts(5, 0), (101.2, 101.4)), [])


if __name__ == "__main__":
    unittest.main()
