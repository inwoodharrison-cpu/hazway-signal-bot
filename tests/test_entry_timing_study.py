"""Paired entry study regression: causal, no retrospective capture/publication."""
import json, sqlite3, unittest
from copy import deepcopy
from scanner import entry_timing as E, target_study as T
from tests.test_prospective_targets import AT, prep, bar

class EntryTimingStudy(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        self.key,self.source=prep()
        self.t=self.source["first"]
        E.save(self.con,[(self.key,self.source)],AT+3)
    def state(self):
        return json.loads(self.con.execute("SELECT state FROM prospective_entry_timing").fetchone()[0])
    def step(self,rows,now):
        E.advance(self.con,rows,now)
        return self.state()
    def test_duplicate_registry_alias_is_one_opportunity(self):
        copy=deepcopy(self.source);copy["strategy"]="Gold candidate "+"a"*20+" · "+self.source["strategy"]
        E.save(self.con,[("different registry case id",copy)],AT+3)
        self.assertEqual(self.con.execute("SELECT count(*) FROM prospective_entry_timing").fetchone()[0],1)
        copy["side"]="SELL";E.save(self.con,[("other",copy)],AT+3)
        self.assertEqual(self.con.execute("SELECT count(*) FROM prospective_entry_timing").fetchone()[0],2)
    def test_retest_after_rejected_open_requires_closed_confirmation(self):
        t=self.t
        a=bar(t,3504,3505,3503,3504)
        b=bar(t+60,3499,3501,3498.5,3500.5)
        s=self.step([a,b],t+119)
        self.assertEqual(s["baseline"]["reason"],"next open outside original chase allowance")
        self.assertEqual(s["retest"]["phase"],"waiting")
        s=self.step([a,b],t+120)
        self.assertEqual(s["retest"]["phase"],"selected")
        self.assertNotIn("entered",s["retest"]["plan"])
        d=bar(t+120,3500,3511,3499.5,3510)
        s=self.step([a,b,d],t+180)
        self.assertEqual(s["retest"]["plan"]["entry_at"],t+120)
        x,y=E.paths(s)
        self.assertEqual(x[0],"no_entry");self.assertEqual(y[0],"resolved")
        self.assertTrue(y[3])
        r=E.report(self.con,t+180)
        self.assertEqual(r["paired_known"],1)
        self.assertEqual(r["retest_resolved_when_next_open_no_entry"],1)
        self.assertGreater(r["paired_delta_R"],0)
        self.assertEqual(r["paired_delta_attribution"]["retest_only"]["known_pairs"],1)
        self.assertEqual(r["paired_delta_attribution"]["retest_only"]["stressed_delta_R"],r["paired_stressed_delta_R"])
        self.assertIsNone(r["paired_delta_attribution"]["both_entered"]["stressed_delta_R"])
        self.assertEqual(r["paired_observed_utc_days"],1)
        self.assertLess(r["paired_stressed_delta_R"],r["paired_delta_R"])
        self.assertFalse(r["activation"])
        self.assertNotIn("raw_entry",json.dumps(r))
    def test_stop_touch_before_retest_cancels_without_hindsight(self):
        t=self.t
        a=bar(t,3501,3503,3491,3502)
        s=self.step([a],t+60)
        self.assertEqual(s["retest"]["reason"],"protective level touched before entry")
        self.assertEqual(E.paths(s)[1][:2],("no_entry",0.))
        r=E.report(self.con,t+60)
        self.assertEqual(r["paired_delta_attribution"]["next_open_only"]["known_pairs"],1)
        self.assertGreater(r["paired_delta_attribution"]["next_open_only"]["stressed_delta_R"],0)
        self.assertIsNone(r["paired_delta_attribution"]["both_entered"]["stressed_delta_R"])
        b=bar(t+60,3499,3501,3498,3500.5)
        s=self.step([a,b],t+120)
        self.assertEqual(s["retest"]["phase"],"finished")
    def test_both_entered_delta_is_separate_from_skipped_trades(self):
        t=self.t
        a=bar(t,3499.9,3501,3499,3500.5)
        b=bar(t+60,3500.3,3512,3499.5,3510)
        s=self.step([a,b],t+120)
        self.assertEqual([p[0] for p in E.paths(s)],["resolved","resolved"])
        r=E.report(self.con,t+120)
        self.assertEqual(r["paired_delta_attribution"]["both_entered"]["known_pairs"],1)
        self.assertEqual(r["paired_delta_attribution"]["both_entered"]["stressed_delta_R"],r["paired_stressed_delta_R"])
        self.assertEqual(r["paired_delta_attribution"]["next_open_only"]["known_pairs"],0)
    def test_gap_is_unknown_not_avoided_loss(self):
        t=self.t
        s=self.step([bar(t+60)],t+120)
        self.assertEqual(E.paths(s)[0][0],"unknown")
        self.assertEqual(E.paths(s)[1][0],"unknown")
        self.assertEqual(E.report(self.con,t+120)["paired_known"],0)
    def test_bounded_wait_no_reentry_is_known_no_trade(self):
        t=self.t
        rows=[bar(t+60*i,3504,3505,3503,3504) for i in range(5)]
        s=self.step(rows,t+300)
        self.assertEqual(s["retest"]["reason"],"no confirmation within five minutes")
        r=E.report(self.con,t+300)
        self.assertEqual(r["paired_delta_R"],0.)
        self.assertEqual(r["paired_delta_attribution"]["neither_entered"]["stressed_delta_R"],0.)
    def test_sell_confirmation_is_mirrored_and_entry_not_chased(self):
        con=sqlite3.connect(":memory:")
        sell={**self.source,"side":"SELL","stop":3508.}
        E.save(con,[("sell",sell)],AT+3)
        t=self.t
        bars=[bar(t,3501,3501.5,3499,3500),bar(t+60,3495,3496,3494,3495)]
        E.advance(con,bars,t+120)
        s=json.loads(con.execute("SELECT state FROM prospective_entry_timing").fetchone()[0])
        self.assertEqual(s["retest"]["confirmation_at"],t+60)
        self.assertEqual(E.paths(s)[1][:2],("no_entry",0.))
        self.assertEqual(s["retest"]["plan"]["reason"],"next open outside original chase allowance")
    def test_stale_window_never_backfills_unobserved_confirmation(self):
        t=self.t
        s=self.step([bar(t+300)],t+360)
        self.assertEqual(s["retest"]["reason"],"missing confirmation minute")
        self.assertEqual(E.paths(s)[1][0],"unknown")
    def test_no_new_order_or_held_wider_study(self):
        held=deepcopy(self.source);held["phase"]="held"
        wide=deepcopy(self.source);wide["cap_pips"]=200
        E.save(self.con,[("held",held),("wide",wide)],AT+3)
        self.assertEqual(self.con.execute("SELECT count(*) FROM prospective_entry_timing").fetchone()[0],1)
    def test_worker_savepoint_isolates_entry_study_failure(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from asia_paper import save
        con=sqlite3.connect(":memory:")
        S=SimpleNamespace(db=lambda:con)
        with patch.object(E,"advance",side_effect=ValueError("fixture")):
            save(S,[],[],AT+3,target_prepared=[(self.key,self.source)])
        self.assertEqual(con.execute("SELECT count(*) FROM prospective_target_cases").fetchone()[0],1)
        self.assertIsNone(con.execute("SELECT 1 FROM sqlite_master WHERE name='prospective_entry_timing'").fetchone())
        save(S,[],[],AT+3,target_prepared=[(self.key,self.source)])
        self.assertEqual(con.execute("SELECT count(*) FROM prospective_target_cases").fetchone()[0],1)
        self.assertEqual(con.execute("SELECT count(*) FROM prospective_entry_timing").fetchone()[0],1)
    def test_target_report_exposes_new_aggregate_separately(self):
        T.save(self.con,[(self.key,self.source)],AT+3)
        r=T.report(self.con,self.t+60)
        self.assertEqual(r["candidates"],1)
        self.assertEqual(r["entry_timing"]["opportunities"],1)
        self.assertFalse(r["entry_timing"]["activation"])

if __name__=="__main__":unittest.main()
