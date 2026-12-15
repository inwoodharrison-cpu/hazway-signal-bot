import unittest
import sqlite3
import trade_quality as Q
T=1800000000
def candles():
    return [dict(time=t,open=2000,high=2001,low=1999,close=2000) for t in range(T-4500,T,60)]
def sig(side="BUY"):
    k=1 if side=="BUY" else -1
    return dict(tf="5",time=T-300,side=side,entry=2000,sl=2000-k*4,tp1=2000+k*8,tp2=2000+k*12,risk_pips=40)
class Quality(unittest.TestCase):
    def test_floor_both_sides(self):
        for side in ("BUY","SELL"):
            s,p=Q.plan(sig(side),candles())
            self.assertEqual(p["state"],"passed")
            self.assertEqual(s["risk_pips"],60)
            self.assertIsNone(Q.boundary(s))
            self.assertEqual(p["rr1"],2)
            self.assertEqual(p["rr2"],3)
            self.assertAlmostEqual(p["ounces_per_usd_risk"]*abs(s["entry"]-s["sl"]),1)
    def test_original_wider_not_tightened(self):
        s=Q.reprice(sig(),7.5)
        r,p=Q.plan(s,candles())
        self.assertEqual(r["risk_pips"],75)
    def test_structural_reject(self):
        c=candles()
        c[-1]["low"]=1990
        r,p=Q.plan(sig(),c)
        self.assertIsNone(r)
        self.assertIn("more than 80",p["reason"])
    def test_incomplete_and_future(self):
        self.assertIsNone(Q.plan(sig(),candles()[:-1])[0])
        future=dict(time=T,open=2000,high=2001,low=1980,close=2000)
        self.assertEqual(Q.plan(sig(),candles()+[future])[0],Q.plan(sig(),candles())[0])
    def test_bad_band(self):
        self.assertIsNotNone(Q.boundary(sig()))
        self.assertIsNotNone(Q.boundary(Q.reprice(sig(),8.1)))
        self.assertIsNone(Q.boundary(Q.reprice(sig(),8)))
    def test_pip(self):
        self.assertIsNone(Q.plan(sig(),candles(),pip=.01)[0])
if __name__=="__main__": unittest.main()
