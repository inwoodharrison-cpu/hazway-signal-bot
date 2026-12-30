"""Rejected-only cohort provenance, current vs legacy, no fabricated training evidence."""
import json
import sqlite3
import unittest
from opportunity_review import capture_scan, advance, report, schema
from desk_forward import BAR_INTEGRITY_VERSION
from execution_review import report as execution_report
from strategy_direct import schema as direct_schema, case_key


def sig(name,time=240):
    return {"strat":name,"tf":"1","side":"BUY","time":time,"entry":100,"sl":98,"tp1":104,"tp2":106}


class OpportunityIntegrity(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        schema(self.con)
        direct_schema(self.con)
        self.con.execute("CREATE TABLE desk_cases(case_id TEXT,selection TEXT)")

    def add(self,name,result=None,at=301,time=240):
        s=sig(name,time)
        capture_scan(self.con,at,{"detected":[s],"rejected":[{"strategy":name,"time":time,"side":"BUY","reason":"stale quote"}]})
        cid=case_key(s)
        if result is not None:
            self.con.execute("UPDATE opportunity_rejections SET result=? WHERE id=?",(json.dumps(result),cid))
        return cid

    def test_published_reviewed_legacy_gap_and_resolved_cohorts_match(self):
        current={"status":"TP2","R":2.375,"tp1":True,"integrity_version":BAR_INTEGRITY_VERSION}
        published=self.add("published",current)
        reviewed=self.add("council",current)
        both=self.add("both",current)
        direct_held=self.add("held",current)
        for k,signal in ((published,123),(both,124),(direct_held,None)):
            raw={"signal":{"strat":"s","side":"BUY"}}
            self.con.execute("INSERT INTO strategy_direct_cases VALUES (?,?,?,?)",(k,300,json.dumps(raw),signal))
        self.con.executemany("INSERT INTO desk_cases VALUES (?,?)",[(reviewed,None),(both,"reviewed")])
        self.add("negative",{"status":"SL","R":-1.125,"integrity_version":BAR_INTEGRITY_VERSION})
        legacy=self.add("legacy",{"status":"TP2","R":999})
        self.add("pending")
        self.add("gap",{"status":"data_gap","integrity_version":BAR_INTEGRITY_VERSION})
        self.add("no_fill",{"status":"unfilled","integrity_version":BAR_INTEGRITY_VERSION})
        self.add("bad",{"status":"TP2","R":True,"integrity_version":BAR_INTEGRITY_VERSION})
        r=report(self.con,now=500)
        self.assertEqual((r["assessed"],r["later_published"],r["later_reviewed"],r["rejected_only"]),(10,2,1,7))
        v=r["groups"]["stale quote"]
        self.assertEqual((v["candidates"],v["resolved"],v["positive_modelled_R"],v["negative_modelled_R"]),(7,2,1,1))
        self.assertEqual(v["total_R"],1.25)
        self.assertEqual((v["legacy_unverified"],v["pending"],v["unresolved_or_unfilled"]),(1,1,3))
        self.assertEqual(r["coverage"],v)
        legacy_example=next(x for x in r["recent"] if x["id"]==legacy)
        self.assertEqual(legacy_example["result"],{"status":"legacy_unverified"})
        self.assertEqual(json.loads(self.con.execute("SELECT result FROM opportunity_rejections WHERE id=?",(legacy,)).fetchone()[0])["R"],999)
        e=execution_report(self.con,now=500)["rejection_benchmark"]
        self.assertEqual((e["captured"],e["later_published"],e["later_reviewed"],e["examined"]),(10,2,1,7))
        self.assertEqual(e["coverage"],v)
        self.assertEqual(e["statuses"]["positive_modelled_R"],1)

    def test_new_outcomes_versioned_and_no_gap_or_unconfirmed_credit(self):
        good=self.add("good")
        ahead=self.add("future_confirmation",time=300)
        minutes=[{"time":360,"open":100,"high":101,"low":99,"close":100},
                 {"time":420,"open":100,"high":107,"low":100,"close":106}]
        advance(self.con,minutes,480)
        r=report(self.con,480)
        results={x["id"]:x["result"] for x in r["recent"]}
        self.assertEqual(results[good]["integrity_version"],BAR_INTEGRITY_VERSION)
        self.assertEqual(results[good]["status"],"TP2")
        self.assertEqual(results[ahead]["status"],"unconfirmed_at_observation")
        self.assertNotIn("R",results[ahead])
        gap=self.add("gap")
        advance(self.con,[minutes[0],{**minutes[1],"time":480}],540)
        r=report(self.con,540)
        result=next(x["result"] for x in r["recent"] if x["id"]==gap)
        self.assertEqual(result["status"],"data_gap")
        self.assertNotIn("R",result)
        self.assertEqual(r["coverage"]["resolved"],1)

if __name__=="__main__":unittest.main()
