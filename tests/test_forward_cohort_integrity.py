"""Report-only current/legacy evidence separation across forward and training."""
import json,sqlite3,types,unittest
import desk_forward as D
import training_center as T
from decision_audit import VERSION as AB
NOW=T.bounds("2026-12-29")[0]+300

def result(r,version=D.BAR_INTEGRITY_VERSION,status="TP2"):
    return {"status":status,"R":r,"tp1":True,"cost_R":.03,"integrity_version":version}
def case(i):
    return {"forward_version":D.VERSION,"strategy":"Gold","confirmed_at":NOW+i*60,"score":9,"decision":"TAKE",
        "signal":{"side":"BUY","decision_audit":{"version":AB,"state":"recorded","alternatives":{"analyst":{"changed":True,"without_vote_approved":False}}},
                  "head_challenge":{"version":"head-challenge-v1","verdict":"would hold","failed":["Room"]}},
        "votes":[{"agent":"analyst","dir":"SELL","veto":False},{"agent":"head","dir":"BUY","veto":False}]}
class Cohorts(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(":memory:");self.c.row_factory=sqlite3.Row;self.addCleanup(self.c.close)
        self.c.execute("CREATE TABLE desk_cases(case_id text PRIMARY KEY,confirmed_at real,evidence text,selection text)")
        D.schema(self.c)
    def add(self,i,original,structural=None,retrace=None):
        d=case(i);key=str(i)
        self.c.execute("INSERT INTO desk_cases VALUES(?,?,?,?)",(key,d["confirmed_at"],json.dumps(d),"recorded"))
        for k,r in (("original",original),("structural",structural),("retracement_25",retrace)):
            if r is not None:self.c.execute("INSERT INTO desk_forward(case_id,version,variant,result) VALUES(?,?,?,?)",(key,D.VERSION,k,json.dumps(r)))
    def test_forward_mixed_pairs_never_current_or_legacy_comparisons(self):
        self.add(1,result(2),result(3),{"status":"unfilled","integrity_version":D.BAR_INTEGRITY_VERSION})
        self.add(2,result(10,"legacy"),result(11),result(12,"legacy"))
        self.add(3,result(-1,"legacy"),result(-.5,"legacy"),result(2))
        self.add(4,result(True),result(2))
        r=D.report(self.c)
        self.assertEqual(r["score_groups"]["all_reviewed"]["resolved"],1)
        self.assertEqual(r["legacy_descriptive"]["score_groups"]["all_reviewed"]["resolved"],2)
        self.assertEqual(r["paired_execution"]["pairs"],1)
        self.assertEqual(r["legacy_descriptive"]["paired_execution"]["pairs"],1)
        self.assertEqual(r["entry_comparison"]["retracement_25"]["pairs"],1)
        self.assertEqual(r["legacy_descriptive"]["entry_comparison"]["retracement_25"]["pairs"],1)
        v=r["directional_vote_diagnostics"]["analyst"]
        self.assertEqual(v["opposition_candidate_mean_R"],2)
        self.assertIsNone(v["signed_outcome_R"])
        self.assertEqual(r["decision_audit"]["roles"]["analyst"]["would_remove"]["resolved"],1)
        self.assertEqual(r["decision_audit"]["roles"]["analyst"]["legacy_would_remove"]["resolved"],2)
        self.assertEqual(r["decision_audit"]["roles"]["analyst"]["unclassifiable"],1)
    def test_training_current_and_legacy_and_pending_separate(self):
        self.add(1,result(2));self.add(2,result(8,"legacy"));self.add(3,None);self.add(4,result(float("nan")))
        r=T.cohort(types.SimpleNamespace(db=lambda:self.c),"2026-12-29")
        self.assertEqual(r["integrity_version"],D.BAR_INTEGRITY_VERSION)
        self.assertEqual(r["integrity_counts"],{"current":1,"legacy":1,"pending":1,"invalid":1})
        self.assertEqual(r["groups"]["all_reviewed"]["resolved"],1)
        self.assertEqual(r["groups"]["all_reviewed"]["total_R"],2)
        self.assertEqual(r["legacy_groups"]["all_reviewed"]["total_R"],8)
        self.assertEqual(r["roles"]["analyst"]["opposition_candidate_mean_R"],2)
        self.assertIsNone(r["roles"]["analyst"]["signed_R_per_vote"])
        self.assertEqual(len(r["cases"]),4)
        json.dumps(r,allow_nan=False)
if __name__=="__main__":unittest.main()
