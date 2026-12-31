"""Daily debrief failures must not discard independent research or activate trades."""
import datetime as dt
import json
import sqlite3
import tempfile
import types
import unittest
from contextlib import contextmanager, ExitStack
from unittest.mock import AsyncMock, Mock, patch

import training_center as TC

DAY="2026-12-14"
START,END=60,120
BAR=dict(time=START,open=2000,high=2001,low=1999,close=2000)

class Recovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=self.tmp.name+"/training.sqlite"
        @contextmanager
        def db():
            con=sqlite3.connect(self.path)
            try:
                with con: yield con
            finally: con.close()
        self.S=types.SimpleNamespace(db=db,_history=AsyncMock(return_value=[BAR]),agents=types.SimpleNamespace(quant_score=Mock(),scan_candidates=Mock()),record_transfer=Mock())
        with db() as con:
            TC.schema(con)
            con.execute("INSERT INTO training_briefings VALUES(?,?)",(DAY,'{"frozen":true}'))
        es=ExitStack();self.addCleanup(es.close)
        es.enter_context(patch.object(TC,"bounds",return_value=(START,END)))
        self.sweep=es.enter_context(patch("sweep_displacement.report",return_value={"sweep":1}))
        self.intel=es.enter_context(patch("trading_intelligence.historical",return_value={"study":1}))
        self.technical=es.enter_context(patch("chronological_training.simulate",return_value={"state":"technical replay complete"}))
        self.cohort=es.enter_context(patch.object(TC,"cohort",return_value={"observations":1}))
        self.paper=es.enter_context(patch("asia_paper.research_report",return_value={"coverage":{},"strategies":[]}))
    def saved(self):
        with self.S.db() as con:
            record=json.loads(con.execute("SELECT report FROM training_days WHERE day=?",(DAY,)).fetchone()[0])
            state,attempts=con.execute("SELECT state,attempts FROM training_attempts WHERE day=?",(DAY,)).fetchone()
        self.assertEqual(record["state"],state)
        self.assertEqual(TC.CITY_PHASE["phase"],"idle")
        return record,attempts
    async def test_complete_report_and_duplicate_claim(self):
        await TC.run_day(self.S,DAY)
        await TC.run_day(self.S,DAY)
        record,attempts=self.saved()
        self.assertEqual(record["state"],"complete")
        self.assertIsNone(record["session_paper_error"])
        self.assertEqual(attempts,1)
        self.sweep.assert_called_once()
    async def test_closed_day_never_fetches_or_inserts_failed_report(self):
        with patch.object(TC,"bounds",return_value=(END,END)):
            await TC.run_day(self.S,"2027-01-01")
        self.S._history.assert_not_awaited()
        with self.S.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM training_attempts").fetchone()[0],0)
    async def test_session_error_preserves_completed_replay(self):
        self.paper.side_effect=RuntimeError("storage unavailable")
        await TC.run_day(self.S,DAY)
        record,_=self.saved()
        self.assertEqual(record["state"],"partial")
        self.assertEqual(record["research"],{"sweep":1})
        self.assertEqual(record["cohort"],{"observations":1})
        self.assertIsNone(record["session_paper_research"])
        self.assertIn("storage unavailable",record["session_paper_error"])
    async def test_bad_sweep_and_cohort_do_not_discard_other_results(self):
        self.sweep.return_value={"bad":float("nan")}
        self.cohort.side_effect=ValueError("invalid row")
        await TC.run_day(self.S,DAY)
        record,_=self.saved()
        self.assertEqual(record["state"],"partial")
        self.assertIsNone(record["research"])
        self.assertIn("ValueError",record["research_error"])
        self.assertIsNone(record["cohort"])
        self.assertIn("invalid row",record["cohort_error"])
        self.assertEqual(record["intelligence_benchmark"],{"study":1})
        self.assertEqual(record["technical_replay"]["state"],"technical replay complete")
        self.assertEqual(record["session_paper_research"],{"coverage":{},"strategies":[]})
    async def test_history_failure_preserves_persisted_cohort(self):
        self.S._history.side_effect=RuntimeError("no history")
        self.paper.side_effect=RuntimeError("no paper report")
        await TC.run_day(self.S,DAY)
        record,_=self.saved()
        self.assertEqual(record["state"],"blocked")
        self.assertIn("no history",record["error"])
        self.assertEqual(record["cohort"],{"observations":1})
        self.assertIn("no paper report",record["session_paper_error"])
    async def test_superseded_claim_cannot_overwrite_new_report(self):
        def supersede(*args):
            with self.S.db() as con:
                con.execute("UPDATE training_attempts SET started=started+1,state='complete',attempts=2 WHERE day=?",(DAY,))
                con.execute("INSERT INTO training_days VALUES(?,?)",(DAY,'{"state":"complete","newer":true}'))
            return {"coverage":{},"strategies":[]}
        self.paper.side_effect=supersede
        await TC.run_day(self.S,DAY)
        record,attempts=self.saved()
        self.assertTrue(record["newer"])
        self.assertEqual(attempts,2)
    async def test_diagnostic_errors_do_not_block_due_debrief_or_spam_retries(self):
        self.paper.side_effect=RuntimeError("report unavailable")
        local=dt.datetime(2026,12,14,18,35,tzinfo=TC.NY)
        end=int(dt.datetime(2026,12,14,17,0,tzinfo=TC.NY).timestamp())
        with patch.object(TC,"latest_day",return_value=DAY),patch.object(TC,"bounds",return_value=(end-3600,end)),patch.object(TC,"run_day",new_callable=AsyncMock) as daily,patch.object(TC,"freeze_briefing",side_effect=RuntimeError("briefing unavailable")),patch.object(TC.time,"time",return_value=end+5700):
            bucket=await TC._training_iteration(self.S,None,local)
            self.assertEqual(await TC._training_iteration(self.S,bucket,local),bucket)
            daily.assert_awaited_with(self.S,DAY)
            self.assertEqual(daily.await_count,2)  # run_day itself claims once
            self.paper.assert_called_once()
            self.S.record_transfer.assert_not_called()

if __name__=="__main__": unittest.main()
