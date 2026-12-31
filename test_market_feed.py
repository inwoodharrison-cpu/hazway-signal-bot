import unittest
from market_feed import FeedManager
from paper_checks import failover, timing
from broker_feed import clean_token, clean_account, BrokerFeed

class MarketFeedTests(unittest.TestCase):
    def test_no_stand_in_provider(self):
        self.assertEqual(failover(), 4)

    def test_timing_gate_unchanged(self):
        self.assertEqual(timing(), 3)

    def test_token_hygiene_and_hint(self):
        self.assertEqual(clean_token(' "Bearer abc-123" '), "abc-123")
        self.assertEqual(clean_account(" '101-004-1-001' "), "101-004-1-001")
        b = BrokerFeed(); b.auth_by_env = {"practice": 401, "live": 401}
        self.assertIn("regenerate", b.auth_hint())
        b.auth_by_env = {"practice": 401, "live": 200}; b.account_match = False
        self.assertIn("ACCOUNT_ID", b.auth_hint())

    @staticmethod
    def gap_fixture(close, reopen):
        """Use explicit NY schedule boundaries, independent of production calendar."""
        from datetime import datetime
        from zoneinfo import ZoneInfo
        start = int(datetime(*close, tzinfo=ZoneInfo("America/New_York")).timestamp())
        opened = int(datetime(*reopen, tzinfo=ZoneInfo("America/New_York")).timestamp())
        def bar(t): return {"time": t, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0}
        before = [bar(t) for t in range(start-1200*60, start, 60)]
        after = [bar(t) for t in range(opened, opened+20*60, 60)]
        now = opened+20*60+5
        q = {"streaming": True, "status": "STREAMING", "timestamp": now, "price": 1.0}
        return before, after, q, now

    def test_a_holiday_gap_is_closure_not_missing_data(self):
        from agent_market_data import validated_snapshot
        for close, reopen in (
            ((2026,12,24,13,44), (2026,12,27,18,5)),
            ((2026,12,31,16,59), (2027,1,3,18,5)),
            ((2026,12,18,16,59), (2026,12,20,18,5)),
        ):
            with self.subTest(close=close):
                before, after, q, now = self.gap_fixture(close,reopen)
                self.assertIsNotNone(validated_snapshot("OANDA",q,before+after,[],now))
                self.assertIsNone(validated_snapshot("OANDA",q,before[:-1]+after,[],now))
                self.assertIsNone(validated_snapshot("OANDA",q,before+after[1:],[],now))
                self.assertIsNone(validated_snapshot("OANDA",q,before+after[:5]+after[9:],[],now))

    def test_long_unscheduled_outage_is_not_a_holiday(self):
        from agent_market_data import validated_snapshot
        before, after, q, now = self.gap_fixture((2026,12,29,2,0),(2026,12,29,9,0))
        self.assertTrue(validated_snapshot("OANDA",q,before+after,[],now) is None)
        self.assertTrue(validated_snapshot("Twelve Data",q,before+after,[],now) is None)
        # Once the last hour is complete again, the recent-history gate can recover.
        from datetime import datetime
        from zoneinfo import ZoneInfo
        start = int(datetime(2026,12,29,9,0,tzinfo=ZoneInfo("America/New_York")).timestamp())
        extra = [dict(after[-1],time=t) for t in range(start+20*60,start+60*60,60)]
        now=start+60*60+5
        self.assertIsNotNone(validated_snapshot("OANDA",dict(q,timestamp=now),before+after+extra,[],now))

if __name__ == "__main__":
    unittest.main()
