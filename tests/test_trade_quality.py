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
    def test_wider_stops_both_sides(self):
        for side in ("BUY","SELL"):
            for distance in (6,7,8,9,10):
                r,p=Q.plan(Q.reprice(sig(side),distance),candles())
                self.assertEqual(p["state"],"passed")
                self.assertAlmostEqual(r["risk_pips"],distance*10)
                self.assertIsNone(Q.boundary(r))
                self.assertAlmostEqual(p["ounces_per_usd_risk"]*abs(r["entry"]-r["sl"]),1)
            for distance in (10.01,11,12):
                self.assertIsNone(Q.plan(Q.reprice(sig(side),distance),candles())[0])
    def test_structural_reject(self):
        c=candles()
        c[-1]["low"]=1990
        r,p=Q.plan(sig(),c)
        self.assertIsNone(r)
        self.assertIn("more than 100",p["reason"])
    def test_incomplete_and_future(self):
        self.assertIsNone(Q.plan(sig(),candles()[:-1])[0])
        future=dict(time=T,open=2000,high=2001,low=1980,close=2000)
        self.assertEqual(Q.plan(sig(),candles()+[future])[0],Q.plan(sig(),candles())[0])
    def test_bad_band(self):
        self.assertIsNotNone(Q.boundary(sig()))
        self.assertIsNotNone(Q.boundary(Q.reprice(sig(),10.1)))
        self.assertIsNone(Q.boundary(Q.reprice(sig(),8)))
        self.assertIsNone(Q.boundary(Q.reprice(sig(),7)))
    def test_post_stop_is_read_only_and_no_lookahead(self):
        import datetime as dt
        from signal_tracking import VERSION
        row=dict(sig(),id=4,received=dt.datetime.fromtimestamp(T-30,dt.timezone.utc).isoformat(),status="SL",setup="test",tracking_version=VERSION,upd_bar=T)
        bars=[dict(time=T,open=2000,high=2001,low=1995,close=1999),dict(time=T+60,open=1999,high=2013,low=1998,close=2012)]
        before=dict(row)
        a=Q.review_loss(row,bars,T+60)
        self.assertIsNone(a["original_tp1_after_stop"])
        b=Q.review_loss(row,bars,T+120)
        self.assertIsNotNone(b["original_tp1_after_stop"])
        self.assertEqual(row,before)
        self.assertEqual(b["official_status"],"SL")
        self.assertEqual(b["alternatives"]["40"]["status"],"SL")
        self.assertEqual(b["alternatives"]["60"]["status"],"pending")
        self.assertEqual(set(b["alternatives"]),{"40","60","70","80","90","100"})
    def test_pip(self):
        self.assertIsNone(Q.plan(sig(),candles(),pip=.01)[0])
if __name__=="__main__": unittest.main()
