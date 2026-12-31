"""Regression for the frozen Gold candidate research path; synthetic fixtures only."""
import unittest
from scanner import gold_candidate_challenge as C

class GoldCandidateChallenge(unittest.TestCase):
    def test_complete_bid_ask_and_mid_required(self):
        t=C.EVAL
        def bar(t,complete=True):
            z=lambda o: {"o":str(o),"h":str(o+1),"l":str(o-1),"c":str(o)}
            return {"time":str(t),"complete":complete,"mid":z(3500),"bid":z(3499.8),"ask":z(3500.2)}
        raw=[bar(t),bar(t+60,False),bar(t+120)]
        self.assertEqual([x[0] for x in C.native_rows(raw)],[t,t+120])
        bad=bar(t);bad["ask"]["o"]="3499";self.assertEqual(C.native_rows([bad]),[])
        conflicting=bar(t);conflicting["mid"]["h"]="3502";self.assertEqual(C.native_rows([raw[0],conflicting]),[])

    def test_stop_first_and_gap_unknown(self):
        t=C.EVAL
        a=(100.2,112.2,93.2,100.2);b=(99.8,111.8,92.8,99.8);m=(100.,112.,93.,100.)
        model=(0,100.25,1,6.,.4,5)
        r=C.result_path([(t,m,b,a)],model,100)
        self.assertFalse(r["hit"])
        self.assertLess(r["r"],0)
        self.assertLess(r["stress_R"],r["r"])
        m=(100.,101.,99.,100.);b=(99.8,100.8,98.8,99.8);a=(100.2,101.2,99.2,100.2)
        r=C.result_path([(t,m,b,a),(t+120,m,b,a)],model,100)
        self.assertIsNone(r["r"])
        self.assertEqual(r["status"],"missing minute path")

    def test_coarse_basis_guard(self):
        t=C.EVAL
        m=(3500.,3501.,3499.,3500.);b=(3499.8,3500.8,3498.8,3499.8);a=(3500.2,3501.2,3499.2,3500.2)
        rows=[(t+i*60,m,b,a) for i in range(-25,2)]
        mid=C.mid_rows(rows);idx={r[0]:i for i,r in enumerate(rows)}
        s,why=C.flow_geometry({"t":t,"side":1,"venue_close_bucket":3520},rows,idx,mid)
        self.assertIsNone(s);self.assertIn("basis",why)
        s,why=C.flow_geometry({"t":t,"side":1,"venue_close_bucket":3500},rows,idx,mid)
        self.assertIsNone(why);self.assertEqual(s["tf"],5);self.assertGreaterEqual(s["risk_pips"],60)

if __name__=="__main__":unittest.main()
