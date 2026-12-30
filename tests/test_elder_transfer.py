import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from scanner import orderflow_evidence as E
from scanner import orderflow_profile as P
from scanner import elder_transfer as X

M=E.MINUTE
T=3_000_000
ASOF=T+5*M+2

# Each tuple is (executed venue price, quantity, buyer-is-maker flag).
UP=[[(99,6,True),(101,1,False)],[(99,1,True),(100,2,False)],
    [(101,1,True),(102,5,False)],[(102,1,False)],[(101,1,True),(102,1,False)]]
DOWN=[[(99,1,True),(101,6,False)],[(100,1,True),(101,2,False)],
      [(98,5,True),(99,1,False)],[(98,1,True)],[(98,1,True),(99,1,False)]]

class ElderTransfer(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"evidence.db"
    def receipt(self,t,levels,first,delay=2):
        tr=[]; total=buy=Decimal(0)
        for i,(p,q,m) in enumerate(levels):
            q=Decimal(q);total+=q
            if not m: buy+=q
            tr.append(dict(e="aggTrade",s="XAUUSDT",a=first+i,T=t+i+1,p=str(p),q=str(q),m=m))
        px=[p for p,q,m in levels]
        k=[t,str(px[0]),str(max(px)),str(min(px)),str(px[-1]),str(total),t+M-1,"0",len(tr),str(buy)]
        return t,tr,k,dict(first=t-1,last=t+M,observed_at=t+M+delay,continuous=True,requested_at=t+M)
    def add(self,t,levels,first,delay=2):
        t,tr,k,b=self.receipt(t,levels,first,delay)
        self.assertEqual(E.admit(self.db,t,tr,k,**b),"admitted")
    def prior(self,adjacent=False):
        t=T-M if adjacent else T-2*M
        delay=0 if adjacent else 2
        self.add(t,[(100,5,False)],1,delay)
        at=t+M+delay
        p=P.profile(self.db,t,t+M,as_of=at)
        self.assertEqual(p["status"],"complete")
        return {"source":E.SOURCE,"receipt_version":E.VERSION,"profile_version":P.VERSION,
                "prior_start_ms":t,"prior_end_exclusive_ms":t+M,"declared_at_ms":at,
                "level":"poc","profile_digest":p["evidence_digest"]}
    def populate(self,rows=UP,skip=None,first=2):
        i=first
        for j,r in enumerate(rows):
            if j!=skip: self.add(T+j*M,r,i)
            i+=len(r)
        return i
    def obs(self,d=None,as_of=ASOF,start=T,end=T+5*M):
        return X.observe(self.db,start,end,as_of=as_of,declaration=d)
    def test_up_actual_minute_delta_and_later_match(self):
        d=self.prior();self.populate()
        v=self.obs(d)
        self.assertEqual(v["status"],"matched")
        self.assertEqual(v["matched_direction"],"up")
        self.assertEqual(v["matches"],[{"direction":"up","probe_minute_ms":T,"later_minute_ms":T+2*M}])
        self.assertEqual([m["delta"] for m in v["minutes"]],["-5","1","4","1","0"])
        self.assertEqual(v["signed_delta"],"1")
        self.assertEqual(v["executed_quantity"],"19")
        self.assertEqual([m["level_behavior"] for m in v["minutes"]],["straddles","touches","above","above","above"])
        self.assertEqual((v["minutes"][0]["taker_buy"],v["minutes"][0]["taker_sell"]),("1","6"))
        self.assertNotIn("close",v["minutes"][0])
        self.assertEqual(v["level_evidence"]["price"],"100")
        self.assertIn("participant",v["scope"])
        for k in ("entry","stop","signal","eligible","trade","absorption"):
            self.assertNotIn(k,v)
    def test_down_mirror_and_mixed(self):
        d=self.prior();self.populate(DOWN)
        self.assertEqual(self.obs(d)["matched_direction"],"down")
    def test_both_directions_can_match_without_choice(self):
        d=self.prior()
        rows=UP[:1]+UP[2:3]+DOWN[:1]+DOWN[2:3]+UP[-1:]
        self.populate(rows)
        v=self.obs(d)
        self.assertEqual(v["matched_direction"],"mixed")
        self.assertEqual({m["direction"] for m in v["matches"]},{"up","down"})
    def test_touch_or_same_side_delta_not_observed(self):
        d=self.prior()
        self.populate([UP[0],[(100,4,False),(101,1,False)],[(101,3,True)],
                       [(99,1,True),(101,4,False)],[(100,3,True)]])
        v=self.obs(d)
        self.assertEqual(v["status"],"not_observed")
        self.assertEqual(v["matches"],[])
    def test_missing_invalid_declaration_retains_metrics_only(self):
        d=self.prior();self.populate()
        for declaration,reason in ((None,"prior_level_not_declared"),
                                   ({**d,"source":"OANDA"},"invalid_or_late_level_declaration"),
                                   ({**d,"declared_at_ms":T+1},"invalid_or_late_level_declaration"),
                                   ({**d,"profile_digest":"0"*64},"prior_profile_digest_mismatch"),
                                   ({**d,"level":"raw_price"},"invalid_or_late_level_declaration")):
            v=self.obs(declaration)
            self.assertEqual((v["status"],v["metrics_status"],v["reason"]),("unavailable","complete",reason))
            self.assertEqual(v["signed_delta"],"1")
            self.assertNotIn("matches",v)
    def test_prior_conflict_cannot_reconstruct_old_level(self):
        d=self.prior();self.populate()
        t,tr,k,b=self.receipt(T-2*M,[(100,5,False)],1)
        tr[0]["T"]+=1
        self.assertEqual(E.admit(self.db,t,tr,k,**b),"conflict")
        v=self.obs(d)
        self.assertEqual((v["status"],v["reason"],v["metrics_status"]),("unavailable","prior_profile_unavailable","complete"))
        self.assertNotIn("matches",v)
    def test_current_gap_not_partial_delta(self):
        d=self.prior();self.populate(skip=2)
        v=self.obs(d)
        self.assertEqual((v["status"],v["reason"],v["validated_prefix_minutes"]),("unavailable","missing_or_misaligned_minute",2))
        self.assertNotIn("minutes",v)
        self.assertNotIn("signed_delta",v)
    def test_future_and_late_observed_not_available(self):
        d=self.prior();self.populate()
        self.assertEqual(self.obs(d,as_of=T+5*M-1)["reason"],"invalid_or_incomplete_5m_window")
        v=self.obs(d,as_of=T+5*M+1)
        self.assertEqual((v["reason"],v["validated_prefix_minutes"]),("not_observed_as_of",4))
        self.assertNotIn("minutes",v)
        self.assertEqual(self.obs(d,start=T+M,end=T+6*M,as_of=T+6*M+2)["reason"],"invalid_or_incomplete_5m_window")
    def test_current_conflict_and_digest_and_id_hole(self):
        for field,value,reason in [("status","conflict","conflict"),("digest","invalid","digest"),
                                   ("version",99,"source_or_version"),("first_id",99,"aggregate_ids")]:
            with self.subTest(field=field,value=value):
                if self.db.exists(): self.db.unlink()
                d=self.prior();self.populate()
                with sqlite3.connect(self.db) as c:
                    c.execute(f"UPDATE orderflow_minute_evidence SET {field}=? WHERE minute=?",(value,T+M))
                self.assertEqual(self.obs(d)["reason"],reason)
    def test_cross_minute_ids_even_when_individually_contiguous(self):
        d=self.prior();self.populate()
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE orderflow_minute_evidence SET first_id=first_id+1,last_id=last_id+1 WHERE minute=?",(T+M,))
        self.assertEqual(self.obs(d)["reason"],"cross_minute_id_or_digest_conflict")
    def test_adjacent_prior_current_id_discontinuity(self):
        d=self.prior(adjacent=True);self.populate(first=3)
        v=self.obs(d)
        self.assertEqual((v["status"],v["reason"],v["metrics_status"]),("unavailable","cross_window_id_conflict","complete"))
    def test_future_append_prefix_and_read_only(self):
        d=self.prior();last=self.populate()
        a=self.obs(d)
        before=self.db.read_bytes()
        self.assertEqual(self.obs(d),a)
        self.assertEqual(before,self.db.read_bytes())
        self.add(T+5*M,[(999,99,False)],last)
        self.assertEqual(self.obs(d),a)
    def test_missing_db_not_created(self):
        self.assertEqual(self.obs()["reason"],"evidence_unavailable")
        self.assertFalse(self.db.exists())

if __name__=="__main__": unittest.main()
