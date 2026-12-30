import unittest
from unittest.mock import patch
import strategies as SG
import trade_quality as Q
from tests.test_trade_quality import sig,candles,T

class ZoneStop(unittest.TestCase):
    def test_farther_edge_and_wick_symmetry(self):
        self.assertAlmostEqual(SG.protective_zone_stop("BUY",99,95,2),94.6)
        self.assertAlmostEqual(SG.protective_zone_stop("BUY",93,95,2),92.6)
        self.assertAlmostEqual(SG.protective_zone_stop("SELL",101,105,2),105.4)
        self.assertAlmostEqual(SG.protective_zone_stop("SELL",109,105,2),109.4)
        with self.assertRaises(ValueError):SG.protective_zone_stop("INVALID",100,101,2)

    def test_known_active_zone_only(self):
        z={"type":"D","top":98.,"bot":90.,"known":100,"a":2.}
        self.assertEqual(SG._matching_sweep_zones([z],[],"BUY",200,94),[z])
        self.assertEqual(SG._matching_sweep_zones([z],[],"BUY",100,94),[])
        self.assertEqual(SG._matching_sweep_zones([z],[{"time":150,"close":89.}],"BUY",200,94),[])
        self.assertEqual(SG._matching_sweep_zones([z],[{"time":250,"close":89.}],"BUY",200,94),[z])
        s={"type":"S","top":110.,"bot":102.,"known":100,"a":2.}
        self.assertEqual(SG._matching_sweep_zones([s],[{"time":150,"close":111.}],"SELL",200,106),[])

    def test_sweep_inside_zone_uses_distal(self):
        start=1798653600
        c=[dict(time=start+i*900,open=100.,high=102.,low=98.,close=100.) for i in range(20)]
        c[5].update(low=95.)
        c[10].update(low=94.,open=96.,close=100.)
        z={"type":"D","top":98.,"bot":90.,"known":start,"a":2.}
        with patch.object(SG,"_bars_up",return_value=[]),patch.object(SG,"_sd_zones",return_value=[z]):
            got=SG.swing_sweep(c,zone_tf=60,tf=15)
        chosen=[x for x in got if x["side"]=="BUY" and x["time"]==c[10]["time"]]
        self.assertTrue(chosen,got)
        self.assertLess(chosen[0]["sl"],90)

    def test_fvg_retest_protects_deep_wick(self):
        start=1798653600
        c=[dict(time=start+i*900,open=100.,high=101.,low=99.,close=100.) for i in range(54)]
        c[51].update(open=100.5,high=105.,low=100.,close=104.)
        c[52].update(open=104.,high=106.,low=103.,close=105.)
        c[53].update(open=102.,high=105.,low=98.,close=104.)
        got=SG.fvg_retest(c)
        chosen=[s for s in got if s["side"]=="BUY" and s["time"]==c[53]["time"]]
        self.assertTrue(chosen,got)
        self.assertLess(chosen[0]["sl"],98.)

    def test_wide_research_does_not_change_production_boundary(self):
        c=candles();c[-1]["high"]=2012.
        original=Q.reprice(sig("SELL"),8)
        live,proof=Q.plan(original,c)
        self.assertIsNone(live)
        wide,pr=Q.research_plan(original,c,max_pips=200)
        self.assertTrue(pr["research_only"])
        self.assertIsNotNone(wide,pr)
        self.assertGreater(wide["risk_pips"],100)
        self.assertIsNotNone(Q.boundary(wide))
        self.assertEqual(Q.MAX_PIPS,100)

if __name__=="__main__":unittest.main()
