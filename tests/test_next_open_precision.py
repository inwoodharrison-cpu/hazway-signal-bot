"""Prospective next feasible open timing research; never an entry gate."""
import json,sqlite3,types,unittest
from unittest.mock import patch
import precision_engine as P
import strategy_direct as SD
from desk_forward import BAR_INTEGRITY_VERSION

BASE=1800000000
DECISION=BASE+25
FIRST=BASE+60
TF5=BASE+300
PLAN={"entry":2000.,"sl":1992.,"tp1":2016.,"tp2":2024.}
SIG={"side":"BUY","time":BASE-300,"tf":"5","strat":"Gold"}
def bar(t,o=2000,hi=2001,lo=1999,c=2000):return dict(time=t,open=o,high=hi,low=lo,close=c)
class NextOpen(unittest.TestCase):
    def test_no_lookahead_next_full_minute_and_stop_first(self):
        # Huge movement before decision and a target on entry candle don't
        # create profit. First feasible entry uses actual open at FIRST.
        rows=[bar(BASE,2000,2030,1990,2025),bar(FIRST,1999,2025,1996,2001),bar(FIRST+60,2001,2025,1990,2001)]
        self.assertIsNone(P.next_open_result(SIG,PLAN,rows,DECISION,60,FIRST+59))
        self.assertIsNone(P.next_open_result(SIG,PLAN,rows,DECISION,60,FIRST+60))
        r=P.next_open_result(SIG,PLAN,rows,DECISION,60,FIRST+120)
        self.assertEqual(r["status"],"SL")
        self.assertAlmostEqual(r["R"],-1-.25/7,places=4)
    def test_waiting_gap_and_invalidation(self):
        rows=[bar(FIRST),bar(FIRST+60),bar(FIRST+180),bar(TF5)]
        self.assertEqual(P.next_open_result(SIG,PLAN,rows,DECISION,300,TF5+60)["status"],"data_gap")
        rows=[bar(t) for t in range(FIRST,TF5+60,60)]
        rows[1]=bar(FIRST+60,2000,2017,1999,2000)
        r=P.next_open_result(SIG,PLAN,rows,DECISION,300,TF5+60)
        self.assertEqual((r["status"],r["timing_stage"]),("unfilled","invalidated_before_entry"))
    def test_same_frozen_gold_stop_band_and_sell_mirror(self):
        r=P.next_open_result(SIG,PLAN,[bar(FIRST,2003,2004,2002,2003)],DECISION,60,FIRST+60)
        self.assertEqual(r["timing_stage"],"outside_gold_stop_band")
        plan={"entry":2000,"sl":2008,"tp1":1984,"tp2":1976}
        sig={**SIG,"side":"SELL"}
        rows=[bar(FIRST,2001,2002,1975,1999),bar(FIRST+60,1999,2009,1970,1999)]
        r=P.next_open_result(sig,plan,rows,DECISION,60,FIRST+120)
        self.assertEqual(r["status"],"SL")
    def test_only_newly_frozen_published_candidate_has_variant(self):
        c=sqlite3.connect(":memory:");self.addCleanup(c.close);c.row_factory=sqlite3.Row
        SD.schema(c);P.schema(c)
        p={"version":P.VERSION,"decision_at":DECISION,"execution":{"state":"passed"},"regime":{"state":"test"},"plans":{"original":PLAN}}
        for k,state,frozen in (("old","published",False),("new","published",True),("held","rejected",True),("late","published",True),("unclocked","published",True)):
            d={"state":state,"signal":SIG,"mandatory":{"precision":dict(p)}}
            if k!="unclocked":d["published_at"]=FIRST+1 if k=="late" else DECISION+1
            if frozen:d["mandatory"]["precision"]["entry_timing"]={"version":P.ENTRY_TIMING_VERSION,"decision_at":DECISION,"variants":{"next_m1_open":60}}
            c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(k,BASE,json.dumps(d),1 if state=="published" else None))
        rows=[bar(FIRST,2000,2001,1990,1999),bar(FIRST+60)]
        P.advance(c,rows,FIRST+120)
        outcomes=c.execute("SELECT case_id,result FROM precision_outcomes WHERE variant='next_m1_open'").fetchall()
        self.assertEqual([r["case_id"] for r in outcomes],["new"])
        self.assertEqual(json.loads(outcomes[0]["result"])["entry_timing_version"],P.ENTRY_TIMING_VERSION)
        r=P.report(c)["paired"]["next_m1_open"]
        self.assertEqual(r["matched"],1)
