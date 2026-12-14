import unittest
from unittest.mock import patch
import city_trade_events as E

class CityTradeEventsTest(unittest.TestCase):
    def setUp(self):
        with E._LOCK: E._EVENTS.clear()
    def test_lifecycle_is_distinct_and_linked(self):
        sig={"side":"BUY","symbol":"XAUUSD","tf":"5","setup":"Example","entry":2000,"sl":1995,"tp1":2010,"tp2":2015}
        review=E.publish("council_started",sig,"paper")
        self.assertEqual(E.snapshot()[0]["kind"],"council_started")
        E.publish("council_finished",sig,"paper",review_id=review,verdict="TAKE")
        self.assertFalse(any(x["kind"]=="trade_called" for x in E.snapshot()))
        E.publish("trade_called",sig,"paper",review_id=review,signal_id=42,score=8)
        events=E.snapshot()
        self.assertEqual([x["kind"] for x in events],["trade_called","council_finished","council_started"])
        self.assertEqual(events[0]["review_id"],review)
        self.assertEqual(events[0]["signal_id"],42)
        self.assertEqual(events[0]["mode"],"paper")
        self.assertEqual(events[0]["entry"],2000)
    def test_rejected_review_never_creates_trade(self):
        review=E.publish("council_started",{},"paper")
        E.publish("council_finished",{},"paper",review_id=review,verdict="SKIP")
        self.assertEqual(len(E.snapshot()),2)
        self.assertIsNone(E.publish("unknown",{},"paper"))
        self.assertEqual(len(E.snapshot()),2)
    def test_bounded(self):
        for _ in range(150): E.publish("council_started",{},"paper")
        self.assertEqual(len(E.snapshot()),120)
