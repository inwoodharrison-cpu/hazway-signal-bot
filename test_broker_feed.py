import unittest
from broker_feed import BrokerFeed

class BrokerTests(unittest.TestCase):
    def test_freshness_and_spread(self):
        b=BrokerFeed()
        b.state="connected"
        event={"type":"PRICE","instrument":"XAU_USD","status":"tradeable",
               "time":"1970-01-01T00:16:40Z","bids":[{"price":"2600"}],"asks":[{"price":"2600.2"}]}
        self.assertTrue(b.ingest(event,1000))
        self.assertAlmostEqual(b.snapshot(1000)["quote"]["price"],2600.1)
        self.assertTrue(b.snapshot(1015)["fresh"])
        self.assertFalse(b.snapshot(1016)["fresh"])
        self.assertFalse(b.ingest(event,1016))
        self.assertFalse(b.ingest({**event,"asks":[{"price":"2599"}]},1000))
        self.assertFalse(b.ingest({"type":"HEARTBEAT"},1000))
        b.compare({"fresh":True,"quote":{"timestamp":1000,"price":2600.2}},1000)
        self.assertEqual(b.snapshot(1000)["comparison_samples"],1)
        self.assertAlmostEqual(b.snapshot(1000)["p95_price_difference"],.1)
        self.assertEqual(b.snapshot(1000)["rejected"],2)
        b.state="reconnecting"
        self.assertFalse(b.snapshot(1000)["fresh"])

    def test_broker_chart_uses_own_history_and_ticks(self):
        b=BrokerFeed(); b.state="connected"
        event={"type":"PRICE","instrument":"XAU_USD","status":"tradeable",
               "time":"1970-01-01T00:16:40Z","bids":[{"price":"2600"}],"asks":[{"price":"2600.2"}]}
        self.assertTrue(b.ingest(event,1000))
        self.assertIsNone(b.chart_snapshot(5,1000))
        payload={"candles":[{"time":"1970-01-01T00:15:00Z","complete":False,
                             "mid":{"o":"2600","h":"2601","l":"2599","c":"2600.1"}}]}
        self.assertTrue(b.ingest_history(5,payload,1000))
        chart=b.chart_snapshot(5,1000)
        self.assertEqual(chart["feed_id"],"oanda_practice")
        self.assertTrue(chart["display_only"])
        self.assertEqual(b.snapshot(1000)["bars"]["5"]["time"],900)
        event["time"]="1970-01-01T00:16:41Z"
        event["asks"][0]["price"]="2600.6"
        self.assertTrue(b.ingest(event,1001))
        self.assertAlmostEqual(b.snapshot(1001)["bars"]["5"]["close"],2600.3)
        self.assertEqual(b.snapshot(1020)["bars"],{})
        self.assertFalse(b.chart_snapshot(5,1020)["streaming"])

if __name__=="__main__":
    unittest.main()