class EpochCohorts(unittest.TestCase):
    def setUp(self):
        from scanner import config_epoch as C
        self.C=C
        self.c=sqlite3.connect(":memory:",check_same_thread=False)
        self.c.row_factory=sqlite3.Row;self.addCleanup(self.c.close)
        SD.schema(self.c);P.schema(self.c)
        self.now=FIRST+120
        self.a={"version":C.VERSION,"id":"a"*64}
        self.b={"version":C.VERSION,"id":"b"*64}

    def add(self,name,epoch=None,**extras):
        sig={**SIG,"strat":name}
        key=SD.case_key(sig)
        p={"version":P.VERSION,"decision_at":DECISION,"execution":{"state":"passed"},"regime":{"state":"test"},"plans":{"original":dict(PLAN),"retracement_25":dict(PLAN)}}
        d={"state":"rejected","signal":sig,"mandatory":{"precision":p},**extras}
        if epoch is not None:d["first_receipt_epoch"]=epoch
        self.c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(key,BASE,json.dumps(d),None))
        return key,d,p

    def put(self,case,variant,r,stamp=True):
        from scanner.precision_epoch import stamp_result
        key,d,p=case
        if stamp:stamp_result(r,key,d,p,variant,None,self.now)
        self.c.execute("INSERT INTO precision_outcomes VALUES(?,?,?)",(key,variant,json.dumps(r)))

    def groups(self):
        from scanner.precision_epoch import summary
        return {(g["state"],g["epoch"]):g for g in summary(self.c,self.now)["groups"]}

    def test_actual_advance_model_stamp_and_public_endpoint(self):
        import server
        from fastapi.testclient import TestClient
        case=self.add("A",self.a)
        self.add("B",self.b)
        self.add("old") # current-model outcome alone cannot prove an epoch
        rows=[bar(FIRST,2000,2001,1990,1999),bar(FIRST+60)]
        P.advance(self.c,rows,self.now)
        g=self.groups()
        self.assertEqual(g[("known",self.a["id"])]["pairs"]["retracement_25"]["matched_resolved"],1)
        self.assertEqual(g[("known",self.b["id"])]["pairs"]["retracement_25"]["matched_resolved"],1)
        self.assertEqual(g[("unknown",None)]["pairs"]["retracement_25"]["unknown"],1)
        with patch.object(server,"db",return_value=self.c),patch("time.time",return_value=self.now):
            reply=TestClient(server.app).get("/api/desk/precision")
        self.assertEqual(reply.status_code,200)
        self.assertIn("receipt_epoch_coverage",reply.json())
        self.assertNotIn("receipt_epoch_provenance",reply.text)
        self.assertNotIn("receipt_epoch_observed_at",reply.text)
        self.assertNotIn('"entry":2000',reply.text)
        self.assertNotIn('"sl":1992',reply.text)

    def test_mixed_unknown_pending_unfilled_and_stale_plan(self):
        resolved={"status":"SL","R":-1.0,"integrity_version":BAR_INTEGRITY_VERSION}
        unfilled={"status":"unfilled","integrity_version":BAR_INTEGRITY_VERSION}
        a=self.add("pair",self.a)
        self.put(a,"original",dict(resolved));self.put(a,"retracement_25",dict(unfilled))
        b=self.add("pending",self.a)
        self.put(b,"original",dict(resolved))
        c=self.add("legacy",self.a)
        self.put(c,"original",dict(resolved),stamp=False);self.put(c,"retracement_25",dict(resolved))
        mixed=self.add("mixed",self.a,receipt_epoch_changed=True)
        self.put(mixed,"original",dict(resolved));self.put(mixed,"retracement_25",dict(resolved))
        unverified=self.add("unverified",self.a,receipt_epoch_unverified=True)
        self.put(unverified,"original",dict(resolved));self.put(unverified,"retracement_25",dict(resolved))
        changed=self.add("changed",self.b)
        self.put(changed,"original",dict(resolved));self.put(changed,"retracement_25",dict(resolved))
        changed[2]["plans"]["retracement_25"]["entry"]=1999.0
        self.c.execute("UPDATE strategy_direct_cases SET evidence=? WHERE case_id=?",(json.dumps(changed[1]),changed[0]))
        g=self.groups()
        self.assertEqual(dict(g[("known",self.a["id"])]["pairs"]["retracement_25"]),
                         {"matched_resolved":0,"matched_unfilled":1,"pending":1,"unknown":1})
        self.assertEqual(g[("known",self.b["id"])]["pairs"]["retracement_25"]["unknown"],1)
        self.assertEqual(g[("mixed",None)]["pairs"]["retracement_25"]["unknown"],1)
        self.assertEqual(g[("unknown",None)]["pairs"]["retracement_25"]["unknown"],1)

    def test_malformed_oversize_and_missing_ledger_isolated(self):
        from scanner.precision_epoch import stamp_result,summary
        import server
        from fastapi.testclient import TestClient
        resolved={"status":"SL","R":-1.0,"integrity_version":BAR_INTEGRITY_VERSION}
        # Valid standard pair remains known even beside bad/unreadable rows.
        valid=self.add("valid",self.a)
        self.put(valid,"original",dict(resolved));self.put(valid,"retracement_25",dict(resolved))
        for name,raw in (("array",'[1,2]'),("string",'"bogus"'),("badjson","{"),("oversize",json.dumps({"status":"SL","R":-1,"padding":"x"*70000}))):
            c=self.add(name,self.a)
            self.put(c,"original",dict(resolved))
            self.c.execute("INSERT INTO precision_outcomes VALUES(?,?,?)",(c[0],"retracement_25",raw))
        self.c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",("malformed",BASE,"[]",None))
        self.c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",("badjson",BASE,"{",None))
        nextcase=self.add("next",self.b)
        key,d,p=nextcase
        d.update(state="published",published_at=DECISION+1)
        p["entry_timing"]={"version":P.ENTRY_TIMING_VERSION,"decision_at":DECISION,"variants":{"next_m1_open":60}}
        self.c.execute("UPDATE strategy_direct_cases SET evidence=?,signal_id=? WHERE case_id=?",(json.dumps(d),9,key))
        orig=dict(resolved);alt={**resolved,"entry_timing_version":P.ENTRY_TIMING_VERSION}
        stamp_result(orig,key,d,p,"original",9,self.now);stamp_result(alt,key,d,p,"next_m1_open",9,self.now)
        for v,r in (("original",orig),("next_m1_open",alt)):
            self.c.execute("INSERT INTO precision_outcomes VALUES(?,?,?)",(key,v,json.dumps(r)))
        g=self.groups()
        self.assertEqual(g[("known",self.a["id"])]["pairs"]["retracement_25"]["matched_resolved"],1)
        self.assertEqual(g[("known",self.a["id"])]["pairs"]["retracement_25"]["unknown"],4)
        self.assertEqual(g[("known",self.b["id"])]["pairs"]["next_m1_open"]["unknown"],1)
        self.assertEqual(g[("unknown",None)]["without_precision"],2)
        self.c.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,raw TEXT)")
        self.c.execute("INSERT INTO signals VALUES(?,?)",(9,json.dumps({**d["signal"],"_scan_config_epoch":self.a})))
        self.assertEqual(self.groups()[("known",self.b["id"])]["pairs"]["next_m1_open"]["unknown"],1)
        self.c.execute("UPDATE signals SET raw=? WHERE id=9",(json.dumps({**d["signal"],"_scan_config_epoch":self.b}),))
        self.assertEqual(self.groups()[("known",self.b["id"])]["pairs"]["next_m1_open"]["matched_resolved"],1)
        with patch.object(server,"db",return_value=self.c),patch("time.time",return_value=self.now):
            reply=TestClient(server.app).get("/api/desk/precision")
        self.assertEqual(reply.status_code,200)
        self.assertEqual(reply.json()["minute_integrity"]["invalid_outcome_rows"],4)
        self.assertEqual(reply.json()["minute_integrity"]["invalid_case_rows"],2)
        self.assertNotIn("padding",reply.text)
        self.assertEqual(reply.json()["receipt_epoch_coverage"]["state"],"recorded")

    def test_missing_receipt_does_not_recertify(self):
        from scanner.config_epoch import first_receipt
        d={"first_receipt_epoch":self.a}
        first_receipt(d,True,{},decision_receipt=False)
        self.assertNotIn("receipt_epoch_unverified",d)
        first_receipt(d,True,{},decision_receipt=True)
        self.assertTrue(d["receipt_epoch_unverified"])
        first_receipt(d,True,{"_scan_config_epoch":self.a},decision_receipt=True)
        self.assertTrue(d["receipt_epoch_unverified"])

if __name__=="__main__":unittest.main()
