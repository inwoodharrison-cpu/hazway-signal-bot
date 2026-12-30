"""Native MID prospective skipped candidates; no publication/trade path."""
import json
import sqlite3
import unittest
import skipped as S
import desk_forward as D

T=1800000000
def sig(side="BUY",name="Fixture"):
    d=1 if side=="BUY" else -1
    return dict(strat=name,time=T-300,tf="5",side=side,entry=100,sl=100-d*2,tp1=100+d*2,tp2=100+d*4)
def b(t,o=100,h=101,l=99,c=100):
    return dict(time=t,open=o,high=h,low=l,close=c,complete=True)

class SkippedCausal(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        self.con.row_factory=sqlite3.Row
        self.con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,raw TEXT)")
        self.con.execute("CREATE TABLE strategy_direct_cases(case_id TEXT PRIMARY KEY,confirmed_at INTEGER,evidence TEXT,signal_id INTEGER)")
        self.con.execute("CREATE TABLE paper_pending(case_id TEXT PRIMARY KEY,state TEXT)")
        S.schema(self.con)
    def tearDown(self):self.con.close()
    def observe(self,s=None,at=T+10,provider="oanda"):
        S.detected(self.con,[s or sig()],observed_at=at,provider=provider)
        return dict(self.con.execute("SELECT * FROM skipped_setups ORDER BY rowid DESC LIMIT 1").fetchone())
    def rows(self):return [dict(r) for r in self.con.execute("SELECT * FROM skipped_setups ORDER BY rowid")]
    def test_post_observation_full_minutes_and_no_entry_bar_target(self):
        r=self.observe(at=T+70)
        self.assertEqual(r["observed_at"],T+70)
        self.assertEqual(r["confirmed_at"],T)
        self.assertIsNone(S.outcome(r,[b(T,100,105,99),b(T+60,100,105,99)],T+120))
        self.assertIsNone(S.outcome(r,[b(T+120,100,105,99)],T+180))
        result=S.outcome(r,[b(T+120,100,105,99),b(T+180,103,105,102,104)],T+240)
        self.assertEqual(result,("TP2",1.375))
    def test_no_entry_no_winner_and_exact_window(self):
        r=self.observe()
        bs=[b(T+60+i*60,104,105,103,104) for i in range(3)]
        self.assertEqual(S.outcome(r,bs,T+240),("unfilled",None))
        self.assertIsNone(S.outcome(r,bs[:2],T+180))
    def test_gap_waits_then_fails_closed_and_conflict(self):
        r=self.observe()
        missing=[b(T+60),b(T+180,103,105,102,104)]
        self.assertIsNone(S.outcome(r,missing,T+240))
        self.assertEqual(S.outcome(r,missing,T+120+60+S.LATE_GRACE),("data_gap",None))
        conflicting=[b(T+60),b(T+60,100,102,98,101),b(T+120,103,105,102,104)]
        self.assertEqual(S.outcome(r,conflicting,T+60+60+S.LATE_GRACE),("data_gap",None))
        self.assertIsNone(S.outcome(r,[],T+120))
        self.assertEqual(S.outcome(r,[],T+120+S.LATE_GRACE),("data_gap",None))
    def test_entry_bar_stop_first_both_directions(self):
        for side in ("BUY","SELL"):
            r=self.observe(sig(side,"Fixture "+side))
            self.assertEqual(S.outcome(r,[b(T+60,100,105,95)],T+120),("SL",-1.125))
    def test_legacy_and_unknown_source_never_recertified(self):
        s=sig(name="Old")
        self.con.execute("INSERT INTO skipped_setups(key,confirmed_at,strat,tf,side,entry,sl,tp1,tp2,status,r) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (S.key(s),T,"Old","5","BUY",100,98,102,104,"TP2",2.5))
        S.detected(self.con,[s],observed_at=T+10,provider="oanda")
        self.observe(sig(name="Wrong source"),provider="other")
        S.advance(self.con,[b(T+60,100,105,95)],T+120)
        legacy,unknown=self.rows();self.assertIsNone(legacy["integrity_version"]);self.assertEqual(legacy["r"],2.5)
        self.assertEqual(unknown["status"],"source_unavailable");self.assertIsNone(unknown["r"])
        report=S.report(self.con)
        self.assertEqual(report["legacy"]["skipped"]["r"],2.5)
        self.assertEqual(report["coverage"]["legacy"],1)
        self.assertEqual(report["coverage"]["outcome_status"],{"source_unavailable":1})
    def test_coverage_only_explicit_rejection_never_pending_or_unknown(self):
        import strategy_direct as SD
        samples={n:sig(name=n) for n in ("Published","Rejected","Pending","Unknown","Cancelled","Unresolved")}
        for s in samples.values():self.observe(s)
        for n,state in (("Published","published"),("Rejected","rejected"),("Pending","pending"),("Cancelled","rejected"),("Unresolved","rejected")):
            s=samples[n];sid=1 if n=="Published" else None
            self.con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(SD.case_key(s),T,json.dumps({"state":state}),sid))
        self.con.execute("INSERT INTO signals VALUES(1,?)",(json.dumps(samples["Published"]),))
        self.con.executemany("INSERT INTO paper_pending VALUES(?,?)",[(SD.case_key(samples[n]),n.lower()) for n in ("Pending","Cancelled","Unresolved")])
        S.reason(self.con,samples["Unknown"],"ordinary loose reason")
        S.advance(self.con,[b(T+60),b(T+120,103,105,102,104)],T+180)
        report=S.report(self.con)
        self.assertEqual(report["taken"]["finished"],1);self.assertEqual(report["skipped"]["finished"],1)
        self.assertEqual(report["coverage"]["current"],6)
        self.assertEqual(report["coverage"]["publication_status"],dict(published=1,rejected=1,pending=1,cancelled=1,unresolved=1,not_published_unclassified=1))
        self.assertEqual(report["coverage"]["outcome_status"],{"TP2":6})
        first=self.rows()
        S.advance(self.con,[b(T+60,100,105,95)],T+180)
        self.assertEqual(first,self.rows())
    def test_unrelated_linked_signal_id_is_not_publication_evidence(self):
        import strategy_direct as SD
        a=sig(name="Candidate")
        self.observe(a)
        self.con.execute("INSERT INTO signals VALUES(1,?)",(json.dumps(sig(name="Unrelated")),))
        self.con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(SD.case_key(a),T,json.dumps({"state":"published"}),1))
        r=S.report(self.con)
        self.assertEqual(r["coverage"]["publication_status"],{"unresolved":1})
        self.assertEqual(r["taken"]["setups"],0)

    def test_shared_model_same_cost_assumptions(self):
        row=self.observe()
        bars=[b(T+60),b(T+120,101,103,100,102),b(T+180,100,101,99)]
        result=D.paper_result(row,row,bars,row["observed_at"],T+240)
        self.assertEqual(S.outcome(row,bars,T+240),(result["status"],result["R"]))
