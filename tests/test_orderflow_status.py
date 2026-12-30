import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scanner import orderflow_status as S
from scanner import orderflow_evidence as E
from scanner import elder_freeze as F
from tests import test_elder_freeze as fixtures
T,END=fixtures.T,fixtures.END

M=E.MINUTE
CHECK=6_000_002
EDGE=CHECK//M*M

class OrderflowStatus(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"private-path-sentinel.db"
    def add(self,t,id_,px="987654.321",qty="12345.67",delay=2):
        tr=[dict(e="aggTrade",s="XAUUSDT",a=id_,T=t+1,p=px,q=qty,m=False)]
        k=[t,px,px,px,px,qty,t+M-1,"0",1,qty]
        self.assertEqual(E.admit(self.db,t,tr,k,first=t-1,last=t+M,observed_at=t+M+delay,
                                 continuous=True,requested_at=t+M),"admitted")
    def test_absent_file_table_and_no_initialization(self):
        x=S.summary(self.db,CHECK)
        self.assertEqual(x["database_state"],"not_found")
        self.assertFalse(self.db.exists())
        with sqlite3.connect(self.db) as c:c.execute("CREATE TABLE unrelated(x)")
        before=self.db.read_bytes()
        x=S.summary(self.db,CHECK)
        self.assertEqual(x["venue_evidence"]["state"],"not_initialized")
        self.assertEqual(x["prospective"]["state"],"not_initialized")
        self.assertEqual(before,self.db.read_bytes())
        self.assertEqual(x["source_entitlement"],"not_verified")
        self.assertEqual(x["live_source_validation"],"not_assessed")
        self.assertFalse(x["strategy_activation"])
    def test_recent_denominator_contiguous_suffix_no_raw(self):
        for i in range(3):self.add(EDGE-(3-i)*M,500001+i)
        before=self.db.read_bytes()
        x=S.summary(self.db,CHECK)
        v=x["venue_evidence"];r=v["recent"]
        self.assertEqual(v["state"],"partial_recent_window")
        self.assertEqual((r["expected_completed_minutes"],r["receipt_checked_minutes"],r["missing_minutes"],r["contiguous_verified_suffix_minutes"]),(60,3,57,3))
        self.assertEqual(v["retained"]["admitted_labels"],3)
        self.assertEqual(before,self.db.read_bytes())
        payload=json.dumps(x)
        for secret in ("987654.321","12345.67","500001","private-path-sentinel","\"ladder\"","first_id","digest"):
            self.assertNotIn(secret,payload)
    def test_gap_conflict_future_unobserved_invalid_and_retention(self):
        for i in range(5):self.add(EDGE-(5-i)*M,i+1)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE orderflow_minute_evidence SET status='conflict',ladder=NULL,total=NULL,delta=NULL WHERE minute=?",(EDGE-4*M,))
            c.execute("UPDATE orderflow_minute_evidence SET version=99 WHERE minute=?",(EDGE-3*M,))
            c.execute("DELETE FROM orderflow_minute_evidence WHERE minute=?",(EDGE-2*M,))
        self.add(EDGE,6)
        r=S.summary(self.db,CHECK-1)["venue_evidence"]["recent"]
        self.assertEqual((r["receipt_checked_minutes"],r["conflict_minutes"],r["invalid_minutes"],r["not_observed_as_of_minutes"],r["missing_minutes"]),(1,1,1,1,56))
        v=S.summary(self.db,CHECK)["venue_evidence"]
        self.assertEqual(v["recent"]["contiguous_verified_suffix_minutes"],1)
        self.assertEqual(v["retained"]["noncompleted_or_invalid_time_rows"],1)
        v=S.summary(self.db,CHECK+E.RETENTION+M)["venue_evidence"]
        self.assertEqual(v["retention"]["older_history"],"unknown")
        self.assertEqual(v["retained"]["older_than_configured_time_bound"],5)
        self.assertEqual(v["recent"]["missing_minutes"],60)
    def test_cross_id_break_and_storage_bounds(self):
        self.add(EDGE-2*M,1);self.add(EDGE-M,3)
        r=S.summary(self.db,CHECK)["venue_evidence"]["recent"]
        self.assertEqual((r["receipt_checked_minutes"],r["invalid_minutes"],r["contiguous_verified_suffix_minutes"]),(1,1,0))
        with patch.object(E,"MAX_MINUTES",1):
            self.assertEqual(S.summary(self.db,CHECK)["venue_evidence"]["state"],"storage_bound_exceeded")
    def test_corrupt_schema_does_not_leak_error(self):
        with sqlite3.connect(self.db) as c:c.execute("CREATE TABLE orderflow_minute_evidence(secret_path TEXT)")
        x=S.summary(self.db,CHECK)
        self.assertEqual(x["venue_evidence"]["state"],"storage_unavailable_or_invalid")
        self.assertNotIn("secret_path",json.dumps(x))
    def test_cache_amortizes_status_reads_without_faking_check_clock(self):
        with patch.object(S,"_STATUS_CACHE",None),patch.object(S,"summary",wraps=S.summary) as inner:
            first=S.cached_summary(self.db,CHECK)
            first["database_state"]="mutated consumer"
            second=S.cached_summary(self.db,CHECK+5000)
            self.assertEqual(second["database_state"],"not_found")
            self.assertEqual(second["as_of_ms"],CHECK)
            self.assertEqual(inner.call_count,1)
            third=S.cached_summary(self.db,CHECK+S.STATUS_CACHE_MS)
            self.assertEqual(third["as_of_ms"],CHECK+S.STATUS_CACHE_MS)
            self.assertEqual(inner.call_count,2)
            self.assertFalse(self.db.exists())

    def test_endpoint_public_aggregate_and_no_creation(self):
        import server
        from fastapi.testclient import TestClient
        with patch.object(server,"DB_PATH",str(self.db)):
            res=TestClient(server.app).get("/api/desk/orderflow-status")
        self.assertEqual(res.status_code,200)
        self.assertEqual(res.headers["cache-control"],"no-store")
        self.assertEqual(res.json()["database_state"],"not_found")
        self.assertFalse(self.db.exists())

class LedgerStatus(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.ProspectiveFreeze()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.db=self.fixture.db
        self.fixture.prior()
    def declared(self,level="poc"):
        return self.fixture.declare(level=level)["case_id"]
    def status(self,stamp=END+F.DECISION_GRACE_MS+1):
        return S.summary(self.db,max(stamp,S.RECENT_MINUTES*M))["prospective"]
    def test_pending_frozen_unavailable_and_overdue(self):
        p=self.declared("poc");q=self.declared("vah");r=self.declared("val")
        self.fixture.populate()
        self.assertEqual(self.fixture.freeze(p)["state"],"frozen")
        self.assertEqual(self.fixture.freeze(q,when=END+F.DECISION_GRACE_MS+1)["state"],"unavailable")
        x=self.status()
        self.assertEqual(x["state"],"inspected")
        self.assertEqual(x["counts"],{"declared_rows":3,"observation_rows":2,"pending":1,"pending_past_deadline":1,
                                     "frozen":1,"frozen_matched":1,"frozen_not_observed":0,"unavailable":1,
                                     "corrupt_cases":0,"uninspected_cases":0,"orphan_observations":0})
        raw=json.dumps(x)
        for secret in (p,q,r,"2012","window_evidence_digest","venue_receipts","profile_digest"):
            self.assertNotIn(secret,raw)
    def test_frozen_nonmatch_and_postfreeze_conflict_remain_frozen_copy(self):
        key=self.declared();self.fixture.populate(matched=False)
        self.assertEqual(self.fixture.freeze(key)["venue_evidence"]["status"],"not_observed")
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE orderflow_minute_evidence SET status='conflict',ladder=NULL WHERE minute=?",(T,))
        x=self.status()
        self.assertEqual(x["counts"]["frozen_not_observed"],1)
        self.assertIn("not current source revalidation",x["snapshot_scope"])
    def test_uninspected_counts_not_falsely_verified(self):
        key=self.declared();self.fixture.populate();self.fixture.freeze(key)
        with patch.object(S,"MAX_LEDGER_INSPECT_BYTES",1):
            x=self.status()
        self.assertEqual(x["state"],"partial_inspection")
        self.assertEqual((x["counts"]["uninspected_cases"],x["counts"]["frozen"]),(1,0))
    def test_corrupt_frozen_digest_and_oversize_payload(self):
        key=self.declared();self.fixture.populate();self.fixture.freeze(key)
        with sqlite3.connect(self.db) as c:
            c.execute("DROP TRIGGER elder_research_observations_no_update")
            c.execute("UPDATE elder_research_observations SET payload=? WHERE case_id=?",("SECRET_PAYLOAD_SENTINEL",key))
        x=self.status()
        self.assertEqual((x["state"],x["counts"]["corrupt_cases"]),("records_with_integrity_issues",1))
        self.assertNotIn("SECRET_PAYLOAD_SENTINEL",json.dumps(x))
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE elder_research_observations SET payload=? WHERE case_id=?",("x"*(F.MAX_OBSERVATION_BYTES+1),key))
        self.assertEqual(self.status()["counts"]["corrupt_cases"],1)
    def test_manifest_corruption_detected_even_if_outer_digest_rewritten(self):
        key=self.declared();self.fixture.populate();self.fixture.freeze(key)
        with sqlite3.connect(self.db) as c:
            c.execute("DROP TRIGGER elder_research_observations_no_update")
            raw=c.execute("SELECT payload FROM elder_research_observations WHERE case_id=?",(key,)).fetchone()[0]
            o=json.loads(raw);o["venue_receipts"][0]["delta"]="0"
            raw=F._json(o)
            c.execute("UPDATE elder_research_observations SET payload=?,digest=? WHERE case_id=?",(raw,F._hash(raw),key))
        self.assertEqual(self.status()["counts"]["corrupt_cases"],1)
    def test_over_capacity_or_incomplete_schema(self):
        self.declared("poc");self.declared("vah")
        with patch.object(F,"MAX_CASES",1):
            self.assertEqual(self.status()["state"],"storage_bound_exceeded")
        with sqlite3.connect(self.db) as c:c.execute("DROP TABLE elder_research_observations")
        self.assertEqual(self.status()["state"],"incomplete_storage_schema")

if __name__=="__main__": unittest.main()
