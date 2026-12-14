import unittest
from spot_stream import SpotStream

class SpotStreamTests(unittest.TestCase):
    def test_rejection_reasons_and_valid_quote(self):
        s = SpotStream()
        s.connected = True
        now = 1000.0
        def event(ts, price=2600):
            return {"event": "price", "symbol": "XAU/USD", "timestamp": ts, "price": price}
        self.assertFalse(s.ingest(event(now-16), "XAU/USD", now))
        self.assertFalse(s.ingest(event(now+4), "XAU/USD", now))
        self.assertFalse(s.ingest(event(now, -1), "XAU/USD", now))
        self.assertFalse(s.ingest(event(now, "invalid"), "XAU/USD", now))
        self.assertTrue(s.ingest(event(now), "XAU/USD", now))
        self.assertFalse(s.ingest(event(now-1), "XAU/USD", now))
        self.assertTrue(s.snapshot(now)["fresh"])
        self.assertFalse(s.snapshot(now+16)["fresh"])
        report = s.shadow_report()
        self.assertEqual(report["valid_prices"], 1)
        self.assertEqual(report["rejected_prices"], 5)
        self.assertEqual(report["rejection_reasons"], {
            "provider_timestamp_stale": 1, "provider_timestamp_future": 1,
            "invalid_price_or_timestamp": 1, "malformed_price": 1, "out_of_order": 1})
        self.assertEqual(report["last_rejection"]["provider_age_s"], 1)
    def test_heartbeat_is_not_price(self):
        s = SpotStream()
        self.assertFalse(s.ingest({"event": "heartbeat"}, "XAU/USD", 1000))
        self.assertEqual(s.rejected_prices, 0)
        self.assertIsNone(s.quote)

if __name__ == "__main__":
    unittest.main()
