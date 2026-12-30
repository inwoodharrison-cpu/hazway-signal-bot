import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from scanner import orderflow_evidence as E
from scanner import orderflow_profile as P

T=600000; M=E.MINUTE

class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"test.db"
    def fixture(self,t,levels,first_id):
        trade=[]; buy=Decimal(0); total=Decimal(0)
        for i,(p,q) in enumerate(levels):
            p,q=str(p),str(q); maker=i%2==0
            trade.append(dict(e="aggTrade",s="XAUUSDT",a=first_id+i,T=t+i+1,p=p,q=q,m=maker))
            total+=Decimal(q)
            if not maker: buy+=Decimal(q)
        px=[Decimal(str(p)) for p,q in levels]
        k=[t,str(px[0]),str(max(px)),str(min(px)),str(px[-1]),str(total),t+M-1,"0",len(trade),str(buy)]
        return t,trade,k,dict(first=t-1,last=t+M+1,observed_at=t+M+2,continuous=True,requested_at=t+M+1)
    def add(self,t,levels,first_id):
        t,tr,k,b=self.fixture(t,levels,first_id)
        self.assertEqual(E.admit(self.db,t,tr,k,**b),"admitted")
    def profile(self,start=T,end=T+M,as_of=T+M+2):
        return P.profile(self.db,start,end,as_of=as_of)
    def assert_unknown(self,r,reason=None):
        self.assertEqual(r["status"],"unknown")
        self.assertNotIn("poc",r)
        self.assertNotIn("val",r)
        self.assertNotIn("vah",r)
        if reason: self.assertEqual(r["reason"],reason)
    def test_exact_profile_quantity_and_tie_expansion(self):
        self.add(T,[(99,4),(100,6),(101,4)],1)
        p=self.profile()
        self.assertEqual(p["status"],"complete")
        self.assertEqual((p["val"],p["poc"],p["vah"]),("99","100","100"))
        self.assertEqual((p["executed_quantity"],p["value_area_quantity"]),("14","10"))
        self.assertEqual(p["value_area_target_fraction"],"0.70")
        self.assertGreaterEqual(Decimal(p["value_area_realized_fraction"]),Decimal(".70"))
        self.assertEqual(p["validated_prefix_minutes"],1)
        self.assertEqual(p["price_unit"],"USDT venue quote price")
        self.assertIn("not independent attestation",p["scope"])
    def test_poc_ties_choose_lower_and_volume_not_notional(self):
        self.add(T,[(100,5),(200,5)],1)
        p=self.profile()
        self.assertEqual(p["poc"],"100")
        self.assertEqual((p["val"],p["vah"]),("100","200"))
    def test_aggregation_and_causal_prefix(self):
        self.add(T,[(99,"1.25"),(100,"2.5")],1)
        first=self.profile()
        self.add(T+M,[(99,"5.25"),(101,"1")],3)
        self.assertEqual(first,self.profile())
        p=self.profile(end=T+2*M,as_of=T+2*M+2)
        self.assertEqual(p["executed_quantity"],"10")
        self.assertEqual(p["poc"],"99")
        self.assertEqual(p["poc_quantity"],"6.5")
        self.assertEqual(p["aggregate_trade_count"],4)
        self.assertEqual(p["validated_prefix_minutes"],2)
        self.assert_unknown(self.profile(end=T+2*M,as_of=T+2*M+1),"not_observed_as_of")
        self.assert_unknown(self.profile(end=T+2*M,as_of=T+2*M-1),"invalid_or_incomplete_window")
    def test_missing_conflict_and_id_hole_are_unknown(self):
        self.add(T,[(100,5)],1)
        self.add(T+2*M,[(100,5)],3)
        g=self.profile(end=T+3*M,as_of=T+3*M+2)
        self.assert_unknown(g,"missing_or_misaligned_minute")
        self.assertEqual(g["validated_prefix_minutes"],1)
        self.add(T+M,[(100,5)],2)
        t,tr,k,b=self.fixture(T+M,[(100,5)],2)
        tr[0]["T"]+=1
        self.assertEqual(E.admit(self.db,t,tr,k,**b),"conflict")
        self.assert_unknown(self.profile(end=T+3*M,as_of=T+3*M+2),"conflict")
        # Quarantine is not retroactively reconstructed.
        self.assert_unknown(self.profile(start=T+M,end=T+2*M,as_of=T+2*M+2),"conflict")
    def test_cross_minute_id_hole_rejected_and_migration_boundary(self):
        self.add(T,[(100,5)],1)
        self.add(T+M,[(110,7)],3)
        self.assert_unknown(self.profile(end=T+2*M,as_of=T+2*M+2),"cross_minute_id_or_digest_conflict")
        r=P.migration(self.db,T,T+M,T+M,T+2*M,as_of=T+2*M+2)
        self.assertEqual((r["direction"],r["reason"]),("unknown","cross_window_id_conflict"))
    def test_repeated_digest_across_minutes_unknown(self):
        self.add(T,[(100,5)],1)
        self.add(T+M,[(101,5)],2)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE orderflow_minute_evidence SET digest=(SELECT digest FROM orderflow_minute_evidence WHERE minute=?) WHERE minute=?",(T,T+M))
        self.assert_unknown(self.profile(end=T+2*M,as_of=T+2*M+2),"cross_minute_id_or_digest_conflict")
    def test_source_digest_version_bounds_and_ladder_cannot_be_assumed(self):
        cases=[("source","OANDA","source_or_version"),("version",99,"source_or_version"),
               ("digest","not-a-sha256","digest"),("total","7","ladder_totals"),
               ("delta","4","ladder_totals"),("source_start",T,"source_bounds"),
               ("ladder",'[["100","5","0"],["100","0","1"]]','ladder_rows'),
               ("aggregate_count",2,"aggregate_ids")]
        for field,value,reason in cases:
            with self.subTest(field=field):
                if self.db.exists(): self.db.unlink()
                self.add(T,[(100,5)],1)
                with sqlite3.connect(self.db) as c:
                    c.execute(f"UPDATE orderflow_minute_evidence SET {field}=?",(value,))
                self.assert_unknown(self.profile(),reason)
    def test_read_only_absent_database_and_bounded(self):
        self.assert_unknown(self.profile(),"evidence_unavailable")
        self.assertFalse(self.db.exists())
        self.add(T,[(100,5),(101,4)],1)
        before=self.db.read_bytes()
        self.assertEqual(self.profile()["status"],"complete")
        self.assertEqual(before,self.db.read_bytes())
        self.assert_unknown(self.profile(end=T+(E.MAX_MINUTES+1)*M,as_of=T+(E.MAX_MINUTES+1)*M+2),"invalid_or_incomplete_window")
        self.assert_unknown(self.profile(start=T+1),"invalid_or_incomplete_window")
        with patch.object(P,"MAX_LEVELS",1):
            self.assert_unknown(self.profile(),"window_price_levels_bound")
    def test_migration_strict_all_levels_and_nonoverlap(self):
        for i,levels in enumerate(([(99,4),(100,6),(101,4)],[(109,4),(110,6),(111,4)],
                                   [(109,4),(110,6),(111,4)],[(89,4),(90,6),(91,4)])):
            self.add(T+i*M,levels,1+3*i)
        def move(a,b,as_of=T+4*M+2):
            return P.migration(self.db,T+a*M,T+(a+1)*M,T+b*M,T+(b+1)*M,as_of=as_of)
        self.assertEqual(move(0,1)["direction"],"up")
        self.assertEqual(move(1,2)["direction"],"balanced")
        self.assertEqual(move(2,3)["direction"],"down")
        self.assertEqual(move(1,1)["direction"],"unknown")
        self.assertEqual(move(1,2,as_of=T+3*M+1)["direction"],"unknown")
        self.assertEqual(move(0,3)["direction"],"down")
    def test_mixed_value_migration_is_not_directional_evidence(self):
        self.add(T,[(99,4),(100,6),(101,4)],1)
        self.add(T+M,[(98,4),(101,6),(102,4)],4)
        m=P.migration(self.db,T,T+M,T+M,T+2*M,as_of=T+2*M+2)
        self.assertEqual(m["direction"],"balanced")
        self.assertLess(Decimal(m["current"]["val"]),Decimal(m["prior"]["val"]))
        self.assertGreater(Decimal(m["current"]["poc"]),Decimal(m["prior"]["poc"]))
if __name__=="__main__": unittest.main()
