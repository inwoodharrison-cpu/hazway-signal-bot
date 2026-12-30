"""Bounded actual scan coverage, not synthetic fills or unrecorded cycles."""
import json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from scanner import scan_funnel as F
NOW=1800000900
candidate={"strat":"Gold","tf":"5","side":"BUY","time":1800000000,"entry":98765.4321}
rejected={"strategy":"Gold","tf":"5","side":"BUY","time":1800000000,"entry":98765.4321}
def audit(state="published"):
    return {"detected":[candidate],"rejected":[],
      "funnel":{"version":"scan-funnel-v1","mode":"strategy_direct","armed":4,"detected":1,"timing_held":0,"timing_eligible":1,"conflict_held":0,
                "attempted":1,"published":int(state=="published"),"pending":int(state=="pending"),"held_or_error":int(state=="held")},
      "detector_counts":[{"strategy":"Gold","recent_expired":[{"side":"SELL","tf":"5","confirmed_at":1800000300,"age_s":170}]}]}
class Funnel(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/"private.sqlite"
    def init(self):
        with sqlite3.connect(self.path) as c:c.execute("CREATE TABLE training_scan_audit(at real primary key,evidence text)")
    def add(self,age,d):
        with sqlite3.connect(self.path) as c:c.execute("INSERT INTO training_scan_audit VALUES(?,?)",(NOW-age,json.dumps(d)))
    def test_absent_does_not_create_and_empty_table_not_no_candidates(self):
        self.assertIsNone(F.summary(self.path,NOW)["counts"]);self.assertFalse(self.path.exists())
        self.init();r=F.summary(self.path,NOW)
        self.assertEqual(r["state"],"no_recorded_cycles");self.assertIsNone(r["versioned_stage_counts"])
    def test_actual_pending_not_trade_dedup_legacy_coverage(self):
        self.init();self.add(10,audit("pending"));self.add(20,audit("published"))
        self.add(30,{"detected":[candidate],"rejected":[rejected]})
        self.add(40,{"detected":[],"rejected":[]})
        self.add(50,{"detected":[candidate],"rejected":[],"funnel":{"version":"scan-funnel-v1","mode":"strategy_direct"}})
        self.add(60,{"detected":[]})
        self.add(F.HOURS*3600+1,audit())
        r=F.summary(self.path,NOW);c=r["counts"];s=r["versioned_stage_counts"]
        self.assertEqual((c["stored_cycles"],c["legacy_cycles"],c["versioned_cycles"],c["invalid_versioned_cycles"],c["malformed_cycles"]),(6,2,2,1,1))
        self.assertEqual((c["distinct_detected"],c["distinct_timing_held"],c["cycles_no_detected"]),(1,1,1))
        self.assertEqual((s["attempted"],s["pending"],s["published"],s["held_or_error"]),(2,1,1,0))
        self.assertEqual((c["distinct_near_expiry_180"],c["distinct_near_expiry_300"]),(1,1))
        raw=json.dumps(r);self.assertNotIn("98765.4321",raw);self.assertNotIn("private.sqlite",raw)
    def test_bounds_and_unknown_version(self):
        self.init();self.add(10,audit());self.add(11,audit())
        with patch.object(F,"MAX_ROWS",1):
            c=F.summary(self.path,NOW)["counts"];self.assertEqual(c["uninspected_cycles"],1)
        with patch.object(F,"MAX_INSPECT_BYTES",1):
            self.assertEqual(F.summary(self.path,NOW)["counts"]["uninspected_cycles"],2)
if __name__=="__main__":unittest.main()
