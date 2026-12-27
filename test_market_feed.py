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

    def test_a_holiday_gap_is_closure_not_missing_data(self):
        from agent_market_data import validated_snapshot
        now = 1_800_000_000 - 1_800_000_000 % 60 + 5
        end = now - 5
        def bar(t): return {"time": t, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0}
        since_reopen = [bar(end - 60 * i) for i in range(20, 0, -1)]
        before = [bar(end - 3 * 86400 - 60 * i) for i in range(1200, 0, -1)]
        q = {"streaming": True, "status": "STREAMING", "timestamp": now, "price": 1.0}
        self.assertIsNotNone(validated_snapshot("OANDA", q, before + since_reopen, [], now))
        hole = since_reopen[:5] + since_reopen[9:]
        self.assertIsNone(validated_snapshot("OANDA", q, before + hole, [], now))

if __name__ == "__main__":
    unittest.main()
