import unittest
from types import SimpleNamespace
from scanner import chart_positions as P, book as B

NOW=1798449000
class ChartPositionTests(unittest.TestCase):
    def setUp(self):
        self.b={"at":NOW-2,"demo":False,"currency":"GBP","positions":[{"ticket":"123","sym":"XAUUSD","side":"SELL","open":2700.,"sl":2708.,"tp":2676.,"profit":1.25,"lots":.01,"opened":NOW-3600,"magic":20270101}]}
        self.sc=SimpleNamespace(live_bridge=lambda now:self.b)
    def test_privacy_and_owner_open_position(self):
        self.assertEqual(P.snapshot(self.sc,"XAUUSD",NOW,False),{"state":"private","positions":[]})
        got=P.snapshot(self.sc,"XAUUSD",NOW,True)
        self.assertEqual(got["state"],"connected")
        t=got["positions"][0]
        self.assertEqual((t["source"],t["side"],t["entry"],t["sl"],t["tp1"]),("MT5 LIVE","SELL",2700.,2708.,2676.))
        self.assertEqual(P.snapshot(self.sc,"EURUSD",NOW,True)["positions"],[])
    def test_stale_unknown_and_no_fabricated_values(self):
        self.b["at"]=NOW-B.BRIDGE_FRESH-1
        self.assertEqual(P.snapshot(self.sc,"XAUUSD",NOW,True),{"state":"disconnected","positions":[]})
        self.b["at"]=NOW-1
        self.b["positions"][0].update(opened=0,sl=0,tp=0)
        t=P.snapshot(self.sc,"XAUUSD",NOW,True)["positions"][0]
        self.assertIsNone(t["opened"]);self.assertIsNone(t["sl"]);self.assertIsNone(t["tp1"])
        self.b["demo"]=True
        self.assertEqual(P.snapshot(self.sc,"XAUUSD",NOW,True)["positions"][0]["source"],"MT5 DEMO")
