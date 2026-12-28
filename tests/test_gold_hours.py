import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from scanner import service

UK = ZoneInfo("Europe/London")
at = lambda *a: dt.datetime(*a, tzinfo=UK).timestamp()


class GoldHours(unittest.TestCase):
    def test_monday_night_is_open_for_gold(self):
        self.assertEqual(service.gold_session(at(2026, 12, 28, 0, 29)), {"open": True, "label": "GOLD OPEN · ASIA"})

    def test_saturday_is_closed(self):
        self.assertEqual(service.gold_session(at(2027, 1, 2, 12, 0))["label"], "GOLD CLOSED")

    def test_friday_entry_cutoff_does_not_label_open_market_closed(self):
        self.assertTrue(service.gold_session(at(2027, 1, 8, 13, 0))["open"])
