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
            self.assertEqual(p["stop_binding"],"minimum stop")
            self.assertIsNone(Q.boundary(s))
            self.assertEqual(p["rr1"],2)
            self.assertEqual(p["rr2"],3)
            self.assertAlmostEqual(p["ounces_per_usd_risk"]*abs(s["entry"]-s["sl"]),1)
    def test_original_wider_not_tightened(self):
        s=Q.reprice(sig(),7.5)
        r,p=Q.plan(s,candles())
        self.assertEqual(r["risk_pips"],75)
        self.assertEqual(p["stop_binding"],"detector stop")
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
        self.assertEqual(p["stop_binding"],"reaction plus clearance")
    def test_incomplete_and_future(self):
        self.assertIsNone(Q.plan(sig(),candles()[:-1])[0])
        future=dict(time=T,open=2000,high=2001,low=1980,close=2000)
        self.assertEqual(Q.plan(sig(),candles()+[future])[0],Q.plan(sig(),candles())[0])
    def test_adjacent_liquidity_both_sides(self):
        for side in ("BUY","SELL"):
            sign=1 if side=="BUY" else -1
            edge="low" if sign==1 else "high"
            c=candles()
            # A larger earlier wick, then a newer small pivot closer to entry.
            # The local pivot is too shallow to identify the older liquidity.
            c[10][edge]=2000-sign*6.5
            c[40][edge]=2000-sign*2
            s,p=Q.plan(sig(side),c)
            self.assertEqual(p["state"],"passed")
            self.assertEqual(p["local_reaction"],2000-sign*2)
            self.assertEqual(p["structural_invalidation"],2000-sign*6.5)
            self.assertAlmostEqual(s["sl"],2000-sign*7.5)
            self.assertAlmostEqual(p["actual_clearance_pips"],10)
            self.assertEqual(p["protective_buffer"],1)
            self.assertTrue(p["nearby_liquidity_protected"])
            self.assertEqual(p["stop_binding"],"nearby liquidity extension")
            self.assertAlmostEqual(p["rr1"],2)
    def test_equal_high_liquidity_and_chain(self):
        c=candles()
        c[5]["high"]=2006
        c[20]["high"]=2006
        c[35]["high"]=2007.1
        c[50]["high"]=2002
        s,p=Q.plan(sig("SELL"),c)
        self.assertEqual(p["state"],"passed")
        self.assertEqual(s["sl"],2008.1)
        self.assertTrue(any(x["price"]==2007.1 for x in p["nearby_liquidity_protected"]))
        # A strict swing is not needed for repeated equal highs.
        self.assertTrue(any(x["kind"]=="equal high liquidity" and x["price"]==2006 for x in Q.nearby_liquidity(c,T,5,-1,2000,1)))
    def test_stop_above_cap_is_held_not_clamped(self):
        c=candles()
        c[10]["high"]=2008.8
        c[30]["high"]=2009.2
        c[50]["high"]=2002
        s,p=Q.plan(Q.reprice(sig("SELL"),8),c)
        self.assertIsNone(s)
        self.assertGreater(p["required_pips"],100)
    def test_buffer_uses_live_spread(self):
        c=candles()
        c[-1]["high"]=2005.5
        s,p=Q.plan(sig("SELL"),c,{"bid":1999.3,"ask":2000.7})
        self.assertEqual(p["state"],"passed")
        self.assertAlmostEqual(p["protective_buffer"],2.8)
        self.assertGreaterEqual(p["actual_clearance_pips"],28)
        self.assertAlmostEqual(s["sl"],2008.3)
    def test_distant_unrelated_level_and_future_liquidity_not_chased(self):
        c=candles()
        c[10]["high"]=2018
        c[40]["high"]=2002
        s,p=Q.plan(sig("SELL"),c)
        self.assertEqual(s["sl"],2006)
        self.assertEqual(p["nearby_liquidity_protected"],[])
        future=dict(time=T,open=2000,high=2007,low=1999,close=2000)
        self.assertEqual(Q.plan(sig("SELL"),c+[future]),(s,p))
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
        self.assertEqual(b["fixed_target_alternatives"]["100"]["status"],"TP2")
        self.assertEqual(b["alternatives"]["100"]["status"],"pending")
        self.assertAlmostEqual(b["observed_max_stop_overshoot_pips"],10)
    def test_legacy_incomplete_loss_review_remains_unchanged(self):
        import sqlite3,json,datetime as dt
        from signal_tracking import LEGACY_VERSION
        c=sqlite3.connect(":memory:");self.addCleanup(c.close);c.row_factory=sqlite3.Row
        c.execute("CREATE TABLE signals(id integer,status text,tracking_version text)")
        c.execute("INSERT INTO signals VALUES(4,'SL',?)",(LEGACY_VERSION,))
        Q.schema(c)
        evidence={"state":"pending","alternatives":{"80":{"status":"pending"}}}
        c.execute("INSERT INTO quality_loss_research VALUES(4,?)",(json.dumps(evidence),))
        Q.advance(c,[dict(time=T,open=2000,high=2001,low=1999,close=2000)],T+60)
        self.assertEqual(json.loads(c.execute("SELECT evidence FROM quality_loss_research WHERE signal_id=4").fetchone()[0]),evidence)

    def test_pip(self):
        self.assertIsNone(Q.plan(sig(),candles(),pip=.01)[0])
if __name__=="__main__": unittest.main()
