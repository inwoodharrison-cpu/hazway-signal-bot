"""Observed quote activity on a bounded existing private archive; no collector."""
import json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from scanner import quote_activity as Q

START=1800000000
END=START+300
NOW=END+20

class Activity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"sensitive-archive.sqlite3"
    def init(self):
        with sqlite3.connect(self.path) as c:
            c.execute("CREATE TABLE ticks(boot text,seq integer,at real,received real,bid real,ask real,primary key(boot,seq))")
    def fill(self):
        self.init()
        with sqlite3.connect(self.path) as c:
            for i in range(30):
                t=START+5+i*10
                px=9876.54321+i*.01
                c.execute("INSERT INTO ticks VALUES(?,?,?,?,?,?)",("boot-secret",i,t-.1,t,px,px+.1))
    def test_absent_and_current_observed_proxy_no_raw_quote_values(self):
        out=Q.summary(self.path,NOW)
        self.assertEqual(out["reason"],"archive_not_found");self.assertFalse(self.path.exists())
        self.fill();before=self.path.read_bytes()
        out=Q.summary(self.path,NOW)
        self.assertEqual(out["state"],"observed_contiguous_samples")
        self.assertEqual(out["quote_activity"]["unique_provider_observations"],30)
        self.assertEqual(out["quote_activity"]["up_midpoint"],29)
        self.assertEqual(out["quote_activity"]["signed_quote_change_fraction"],1)
        self.assertEqual(out["end_exclusive_s"],END)
        self.assertEqual(before,self.path.read_bytes())
        payload=json.dumps(out)
        for secret in ("boot-secret","9876.54321","sensitive-archive"):
            self.assertNotIn(secret,payload)
        self.assertIn("not executed trades",out["scope"])
    def test_gap_boundary_clock_and_restart_do_not_admit_direction(self):
        self.fill()
        with sqlite3.connect(self.path) as c:c.execute("DELETE FROM ticks WHERE seq=10")
        x=Q.summary(self.path,NOW)
        self.assertEqual(x["state"],"gap");self.assertIsNone(x["quote_activity"])
        with sqlite3.connect(self.path) as c:
            c.execute("DELETE FROM ticks")
            for i in range(10):
                t=START+40+i*10
                c.execute("INSERT INTO ticks VALUES(?,?,?,?,?,?)",("b",i,t,t,100,101))
        x=Q.summary(self.path,NOW);self.assertEqual(x["reason"],"window_boundary_gap")
        with sqlite3.connect(self.path) as c:c.execute("UPDATE ticks SET boot='restart' WHERE seq>5")
        self.assertEqual(Q.summary(self.path,NOW)["reason"],"archive_sequence_or_receipt_gap")
    def test_conflicting_same_provider_time_and_repeat(self):
        self.fill()
        with sqlite3.connect(self.path) as c:
            c.execute("UPDATE ticks SET at=(SELECT at FROM ticks WHERE seq=1),bid=(SELECT bid FROM ticks WHERE seq=1),ask=(SELECT ask FROM ticks WHERE seq=1) WHERE seq=2")
        q=Q.summary(self.path,NOW)["quote_activity"]
        self.assertEqual(q["repeated_provider_observations"],1)
        self.assertEqual(q["unique_provider_observations"],29)
        self.assertEqual(q["up_midpoint"],28)
        with sqlite3.connect(self.path) as c:c.execute("UPDATE ticks SET bid=bid-.01 WHERE seq=2")
        self.assertEqual(Q.summary(self.path,NOW)["reason"],"conflicting_provider_timestamp")
    def test_reuses_cache_timestamp_and_never_creates_missing_db(self):
        with patch.object(Q,"_cache",None),patch.object(Q,"summary",wraps=Q.summary) as read:
            one=Q.cached_summary(self.path,NOW);one["state"]="mutated"
            two=Q.cached_summary(self.path,NOW+5);self.assertEqual(two["as_of_s"],NOW)
            self.assertEqual(two["state"],"unavailable");self.assertEqual(read.call_count,1)
            self.assertFalse(self.path.exists())
    def test_api_does_not_initialize_archive(self):
        import server
        from fastapi.testclient import TestClient
        with patch.object(server,"DB_PATH",str(self.path)):
            r=TestClient(server.app).get("/api/desk/orderflow-status")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["oanda_quote_activity_proxy"]["reason"],"archive_not_found")
        self.assertFalse(self.path.exists())
        self.assertFalse(Path(str(self.path)+".oanda-quote-audit.sqlite3").exists())
if __name__=="__main__":unittest.main()
