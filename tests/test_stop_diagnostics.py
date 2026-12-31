"""Causal research-only stop diagnostics; official/legacy outcomes untouched."""
import json,sqlite3,unittest
from unittest.mock import patch
from scanner import target_study as T, stop_diagnostics as D
from tests.test_prospective_targets import AT, bar, prep, sig, quote

class StopDiagnostics(unittest.TestCase):
    def setUp(self):
        self.key,self.s=prep();self.t=self.s["first"];self.con=sqlite3.connect(":memory:")
    def row(self):
        return json.loads(self.con.execute("SELECT state FROM prospective_stop_paths").fetchone()[0])
    def capture(self,rows,now):
        T.save(self.con,[(self.key,self.s)],AT+3);T.advance(self.con,rows,now)
    def test_stop_same_minute_target_not_credited_and_later_known(self):
        t=self.t
        # Stop and TP1 crossed same M1: original stop-first result stays SL.
        a=bar(t,3500,3520,3491,3500)
        self.capture([a],t+60)
        original=json.loads(self.con.execute("SELECT state FROM prospective_target_cases").fetchone()[0])
        self.assertEqual(original["variants"]["100"]["status"],"SL")
        self.assertFalse(original["variants"]["100"]["tp1_hit"])
        s=self.row();self.assertTrue(s["same_minute_target_contact"]);self.assertFalse(s["target_later"])
        self.assertEqual(s["cursor"],t+60)
        b=bar(t+60,3500,3512,3499,3510)
        T.advance(self.con,[a,b],t+120)
        s=self.row();self.assertTrue(s["target_later"]);self.assertEqual(s["phase"],"pending")
        r=T.report(self.con,t+120)["stop_path_study"]
        self.assertEqual(r["later_tp1_observed"],1);self.assertEqual(r["same_minute_target_contact"],1)
        self.assertEqual(r["no_later_tp1_complete_path"],0)
        self.assertFalse(r["activation"]);self.assertNotIn('"entry":',json.dumps(r))
    def test_missing_minute_is_unknown_not_failed_direction(self):
        t=self.t;a=bar(t,3500,3501,3491,3500)
        self.capture([a],t+60)
        T.advance(self.con,[a,bar(t+120,3500,3520,3499,3510)],t+180)
        r=D.report(self.con,t+180)
        self.assertEqual(r["indeterminate"],1);self.assertEqual(r["later_tp1_observed"],0)
        self.assertEqual(r["gap_unknown"],1)
    def test_complete_60m_no_later_target(self):
        t=self.t;a=bar(t,3500,3501,3491,3500)
        self.capture([a],t+60)
        rows=[a]+[bar(t+i*60,3500,3504,3498,3502) for i in range(1,61)]
        T.advance(self.con,rows,t+61*60)
        r=D.report(self.con,t+61*60);self.assertEqual(r["complete_60m"],1)
        self.assertEqual(r["no_later_tp1_complete_path"],1);self.assertEqual(r["indeterminate"],0)
    def test_no_retroactive_stop_for_old_case(self):
        self.s.pop("stop_diagnostic_version")
        self.capture([bar(self.t,3500,3502,3491,3500)],self.t+60)
        r=T.report(self.con,self.t+60)["stop_path_study"]
        self.assertEqual(r["stops"],0);self.assertEqual(r["legacy_stop_observations_without_exact_minute"],1)
    def test_pre_stop_favorable_excursion_uses_surviving_candles(self):
        t=self.t
        self.capture([bar(t,3500,3506,3499,3505),bar(t+60,3501,3518,3491,3500)],t+120)
        self.assertLess(self.row()["pre_stop_mfe_pips"],100)
        self.assertGreater(self.row()["pre_stop_mfe_pips"],50)
    def test_duplicate_exact_alias_diagnoses_once(self):
        alias={**self.s,"strategy":"Gold candidate "+"a"*20+" · "+self.s["strategy"]}
        T.save(self.con,[(self.key,self.s),("alias",alias)],AT+3)
        T.advance(self.con,[bar(self.t,3500,3501,3491,3500)],self.t+60)
        self.assertEqual(D.report(self.con,self.t+60)["stops"],1)
    def test_failed_followup_savepoint_retries_finished_main_case(self):
        t=self.t;a=bar(t,3500,3501,3491,3500)
        T.save(self.con,[(self.key,self.s)],AT+3)
        # Capture inserts the path, then the independent advance fails.
        # The enclosing worker commits the main target result regardless.
        with patch.object(D,"advance",side_effect=RuntimeError("one-shot")):
            T.advance(self.con,[a],t+60)
        self.con.commit()
        original,done=self.con.execute("SELECT state,done FROM prospective_target_cases").fetchone()
        self.assertEqual(done,1)
        self.assertEqual(json.loads(original)["variants"]["100"]["stop_evidence"]["minute"],t)
        self.assertIsNone(self.con.execute("SELECT 1 FROM sqlite_master WHERE name='prospective_stop_paths'").fetchone())
        b=bar(t+60,3500,3512,3499,3510)
        T.advance(self.con,[a,b],t+120);self.con.commit()
        self.assertEqual(self.con.execute("SELECT state,done FROM prospective_target_cases").fetchone(),(original,1))
        self.assertEqual(self.row()["at"],t)
        self.assertTrue(self.row()["target_later"])
        T.advance(self.con,[a,b],t+120)
        self.assertEqual(self.con.execute("SELECT count(*) FROM prospective_stop_paths").fetchone()[0],1)
        self.assertEqual(self.con.execute("SELECT count(*) FROM prospective_stop_handoffs").fetchone()[0],1)
        self.assertEqual(T.report(self.con,t+120)["stop_path_study"]["pending_handoff_source_cases_before_alias_dedup"],0)

    def test_retry_after_missing_minutes_preserves_unknown(self):
        t=self.t;a=bar(t,3500,3501,3491,3500)
        T.save(self.con,[(self.key,self.s)],AT+3)
        with patch.object(D,"capture",side_effect=RuntimeError("one-shot")):
            T.advance(self.con,[a],t+60)
        self.con.commit()
        T.advance(self.con,[bar(t+120,3500,3520,3499,3510)],t+180)
        self.assertEqual(self.row()["at"],t)
        self.assertEqual(self.row()["phase"],"unknown_gap")
        self.assertFalse(self.row()["target_later"])

    def test_existing_precise_stop_with_aliases_reconciles_once(self):
        t=self.t;a=bar(t,3500,3501,3491,3500)
        alias={**self.s,"strategy":"Gold candidate "+"a"*20+" · "+self.s["strategy"]}
        T.save(self.con,[(self.key,self.s),("alias",alias)],AT+3)
        T.advance(self.con,[a],t+60)
        # Existing deployment had paths but no handoff receipt table.
        self.con.execute("DROP TABLE prospective_stop_handoffs")
        self.con.commit()
        T.advance(self.con,[a],t+60)
        self.assertEqual(self.con.execute("SELECT count(*) FROM prospective_stop_paths").fetchone()[0],1)
        self.assertEqual(self.con.execute("SELECT count(*) FROM prospective_stop_handoffs").fetchone()[0],2)
    def test_cap_hold_records_actual_standard_binding(self):
        with patch.object(T.Q,"plan",return_value=(None,{"reason":"requires more than 100 pips","stop_binding":"detector stop","required_pips":125})),patch("timeframe_review.review",return_value={"strict_shadow_eligible":False}):
            p=T.prepare([sig()],[],quote(),AT+3)
        T.save(self.con,p,AT+3)
        r=T.report(self.con,AT+4)
        self.assertEqual(r["stop_cap_attribution"]["binding_constraints"],{"detector stop":1})
        self.assertEqual(r["stop_cap_attribution"]["unknown_legacy_or_missing"],0)

if __name__=="__main__":unittest.main()
