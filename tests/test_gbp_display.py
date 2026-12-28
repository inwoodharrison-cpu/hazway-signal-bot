import unittest
from types import SimpleNamespace as S
from scanner import gbp_display as G

NOW=1798460000
def market(price, age=0, source="oanda", received=0):
    return S(source=source,quote={"bid":price-.0001,"ask":price+.0001,"ts":NOW-age,"tradeable":True,"streaming":True,"received_at":NOW-received})
class GBPDisplayTests(unittest.TestCase):
    def test_exact_gbp_and_pence(self):
        self.assertEqual(G.amount(12.5,G.rate(None,"GBP",NOW)),12.5)
        self.assertEqual(G.amount(1250,G.rate(None,"GBp",NOW)),12.5)
        self.assertIsNone(G.amount(12.5,G.rate(None,None,NOW)))
    def test_current_rate_is_estimate(self):
        sc=S(src=S(markets={"GBPUSD":market(1.25),"EURUSD":market(1.1)}))
        fx=G.rate(sc,"USD",NOW)
        self.assertAlmostEqual(fx["rate"],.8);self.assertTrue(fx["estimated"])
        self.assertEqual(G.amount(10,fx),8)
        self.assertEqual(G.amount(10,G.rate(sc,"EUR",NOW)),8.8)
        self.assertEqual(G.amount(1000,G.rate(sc,"USC",NOW)),8)
        self.assertLessEqual(fx["expires_at"],NOW+15)
    def test_missing_stale_unverified_quote_never_relabelled(self):
        for m in (market(1.25,age=301),market(1.25,source="yahoo"),market(1.25,received=16),market(1.25,age=-999)):
            sc=S(src=S(markets={"GBPUSD":m}))
            self.assertIsNone(G.rate(sc,"USD",NOW)["rate"])
    def test_read_only_account_projection(self):
        view={"mt5":{"currency":"USD","equity":110,"balance":100,"day_start":100,"positions":[{"profit":10}]},"gbp_fx":{"currency":"USD","rate":.8,"as_of":NOW,"expires_at":NOW+15,"estimated":True}}
        p=G.account_view(view,NOW)
        self.assertEqual((p["currency"],p["equity"],p["today_pnl"],p["positions"][0]["profit"]),("GBP",88,8,8))
        self.assertEqual(view["mt5"]["equity"],110)
        self.assertIsNone(G.account_view(view,NOW+30)["equity"])
