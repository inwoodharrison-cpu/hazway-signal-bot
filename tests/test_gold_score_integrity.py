"""Score ablation research only: causal post-observation M1 path and separate coverage."""
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace as NS
from scanner import book as B, gold_score_research as S


class ScoreIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=lambda:sqlite3.connect(self.tmp.name+"/score.db")
        B.init(self.db)
        # Simulate old deployed table before migration, retain old outcomes.
        with self.db() as con:
            con.execute("""CREATE TABLE gold_score_research(candle INTEGER, setup TEXT, side TEXT,
              cohort TEXT,strength REAL,threshold REAL,ranked INTEGER,opened REAL,entry REAL,
              stop REAL,target REAL,spread REAL,close_by REAL,last_bar REAL,live_r REAL,
              status TEXT,closed REAL,r REAL,PRIMARY KEY(candle,setup,side))""")
            con.execute("INSERT INTO gold_score_research VALUES(0,'legacy','BUY','score_blocked',50,70,0,1,100,94,112,.2,3600,1,999,'TARGET',60,999)")
            con.execute("INSERT INTO gold_score_research VALUES(0,'legacy-open','BUY','score_blocked',50,70,0,1,100,94,112,.2,3600,1,0,'OPEN',NULL,NULL)")
        S.init(self.db); S.init(self.db)

    def add(self,setup,side="BUY",cohort="score_blocked",deadline=600):
        stop,target=(94,112) if side=="BUY" else (106,88)
        with self.db() as con:
            con.execute("""INSERT INTO gold_score_research(candle,setup,side,cohort,strength,threshold,
               ranked,opened,entry,stop,target,spread,close_by,last_bar,live_r,status,integrity_version)
               VALUES(0,?,?,?,?,70,1,121,100,?,?,.2,?,180,0,'OPEN',?)""",
               (setup,side,cohort,50 if cohort=="score_blocked" else 80,stop,target,deadline,S.VERSION))
    def row(self,key):
        return B.rows(self.db,"SELECT * FROM gold_score_research WHERE setup=?",(key,))[0]
    def run_path(self,rows,now,source="oanda"):
        m=NS(source=source,bars={1:rows,15:[(0,100,900,1,900,1)]},
             quote={"bid":99999,"ask":100000,"ts":now,"tradeable":True})
        S.advance(self.db,m,now)
    def test_legacy_and_sampled_quote_never_count_as_current_winners(self):
        self.add("later")
        self.run_path([(120,100,1000,99,1000,1)],179)
        self.assertEqual(self.row("later")["status"],"OPEN")
        self.run_path([(180,100,113,99,112,1)],239) # incomplete
        self.assertIsNone(self.row("later")["filled_at"])
        self.run_path([(180,100,113,99,112,1)],240)
        t=self.row("later")
        self.assertEqual((t["status"],t["filled_at"],t["last_bar"]),("OPEN",180,240))
        self.assertIsNone(t["r"]) # target on entry minute deliberately not credited.
        self.run_path([(240,111,113,110,112,1)],300)
        t=self.row("later")
        self.assertEqual((t["status"],t["r"],t["closed"]),("TARGET",2,300))
        s=S.view(self.db)["cohorts"]["score_blocked"]
        self.assertEqual((s["observed"],s["current"],s["closed"],s["wins"],s["legacy_unverified"]),(3,1,1,1,2))
        self.assertEqual(s["net_r"],2)
        self.assertEqual(self.row("legacy")["r"],999)
        self.assertEqual(self.row("legacy-open")["status"],"OPEN")
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_paper"),[])
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_ideas"),[])

    def test_gap_and_conflict_are_unknown_not_profitable(self):
        self.add("gap")
        self.run_path([(180,100,101,99,100,1)],240)
        self.run_path([(300,100,114,99,113,1)],360)
        self.assertEqual(self.row("gap")["status"],"DATA_GAP")
        self.assertIsNone(self.row("gap")["r"])
        self.add("conflict")
        self.run_path([(180,100,101,99,100,1),(180,100,102,99,101,1)],240)
        self.assertEqual(self.row("conflict")["status"],"DATA_GAP")
        self.add("malformed")
        self.run_path([(180,100,99,101,100,1),(240,100,114,99,113,1)],300)
        self.assertEqual(self.row("malformed")["status"],"DATA_GAP")
        s=S.view(self.db)["cohorts"]["score_blocked"]
        self.assertEqual((s["closed"],s["unresolved"],s["wins"]),(0,3,0))

    def test_late_tail_waits_bounded_and_wrong_provider_never_used(self):
        self.add("late")
        self.run_path([(180,100,130,99,130,1)],240,source="yahoo")
        self.assertEqual(self.row("late")["status"],"OPEN")
        S.advance(self.db,None,240+S.LATE_GRACE)
        self.assertEqual(self.row("late")["status"],"DATA_GAP")
        self.assertIsNone(self.row("late")["r"])

    def test_unfilled_and_stop_first_and_sell_gap(self):
        self.add("unfilled")
        self.run_path([(t,110,111,109,110,1) for t in (180,240,300)],360)
        self.assertEqual((self.row("unfilled")["status"],self.row("unfilled")["r"]),("UNFILLED",None))
        self.add("both")
        self.run_path([(180,100,114,90,100,1)],240)
        self.assertEqual((self.row("both")["status"],self.row("both")["r"]),("STOP",-1))
        self.add("sell",side="SELL",cohort="score_passed")
        self.run_path([(180,100,101,99,100,1)],240)
        self.run_path([(240,110,112,109,111,1)],300)
        self.assertEqual(self.row("sell")["status"],"STOP")
        self.assertLess(self.row("sell")["r"],-1)
        s=S.view(self.db)["cohorts"]["score_blocked"]
        self.assertEqual((s["closed"],s["unfilled"],s["classifiable"],s["net_r_per_classifiable_candidate"]),(1,1,2,-.5))

    def test_time_exit_only_after_contiguous_path(self):
        self.add("time",deadline=305)
        self.run_path([(t,100,101,99,100,1) for t in (180,240,300)],360)
        t=self.row("time")
        self.assertEqual((t["status"],t["closed"]),("TIME",300))
        self.assertAlmostEqual(t["r"],-.1/6)

if __name__=="__main__":unittest.main()
