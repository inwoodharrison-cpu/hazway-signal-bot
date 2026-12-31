import unittest
from oanda_shadow import SampleShadow, compare_detected
from broker_feed import BrokerFeed

class SampleShadowTest(unittest.TestCase):
    def test_partial_start_gap_and_reset_are_not_comparable(self):
        s=SampleShadow()
        for t in range(0,66): s.ingest(t,100)
        self.assertIsNone(s.bar(0))
        for t in list(range(66,80))+list(range(90,121)): s.ingest(t,100)
        self.assertIsNone(s.bar(60))
        s.reset()
        for t in range(121,181): s.ingest(t,100)
        self.assertIsNone(s.bar(120))

    def test_comparison_requires_native_complete_and_deduplicates(self):
        s=SampleShadow()
        for t in range(55,122): s.ingest(t,101 if t==81 else 100)
        self.assertEqual(s.bar(60)["n"],60)
        row=dict(time=60,open=100,high=102,low=100,close=100,complete=False)
        s.compare([row],122)
        self.assertEqual(s.report()["native_compared"],0)
        row["complete"]=True
        s.compare([row],119)
        self.assertEqual(s.report()["native_compared"],0)
        s.compare([row],122);s.compare([row],122)
        report=s.report()
        self.assertEqual(report["native_compared"],1)
        self.assertEqual(report["native_equal"],0)
        self.assertEqual(report["last_comparison"]["max_abs_difference"],1)

    def test_duplicate_and_reversed_dates_do_not_extend_coverage(self):
        s=SampleShadow()
        for t in range(55,122):
            s.ingest(t,100);s.ingest(t,999);s.ingest(t-1,999)
        self.assertEqual(s.bar(60)["high"],100)

    def test_detector_pair_categories_are_disjoint(self):
        x={"entry":100,"sl":99,"tp1":101,"tp2":102}
        a={"same":x,"different":x,"native_only":x}
        b={"same":dict(x),"different":{**x,"tp1":101.1},"sampled_only":x}
        self.assertEqual(compare_detected(a,b),{"native":3,"sampled":3,"same":1,
                         "different_levels":1,"native_only":1,"sampled_only":1})

    def test_bounded_retention(self):
        s=SampleShadow()
        for t in range(0,60*200+1,3):s.ingest(t,100)
        self.assertLessEqual(len(s.closed),180)
        self.assertGreater(s.report()["covered"],180)

    def test_broker_observer_on_accepted_quote(self):
        import datetime as dt
        b=BrokerFeed()
        for t in range(55,122):
            event={"type":"PRICE","instrument":"XAU_USD","status":"tradeable",
                   "time":dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat(),
                   "bids":[{"price":"99.9"}],"asks":[{"price":"100.1"}]}
            self.assertTrue(b.ingest(event,now=t))
        self.assertEqual(b.sample_shadow.bar(60)["close"],100)
        self.assertIn("sampled_candle_shadow",b.snapshot(now=122))

if __name__=="__main__":unittest.main()


class PairReceiptTests(unittest.TestCase):
    def test_persistent_pair_dedup_and_separate_research(self):
        import sqlite3
        from oanda_shadow import persist_pair,pair_summary
        c=sqlite3.connect(":memory:")
        sample={"native_equal":True,"active":{"checked":0,"native":0},"research":{"checked":3,"native":1,"same":1}}
        persist_pair(c,600,660,sample);persist_pair(c,600,661,sample)
        x=pair_summary(c,700)
        self.assertEqual(x["minutes"],1);self.assertEqual(x["native_equal"],1)
        self.assertEqual(x["active"]["checked"],0);self.assertEqual(x["research"]["checked"],3)
        self.assertEqual(x["research"]["same"],1)
