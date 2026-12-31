"""Current registry-specific evidence is forward only and profile exact."""
import contextlib,json,sqlite3,unittest
from scanner import candidate_forward as F,target_study as T
from scanner import jarvis_brain as J

NOW=1798724100
A={"id":"a"*20,"forward_name":"Gold candidate "+"a"*20+" · Liquidity sweep 5m","name":"Liquidity sweep 5m",
   "profile":{"tp1_pips":130,"mode":"structural 60–100p"}}
B={"id":"b"*20,"forward_name":"Gold candidate "+"b"*20+" · EMA pullback 5m","name":"EMA pullback 5m",
   "profile":{"tp1_pips":100,"mode":"structural 60–100p"}}

class CandidateForward(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:");T.schema(self.con)
        self.db=lambda:contextlib.nullcontext(self.con);self.n=0
    def write(self,name= A["forward_name"],session="LONDON",at=NOW-60,cap=100,entered=True,done=True,r=.4,hit=True,unknown=False):
        self.n+=1
        variant={"status":"open" if not done else "gap_unknown" if unknown else "BE" if hit else "SL",
                 "tp1_hit":hit,"net_R":None if unknown or not done else r}
        s={"strategy":name,"session":session,"observed":at,"version":T.VERSION,"cap_pips":cap,"entered":entered,"risk":8.,"spread":.3,
           "variants":{"130":variant,"100":{"status":"TP2","tp1_hit":True,"net_R":2.}}}
        self.con.execute("INSERT INTO prospective_target_cases VALUES(?,?,?,?,?,?,?,?)",(str(self.n),T.VERSION,at,name,session,json.dumps(s),int(done),at))
    def test_exact_candidate_target_cap_and_unknown(self):
        self.write()
        self.write(at=NOW-86460,r=-1.,hit=False,session="ASIA")
        self.write(at=NOW-120,done=False,hit=False)
        self.write(at=NOW-180,unknown=True,hit=False)
        self.write(at=NOW-240,entered=False,cap=None)
        self.write(at=NOW-300,cap=200)
        self.write(name="Liquidity sweep 5m") # generic alias is not a second member
        self.write(name="Gold candidate "+"c"*20+" · Liquidity sweep 5m")
        self.write(name=A["forward_name"],at=NOW+60) # future
        self.write(name=A["forward_name"],at=NOW-T.RETENTION-1) # outside window
        out=F.summary(self.db,[A,B],NOW);a=out[A["id"]];b=out[B["id"]]
        self.assertEqual(a["observed"],5);self.assertEqual(a["other_cap"],1)
        self.assertEqual(a["entered"],4);self.assertEqual(a["resolved"],2)
        self.assertEqual(a["unknown_or_open"],2);self.assertEqual(a["tp1_hits"],1)
        self.assertEqual(a["target_pips"],130);self.assertEqual(a["known_R"],-.6)
        self.assertAlmostEqual(a["stressed_R"],-.6625)
        self.assertEqual(a["resolved_utc_days"],2);self.assertEqual(a["held_or_unfilled"],1)
        self.assertFalse(a["research_screen"]);self.assertFalse(a["activation"])
        self.assertEqual({r["session"] for r in a["sessions"]},{"ASIA","LONDON"})
        self.assertEqual(b["entered"],0);self.assertIsNone(b["known_R"])
        self.assertNotIn("spread",json.dumps(a["sessions"]))
    def test_other_selected_target_is_not_best_of_four(self):
        self.write(name=B["forward_name"],r=-1.,hit=False)
        b=F.summary(self.db,[B],NOW)[B["id"]]
        self.assertEqual((b["target_pips"],b["known_R"],b["tp1_hits"]),(100,2.,1))
    def test_uninitialized_and_read_only(self):
        c=sqlite3.connect(":memory:")
        self.assertEqual(F.summary(lambda:contextlib.nullcontext(c),[A],NOW)[A["id"]]["state"],"awaiting forward study")
        self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospective_target_cases'").fetchone())
        c.close();self.con.execute("PRAGMA query_only=ON")
        self.assertEqual(F.summary(self.db,[A],NOW)[A["id"]]["state"],"recorded")
    def test_jarvis_reports_exact_forward_research_not_historical_winner(self):
        ctx={"gold_mode":True,"candidate_registry":{"forward":[{"name":A["name"],"state":"recorded","target_pips":130,"entered":4,"resolved":2,"tp1_hits":1,"stressed_R":-.6625}]}}
        answer=J._strategies(ctx,"which research strategies are profitable")
        self.assertIn("2/4 resolved",answer);self.assertIn("1/4 reached 130p",answer)
        self.assertIn("-0.66R stressed",answer);self.assertIn("not published trade results",answer)

if __name__=="__main__":unittest.main()
