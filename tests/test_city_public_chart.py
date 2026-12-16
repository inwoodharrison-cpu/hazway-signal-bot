import unittest
from types import SimpleNamespace as NS
from city_scanner_chart import public_snapshot, snapshot

class PublicChartTests(unittest.TestCase):
    def setUp(self):
        self.now=630
        self.minutes=[dict(time=t,open=4000,high=4002,low=3999,close=4001,complete=True) for t in range(0,660,60)]
        self.q=dict(price=4001,timestamp=629,seq=1)
        self.s=NS(DUKAS=NS(history={1:self.minutes},history_at={1:629}),
          FEED=NS(quote=lambda name,now:self.q if name=="dukascopy" else self.fail("private quote"),
                  bars=lambda name,now:{"5":dict(time=600,open=4001,high=4002,low=4000,close=4001)} if name=="dukascopy" else self.fail("private bars")))
    def test_public_live_and_closed_candles(self):
        d=public_snapshot(self.s,self.now,True)
        self.assertEqual(d["feed_id"],"dukascopy_display")
        self.assertFalse(d["scanner"])
        self.assertTrue(d["display_only"])
        self.assertEqual([b["time"] for b in d["candles"]],[0,300])
        self.assertEqual(d["quote"]["provider"],"dukascopy")
        self.assertEqual(d["bars"]["5"]["time"],600)
        self.assertIsNone(d["scan_at"])
    def test_missing_minute_not_synthesized(self):
        self.minutes.pop(7)
        d=public_snapshot(self.s,self.now,True)
        self.assertEqual([b["time"] for b in d["candles"]],[0])
        self.assertEqual(d["bars"],{})
        self.assertEqual(d["quote"]["provider"],"dukascopy")
    def test_stale_quote_and_closed_market(self):
        self.q["timestamp"]=600
        self.assertIsNone(public_snapshot(self.s,self.now,True)["quote"])
        self.assertIsNone(public_snapshot(self.s,self.now,False)["quote"])
    def test_private_scanner_not_exposed(self):
        d=snapshot(dict(provider="oanda",source="spot",c=self.minutes,at=629),
                 self.q,{},dict(at=629),self.now,False,True)
        self.assertFalse(d["ok"])
        self.assertEqual(d["candles"],[])
        self.assertIsNone(d["quote"])
        self.assertIsNone(d["scan_at"])

if __name__=="__main__": unittest.main()
