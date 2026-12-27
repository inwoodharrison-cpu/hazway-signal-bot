import unittest
from types import SimpleNamespace as NS
from city_scanner_chart import public_snapshot, snapshot

class PublicChartTests(unittest.TestCase):
    """A signed-out viewer gets no prices at all: OANDA data is licensed to the owner."""
    def test_public_gets_nothing(self):
        for market_open in (True, False):
            d=public_snapshot(NS(),630,market_open)
            self.assertFalse(d["ok"])
            self.assertEqual((d["candles"],d["bars"],d["quote"]),([],{},None))
            self.assertEqual(d["feed_id"],"private")
    def test_private_scanner_not_exposed(self):
        minutes=[dict(time=t,open=4000,high=4002,low=3999,close=4001) for t in range(0,660,60)]
        d=snapshot(dict(provider="oanda",source="spot",c=minutes,at=629),
                 dict(price=4001,timestamp=629),{},dict(at=629),630,False,True)
        self.assertFalse(d["ok"])
        self.assertEqual(d["candles"],[])
        self.assertIsNone(d["quote"])
        self.assertIsNone(d["scan_at"])

if __name__=="__main__": unittest.main()
