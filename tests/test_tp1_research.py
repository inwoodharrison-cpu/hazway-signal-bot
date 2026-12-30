import unittest
import numpy as np
from tools.tp1_research import outcome,summarize,PART
T=1798653600 # Wednesday
def data(*rows):return np.array([(T+i*60,*r,0.) for i,r in enumerate(rows)],float)
class TargetEvidence(unittest.TestCase):
    def test_stop_first_if_tp1_also_seen(self):
        a=data((100,122,89,100))
        r=outcome(a,0,100,1,10,3600,T+600)
        self.assertFalse(r["hit"])
        self.assertEqual(r["status"],"stop_before_tp1")
    def test_banked_partial_and_cost_adjusted_be(self):
        a=data((101,121,100,120),(120,121,99,100))
        r=outcome(a,0,100,1,10,3600,T+600)
        self.assertTrue(r["hit"])
        self.assertEqual(r["status"],"be_after_tp1")
        self.assertAlmostEqual(r["r"],PART*2)
    def test_two_targets(self):
        a=data((101,131,101,130))
        r=outcome(a,0,100,1,10,3600,T+600)
        self.assertTrue(r["hit"])
        self.assertEqual(r["status"],"tp2")
        self.assertAlmostEqual(r["r"],PART*2+(1-PART)*3)
    def test_missing_data_counted_not_assigned_a_win(self):
        a=data((100,101,99,100),(100,130,99,100));a[1,0]+=60
        r=outcome(a,0,100,1,10,3600,T+600)
        self.assertFalse(r["hit"]);self.assertIsNone(r["r"])
        out=summarize([r,{"hit":True,"r":.8,"status":"be_after_tp1"}],2,{},0)
        self.assertEqual(out["entered"],2);self.assertEqual(out["tp1_lower_bound_pct"],50.)
        self.assertEqual(out["unknown_runner_or_entry_outcomes"],1)
        self.assertLess(out["wilson_lower_95_pct"],50)
if __name__=="__main__":unittest.main()
