import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scanner import orderflow_evidence as E

class OrderFlowEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"test.db"

    def fixture(self,t=600000):
        r=[dict(e="aggTrade",s="XAUUSDT",a=1,T=t+5,p="2000.00",q="2.500",m=True),
           dict(e="aggTrade",s="XAUUSDT",a=2,T=t+10,p="2001.00",q="4.5",m=False)]
        k=[t,"2000","2001","2000","2001","7",t+59999,"0",2,"4.5"]
        return t,r,k,dict(first=t-1,last=t+60001,observed_at=t+60002,continuous=True,requested_at=t+60001)

    def admit(self,fixture=None):
        t,r,k,b=fixture or self.fixture()
        return E.admit(self.db,t,r,k,**b)

    def test_persist_and_dedup(self):
        self.assertEqual(self.admit(),"admitted")
        t,r,k,b=self.fixture()
        self.assertEqual(self.admit((t,r[::-1]+[r[0]],k,b)),"duplicate")
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("select source,total,delta,ladder,aggregate_count,status from orderflow_minute_evidence").fetchone(),
                (E.SOURCE,"7","2",'[["2000","2.5","0"],["2001","0","4.5"]]',2,"admitted"))

    def test_missing_or_wrong_side(self):
        t,r,k,b=self.fixture()
        self.assertEqual(self.admit((t,r[:1],k,b)),"invalid")
        r[0]["m"]=False
        self.assertEqual(self.admit((t,r,k,b)),"invalid")
        self.assertFalse(self.db.exists())

    def test_boundaries(self):
        for field,value in [("first",600000),("last",659999),("continuous",False),("requested_at",659999),("observed_at",720001)]:
            t,r,k,b=self.fixture(); b[field]=value
            self.assertEqual(self.admit((t,r,k,b)),"invalid",field)

    def test_id_conflict_hole_and_venue(self):
        t,r,k,b=self.fixture()
        self.assertEqual(self.admit((t,r+[dict(r[0],q="2.4")],k,b)),"invalid")
        r[1]["a"]=4
        self.assertEqual(self.admit((t,r,k,b)),"invalid")
        r[1]["a"]=2;r[1]["s"]="XAUUSD"
        self.assertEqual(self.admit((t,r,k,b)),"invalid")

    def test_conflicting_receipt_quarantined(self):
        self.assertEqual(self.admit(),"admitted")
        t,r,k,b=self.fixture();r[0]["T"]+=1
        self.assertEqual(self.admit((t,r,k,b)),"conflict")
        self.assertEqual(self.admit(),"conflict")
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("select status,ladder,total,delta from orderflow_minute_evidence").fetchone(),("conflict",None,None,None))

    def test_retention_and_size(self):
        with patch.object(E,"MAX_TRADES",1): self.assertEqual(self.admit(),"invalid")
        self.assertEqual(self.admit(),"admitted")
        self.assertEqual(self.admit(self.fixture(600000+E.RETENTION+E.MINUTE)),"admitted")
        with patch.object(E,"MAX_LADDER_BYTES",40):
            self.assertEqual(self.admit(self.fixture(600000+E.RETENTION+2*E.MINUTE)),"admitted")
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("select count(*) from orderflow_minute_evidence").fetchone()[0],1)

    def test_price_extrema_mismatch(self):
        t,r,k,b=self.fixture();k[2]="2002"
        self.assertEqual(self.admit((t,r,k,b)),"invalid")

if __name__=="__main__": unittest.main()
