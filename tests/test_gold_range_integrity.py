import datetime as dt
import unittest
from scanner.goldrules import _range_day, _range_signals, RULES, NEW_YORK

def ts(minute, date=(2026,12,29)):
    # Broker clock = New York local plus seven hours.
    b=dt.datetime(*date)+dt.timedelta(minutes=minute,hours=-7)
    return int(b.replace(tzinfo=NEW_YORK).timestamp())
def row(m):
    return (ts(m),2000,2001,1999,2000,10)
class RangeIntegrity(unittest.TestCase):
    def test_full_range_and_first_tick(self):
        r=[row(i) for i in range(185,365,5)]
        got=_range_day(r,ts(365))
        self.assertEqual(got[:3],(2001,1999,[]))
        self.assertEqual(len(_range_signals(RULES["gold-range"],"gold-range",{5:r},ts(365),(2001,2001.2))),1)
    def test_partial_range_rejected(self):
        r=[row(i) for i in range(185,365,5) if i!=200]
        self.assertIsNone(_range_day(r,ts(365)))
    def test_missing_prior_breakout_cannot_be_recreated(self):
        r=[row(i) for i in range(185,380,5) if i!=370]
        self.assertEqual(_range_signals(RULES["gold-range"],"gold-range",{5:r},ts(380),(2001,2001.2)),[])
    def test_duplicate_and_bad_candle_rejected(self):
        r=[row(i) for i in range(185,365,5)]
        self.assertIsNone(_range_day(r+[r[-1]],ts(365)))
        r[3]=(r[3][0],2000,1998,1999,2000,10)
        self.assertIsNone(_range_day(r,ts(365)))
    def test_incomplete_current_bar_not_required(self):
        r=[row(i) for i in range(185,370,5)]
        self.assertIsNotNone(_range_day(r,ts(372)))
        self.assertIsNone(_range_day(r,ts(375)))
