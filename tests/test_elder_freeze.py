import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal
from scanner import elder_freeze as F
from scanner import elder_transfer as X
from scanner import orderflow_evidence as E
from scanner.universe import Market

M=E.MINUTE; T=3_000_000; END=T+5*M
DECLARE=T-30_000; DECISION=END+10_000

def market():
    m=Market("XAUUSD","METALS","oanda","XAU_USD","Gold",("USD",))
    m.bars[5]=[(T/1000,2010.,2015.,2009.,2012.,123.)]
    m.fetched[5]=END//X.FIVE
    m.quote=dict(bid=2012.,ask=2012.3,mid=2012.15,ts=(END+1000)/1000,
                 received_at=(END+2000)/1000,streaming=True,tradeable=True)
    return m

class ProspectiveFreeze(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"evidence.db"
    def add(self,t,levels,first,delay=2):
        tr=[]; total=buy=Decimal(0)
        for i,(p,q,m) in enumerate(levels):
            q=Decimal(q);total+=q
            if not m: buy+=q
            tr.append(dict(e="aggTrade",s="XAUUSDT",a=first+i,T=t+i+1,p=str(p),q=str(q),m=m))
        px=[p for p,q,m in levels]
        k=[t,str(px[0]),str(max(px)),str(min(px)),str(px[-1]),str(total),t+M-1,"0",len(tr),str(buy)]
        return E.admit(self.db,t,tr,k,first=t-1,last=t+M,observed_at=t+M+delay,continuous=True,requested_at=t+M)
    def prior(self):
        self.assertEqual(self.add(T-2*M,[(100,5,False)],1),"admitted")
    def declare(self,when=DECLARE,level="poc"):
        with patch.object(F,"_now_ms",return_value=when):
            return F.declare(self.db,T-2*M,T-M,level,T)
    def populate(self,skip=None,matched=True):
        rows=[[(99,6,True),(101,1,False)],[(100,1,False)],[(101,1,True),(102,5,False)],[(102,1,False)],[(101,1,True)]]
        if not matched: rows[2]=[(101,5,True),(102,1,False)];rows[3]=[(102,1,True)]
        i=2
        for j,r in enumerate(rows):
            if j!=skip:self.assertEqual(self.add(T+j*M,r,i),"admitted")
            i+=len(r)
    def freeze(self,key,m=None,when=DECISION):
        with patch.object(F,"_now_ms",return_value=when):
            return F.freeze(self.db,key,market() if m is None else m)
    def test_declared_before_window_and_frozen_complete_snapshot(self):
        self.prior()
        d=self.declare();self.assertEqual(d["state"],"declared");key=d["case_id"]
        self.assertEqual(d["declaration"]["declared_at_ms"],DECLARE)
        self.populate()
        v=self.freeze(key)
        self.assertEqual(v["state"],"frozen")
        self.assertEqual(v["decision_at_ms"],DECISION)
        self.assertEqual(v["basis_mapping"],"unknown")
        self.assertEqual(v["venue_evidence"]["status"],"matched")
        self.assertEqual(v["oanda"]["candle"]["time_s"],T/1000)
        self.assertEqual(v["oanda"]["quote"]["bid"],2012.)
        self.assertNotIn("volume",v["oanda"]["candle"])
        self.assertIn("unknown",v["oanda"]["quote"]["receipt_time"])
        self.assertEqual(len(v["venue_receipts"]),5)
        h=hashlib.sha256(json.dumps([X.VERSION,T,END,E.SOURCE,E.VERSION],separators=(",",":")).encode())
        for r in v["venue_receipts"]:
            h.update(json.dumps(r,sort_keys=True,separators=(",",":")).encode());h.update(b"\n")
        self.assertEqual(h.hexdigest(),v["venue_evidence"]["window_evidence_digest"])
        self.assertEqual(F.get(self.db,key)["observation"],v)
    def test_complete_nonmatch_preserved_not_filtered(self):
        self.prior();key=self.declare()["case_id"];self.populate(matched=False)
        v=self.freeze(key)
        self.assertEqual(v["state"],"frozen")
        self.assertEqual(v["venue_evidence"]["status"],"not_observed")
    def test_after_close_old_price_rejected_despite_recent_heartbeat(self):
        self.prior();key=self.declare()["case_id"];self.populate()
        m=market();m.quote["received_at"]=(END+30_000)/1000
        v=self.freeze(key,m,when=END+30_000)
        self.assertEqual((v["state"],v["reason"]),("pending","oanda_quote_not_contemporaneous"))
    def test_no_late_declaration_or_historical_snapshot(self):
        self.prior()
        late=self.declare(T)
        self.assertEqual(late["state"],"unavailable")
        self.assertEqual(late["reason"],"declaration_not_prospective_or_prior_incomplete")
        with sqlite3.connect(self.db) as c:
            self.assertIsNone(c.execute("SELECT name FROM sqlite_master WHERE name='elder_research_declarations'").fetchone())
        d=self.declare();self.populate()
        with patch.object(F,"_now_ms",return_value=END-1):
            self.assertEqual(F.freeze(self.db,d["case_id"],market())["state"],"pending")
        expired=self.freeze(d["case_id"],when=END+F.DECISION_GRACE_MS+1)
        self.assertEqual((expired["state"],expired["reason"]),("unavailable","decision_window_elapsed"))
        self.assertNotIn("oanda",expired)
        self.assertNotIn("venue_evidence",expired)
    def test_missing_venue_pending_then_expired_unknown(self):
        self.prior();d=self.declare();self.populate(skip=2)
        key=d["case_id"];v=self.freeze(key)
        self.assertEqual((v["state"],v["reason"]),("pending","missing_or_misaligned_minute"))
        self.assertIsNone(F.get(self.db,key)["observation"])
        v=self.freeze(key,when=END+F.DECISION_GRACE_MS+1)
        self.assertEqual(v["reason"],"decision_window_elapsed")
        self.assertEqual(self.freeze(key)["observation"],v)
    def test_stale_future_crossed_quote_and_native_candle_unavailable(self):
        self.prior();key=self.declare()["case_id"];self.populate()
        for defect in ("pre_window","stale","future","crossed","heartbeat_old_price","bad_boundary","missing_candle","wrong_source","conflicting"):
            with self.subTest(defect=defect):
                m=market()
                if defect=="pre_window":m.quote["ts"]=(T-1)/1000
                elif defect=="stale":m.quote["ts"]=(DECISION-15001)/1000
                elif defect=="future":m.quote["ts"]=(DECISION+1)/1000
                elif defect=="crossed":m.quote["bid"]=m.quote["ask"]+1
                elif defect=="heartbeat_old_price":m.quote["ts"]=(END-1)/1000;m.quote["received_at"]=DECISION/1000
                elif defect=="bad_boundary":m.fetched[5]-=1
                elif defect=="missing_candle":m.bars[5]=[(T/1000-300,1,2,.5,1,0)]
                elif defect=="wrong_source":m.source="yahoo"
                else:m.bars[5].append((T/1000,2050,2051,2049,2050,1))
                self.assertEqual(self.freeze(key,m)["state"],"pending")
                self.assertIsNone(F.get(self.db,key)["observation"])
        self.assertEqual(self.freeze(key)["state"],"frozen")
    def test_immutable_normal_writes_and_post_snapshot_source_conflict(self):
        self.prior();d=self.declare();self.populate()
        key=d["case_id"];v=self.freeze(key)
        with sqlite3.connect(self.db) as c:
            for table in ("elder_research_declarations","elder_research_observations"):
                for sql in (f"UPDATE {table} SET digest='x' WHERE case_id=?",
                            f"DELETE FROM {table} WHERE case_id=?",
                            f"INSERT OR REPLACE INTO {table}(case_id,payload,digest) VALUES(?,'x','x')"):
                    with self.assertRaises(sqlite3.IntegrityError):c.execute(sql,(key,))
            c.execute("UPDATE orderflow_minute_evidence SET status='conflict',ladder=NULL,total=NULL,delta=NULL WHERE minute=?",(T,))
        self.assertEqual(self.freeze(key)["observation"],v)
        got=F.get(self.db,key)
        self.assertEqual(got["observation"],v)
        self.assertEqual(got["evidence_status"],"frozen_at_record_time_not_currently_revalidated")
        self.assertEqual(self.declare(when=END)["state"],"duplicate")
    def test_prior_conflict_before_freeze_not_reconstructed(self):
        self.prior();key=self.declare()["case_id"];self.populate()
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE orderflow_minute_evidence SET status='conflict',ladder=NULL,total=NULL,delta=NULL WHERE minute=?",(T-2*M,))
        v=self.freeze(key)
        self.assertEqual((v["state"],v["reason"]),("pending","prior_profile_unavailable"))
        self.assertIsNone(F.get(self.db,key)["observation"])
    def test_capacity_refuses_not_eviction(self):
        self.prior()
        with patch.object(F,"MAX_CASES",1):
            d=self.declare()
            self.assertEqual(self.declare(level="vah")["reason"],"research_capacity_full")
            self.assertEqual(self.declare()["state"],"duplicate")
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM elder_research_declarations").fetchone()[0],1)
        self.assertEqual(F.get(self.db,d["case_id"])["state"],"stored")
    def test_missing_db_and_unknown_case(self):
        self.assertEqual(self.declare()["state"],"unavailable")
        self.assertEqual(F.get(self.db,"0"*64)["state"],"unavailable")
        self.assertFalse(self.db.exists())
        self.prior();self.assertEqual(self.freeze("0"*64)["reason"],"no_prospective_declaration")
    def test_declaration_clock_regression_or_late_commit(self):
        self.prior()
        for recorded in (DECLARE-1,T):
            with patch.object(F,"_now_ms",side_effect=[DECLARE,recorded]):
                self.assertEqual(F.declare(self.db,T-2*M,T-M,"poc",T)["reason"],"declaration_clock_or_deadline")
        self.assertEqual(self.declare()["state"],"declared")

if __name__=="__main__": unittest.main()
