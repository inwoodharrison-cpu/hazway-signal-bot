import datetime as dt
import json
import sqlite3
import unittest
from execution_review import report, excursions
from signal_tracking import VERSION

class ExecutionReviewTests(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        self.con.row_factory=sqlite3.Row
        self.con.executescript("""
        CREATE TABLE strategy_direct_cases(case_id TEXT, confirmed_at INTEGER, evidence TEXT, signal_id INTEGER);
        CREATE TABLE precision_outcomes(case_id TEXT, variant TEXT, result TEXT);
        CREATE TABLE signals(id INTEGER,received TEXT,symbol TEXT,side TEXT,entry REAL,sl REAL,status TEXT,tracking_version TEXT,upd_bar INTEGER,raw TEXT);
        CREATE TABLE quality_loss_research(signal_id INTEGER,evidence TEXT);
        CREATE TABLE opportunity_rejections(id TEXT,first_seen REAL,result TEXT);
        CREATE TABLE desk_cases(case_id TEXT);
        """)
        self.con.commit()
    def test_readonly_empty(self):
        self.con.execute("PRAGMA query_only=ON")
        r=report(self.con,now=1200)
        self.assertEqual(r["precision_candidates"],0)
        self.assertEqual(r["loss_reviews"],[])
        with self.assertRaises(sqlite3.OperationalError):
            self.con.execute("INSERT INTO desk_cases VALUES ('bad')")
    def test_frozen_groups_overlap_and_rejections(self):
        for name,ts,sid in [('A',120,1),('B',240,None),('C',900,None)]:
            d={"signal":{"strat":name,"side":"BUY"},"state":"published" if sid else "held",
               "mandatory":{"precision":{"version":"precision-v1","regime":{"state":"trending"}}}}
            self.con.execute("INSERT INTO strategy_direct_cases VALUES (?,?,?,?)",(name,ts,json.dumps(d),sid))
        self.con.execute("INSERT INTO precision_outcomes VALUES ('A','original',?)",(json.dumps({"R":1.2,"status":"TP2","tp1":True}),))
        for k in ('A','B','D'): self.con.execute("INSERT INTO opportunity_rejections VALUES (?,300,?)",(k,json.dumps({"status":"TP2","R":1})))
        self.con.execute("INSERT INTO desk_cases VALUES ('B')")
        r=report(self.con,now=1200)
        self.assertEqual(r["precision_candidates"],3)
        self.assertEqual(r["precision_breakdown"]["strategy"]["A"]["total_R"],1.2)
        self.assertIsNone(r["precision_breakdown"]["strategy"]["B"]["expectancy_R"])
        self.assertEqual(r["same_direction_strategy_pairs_within_5m"],1)
        self.assertEqual(r["rejection_benchmark"]["examined"],1)
    def test_losses_no_asserted_cause(self):
        self.con.execute("INSERT INTO signals VALUES (1,'1970-01-01T00:00:15+00:00','XAUUSD','BUY',100,94,'SL',?,180,'{}')",(VERSION,))
        self.con.execute("INSERT INTO quality_loss_research VALUES (1,?)",(json.dumps({"state":"complete","original_tp1_after_stop":{"closed_at":300},"fixed_target_alternatives":{"80":{"status":"TP2"},"40":{"status":"SL"}}}),))
        r=report(self.con,now=1200)
        a=r["loss_reviews"][0]
        self.assertTrue(a["tp1_later"])
        self.assertEqual(a["fixed_target_stop_research"],{"80":"TP2"})
        self.assertNotIn("excursions",a)
        self.assertIn("cause not established",a["finding"])
    def test_pre_exit_excludes_terminal_bar(self):
        row={"received":"1970-01-01T00:00:15+00:00","status":"SL","tracking_version":VERSION,"upd_bar":180,"entry":100,"sl":94,"side":"BUY"}
        bars={60:{"high":103,"low":99},120:{"high":104,"low":98},180:{"high":120,"low":90}}
        r=excursions(row,bars,300)
        self.assertEqual(r["pre_exit_mfe_R"],.6667)
        self.assertEqual(r["pre_exit_mae_R"],.3333)
        del bars[120]
        self.assertEqual(excursions(row,bars,300)["state"],"data gap")
    def test_short_excursion(self):
        row={"received":"1970-01-01T00:00:15+00:00","status":"SL","tracking_version":VERSION,"upd_bar":120,"entry":100,"sl":106,"side":"SELL"}
        r=excursions(row,{60:{"high":103,"low":94},120:{"high":120,"low":80}},240)
        self.assertEqual(r["pre_exit_mfe_R"],1)
        self.assertEqual(r["pre_exit_mae_R"],.5)

if __name__=="__main__": unittest.main()
