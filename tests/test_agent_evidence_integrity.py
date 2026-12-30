import datetime as dt
import json
import sqlite3
import unittest
from agent_evidence import report
from desk_forward import BAR_INTEGRITY_VERSION,VERSION

class AgentEvidenceTests(unittest.TestCase):
    def test_current_legacy_and_malformed_evidence_are_separate(self):
        c=sqlite3.connect(":memory:")
        c.execute("CREATE TABLE desk_cases(case_id TEXT PRIMARY KEY,confirmed_at REAL,evidence TEXT)")
        c.execute("CREATE TABLE desk_forward(case_id TEXT,version TEXT,variant TEXT,result TEXT,PRIMARY KEY(case_id,version,variant))")
        vote={"signal":{"side":"BUY"},"votes":[{"agent":"head","dir":"BUY"},{"agent":"head","dir":"BUY"},{"agent":"risk","dir":"SELL"},{"agent":"doctor","veto":True},None,{"agent":[]}]}
        for i,result in enumerate([
          {"R":2,"integrity_version":BAR_INTEGRITY_VERSION},
          {"R":8},
          {"R":True,"integrity_version":BAR_INTEGRITY_VERSION},
          {"R":float("nan"),"integrity_version":BAR_INTEGRITY_VERSION},
          {"R":float("inf"),"integrity_version":BAR_INTEGRITY_VERSION},
          {"status":"data_gap","integrity_version":BAR_INTEGRITY_VERSION},
        ]):
            c.execute("INSERT INTO desk_cases VALUES(?,?,?)",(str(i),i,json.dumps(vote)))
            c.execute("INSERT INTO desk_forward VALUES(?,?,?,?)",(str(i),VERSION,"original",json.dumps(result)))
        c.execute("INSERT INTO desk_cases VALUES(?,?,?)",("malformed",10,"[]"))
        r=report(c,now=100)
        self.assertEqual(r["cases_examined"],6)
        self.assertEqual(r["roles"]["head"]["agreement_outcomes"],{"resolved":1,"candidate_mean_R":2.0})
        self.assertEqual(r["roles"]["head"]["legacy_agreement_outcomes"],{"resolved":1,"candidate_mean_R":8.0})
        self.assertEqual(r["roles"]["risk"]["opposition_outcomes"]["candidate_mean_R"],2)
        self.assertEqual(r["roles"]["doctor"]["vetoes"],6)
        self.assertEqual(r["roles"]["doctor"]["veto_outcomes"],{"resolved":1,"candidate_mean_R":2.0})
        self.assertEqual(r["roles"]["doctor"]["legacy_veto_outcomes"],{"resolved":1,"candidate_mean_R":8.0})
        self.assertEqual(r["role_coverage"]["roles_with_current_directional_outcomes"],2)
        self.assertEqual(r["role_coverage"]["roles_with_current_veto_outcomes"],1)
        self.assertEqual(r["forward_integrity"]["counts"],{"current_resolved":1,"legacy_resolved":1,"no_finite_resolved_R":4,"malformed_case":1})
        # Rejects NaN at the API boundary.
        json.dumps(r,allow_nan=False)

    def test_conflicting_same_case_votes_excluded_not_invented(self):
        c=sqlite3.connect(":memory:")
        c.execute("CREATE TABLE desk_cases(case_id TEXT PRIMARY KEY,confirmed_at REAL,evidence TEXT)")
        c.execute("CREATE TABLE desk_forward(case_id TEXT,version TEXT,variant TEXT,result TEXT)")
        d={"signal":{"side":"BUY"},"votes":[{"agent":"head","dir":"BUY"},{"agent":"head","dir":"SELL"},
             {"agent":"risk","dir":"BUY","veto":False},{"agent":"risk","dir":"BUY","veto":"true"},
             {"agent":"analyst","dir":"NEUTRAL"}]}
        c.execute("INSERT INTO desk_cases VALUES('x',1,?)",(json.dumps(d),))
        c.execute("INSERT INTO desk_forward VALUES('x',?,'original',?)",(VERSION,json.dumps({"R":2,"integrity_version":BAR_INTEGRITY_VERSION})))
        r=report(c)
        self.assertEqual(r["roles"]["head"]["conflicting_votes"],1)
        self.assertEqual(r["roles"]["risk"]["conflicting_votes"],1)
        self.assertEqual(r["roles"]["head"]["agreement_outcomes"]["resolved"],0)
        self.assertEqual(r["roles"]["analyst"]["neutral_votes"],1)
        self.assertEqual(r["role_coverage"]["roles_with_current_directional_outcomes"],0)
        self.assertEqual(r["role_coverage"]["conflicting_vote_cases_by_role"],2)

    def test_transfers_only_count_actual_valid_unique_roles(self):
        c=sqlite3.connect(":memory:")
        now=1000; stamp=dt.datetime.fromtimestamp(995,dt.timezone.utc).isoformat()
        valid={"id":"a","agent":"listener","recipient":"dappa","status":"ok","kind":"market_data","t":stamp,"note":"private price"}
        bad=[{**valid,"id":"b","status":"failed"},{**valid,"id":"c","recipient":"unknown"},
             {**valid,"id":"d","t":"not-a-clock"},{**valid,"id":"e","recipient":"listener"}]
        r=report(c,[valid,valid,*bad],now)
        self.assertEqual(r["transfer_coverage"]["recorded_events"],1)
        self.assertEqual(r["roles"]["listener"]["transfers"]["sent"],1)
        self.assertEqual(r["roles"]["dappa"]["transfers"]["received"],1)
        self.assertEqual(r["roles"]["dappa"]["transfers"]["last_age_s"],5)
        self.assertNotIn("private price",json.dumps(r))
