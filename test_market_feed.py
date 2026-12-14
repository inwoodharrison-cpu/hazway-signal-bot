import unittest
from market_feed import FeedManager
from paper_checks import failover, dukascopy_parse, timing
from broker_feed import clean_token, clean_account, BrokerFeed

class MarketFeedTests(unittest.TestCase):
    def test_failover_without_splicing(self):
        self.assertEqual(failover(), 6)

    def test_dukascopy_quotes_and_mid_candles(self):
        self.assertEqual(dukascopy_parse(), 4)

    def test_timing_gate_unchanged(self):
        self.assertEqual(timing(), 3)

    def test_token_hygiene_and_hint(self):
        self.assertEqual(clean_token(' "Bearer abc-123" '), "abc-123")
        self.assertEqual(clean_account(" '101-004-1-001' "), "101-004-1-001")
        b = BrokerFeed(); b.auth_by_env = {"practice": 401, "live": 401}
        self.assertIn("regenerate", b.auth_hint())
        b.auth_by_env = {"practice": 401, "live": 200}; b.account_match = False
        self.assertIn("ACCOUNT_ID", b.auth_hint())

    def test_twelve_data_governor(self):
        f = FeedManager(None, None)
        f.td_refused("You have run out of API credits for the day. 944 API credits were used", 1000)
        self.assertFalse(f.td_allowed(5000))
        self.assertTrue(f.td_allowed(86400 + 61))
        f = FeedManager(None, None)
        f.td_refused("You have exceeded the API credits per minute limit", 1000)
        self.assertFalse(f.td_allowed(1060)); self.assertTrue(f.td_allowed(1066))

if __name__ == "__main__":
    unittest.main()
