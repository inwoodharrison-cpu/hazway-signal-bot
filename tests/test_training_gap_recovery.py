"""Bounded, same-provider training repairs never invent or resolve contradictory candles."""
import unittest
from unittest.mock import patch
import feeds
import training_center as TC

def bar(t,px=2000,complete=True):
    return dict(time=t,open=px,high=px+1,low=px-1,close=px,complete=complete)

class TrainingGapRecovery(unittest.TestCase):
    def test_exact_missing_ranges_keep_warmup_and_completed_candles(self):
        requests=[]
        def fetch(lo,hi):
            requests.append((lo,hi))
            return [bar(t) for t in range(lo,hi,60)]
        data,e=TC.recover_training_gaps([bar(0),bar(60),bar(240)],60,300,fetch)
        self.assertEqual(requests,[(120,240)])
        self.assertEqual([x["time"] for x in data],[0,60,120,180,240])
        self.assertEqual(e["recovered_minutes"],2)
        self.assertEqual(e["remaining_missing_ranges"],[])
        # The same result fed back cannot trigger additional requests.
        data,e=TC.recover_training_gaps(data,60,300,fetch)
        self.assertEqual(requests,[(120,240)])
        self.assertEqual(e["recovered_minutes"],0)

    def test_unavailable_and_conflicting_or_invalid_responses_remain_unknown(self):
        raw=[bar(60),bar(60,2100),bar(240)]
        def fetch(lo,hi):
            return [bar(120),bar(120,2100),bar(180,complete=False),bar(240,2200),bar(300),dict(time=180,open=2200,high=1,low=2,close=2200,complete=True)]
        data,e=TC.recover_training_gaps(raw,60,300,fetch)
        self.assertEqual([x["time"] for x in data],[240])
        self.assertEqual(data[0]["close"],2000)
        self.assertEqual(e["cached_conflict_ranges"],[[60,120]])
        self.assertEqual(e["remaining_missing_ranges"],[[60,240]])
        self.assertEqual(e["recovered_minutes"],0)
        def fail(*args): raise TimeoutError("private transport detail")
        data,e=TC.recover_training_gaps(raw,60,300,fail)
        self.assertEqual(e["requests"][0]["state"],"unavailable")
        self.assertEqual(e["requests"][0]["error"],"TimeoutError")
        self.assertEqual(e["remaining_missing_ranges"],[[60,240]])

    def test_identical_provider_duplicates_accepted_once_and_future_not_requested(self):
        data,e=TC.recover_training_gaps([],60,120,lambda *_:[bar(60),bar(60)])
        self.assertEqual(len(data),1)
        self.assertEqual(e["recovered_minutes"],1)
        with patch.object(TC.time,"time",return_value=100):
            data,e=TC.recover_training_gaps([],60,120,lambda *_:self.fail("future request"))
        self.assertEqual(data,[])
        self.assertEqual(e["remaining_missing_ranges"],[[60,120]])

    def test_bounded_requests_and_minute_budget(self):
        raw=[bar(t) for t in range(120,1441,120)]
        seen=[]
        def fetch(lo,hi):
            seen.append((lo,hi))
            return []
        TC.recover_training_gaps(raw,60,1500,fetch)
        self.assertEqual(len(seen),TC.TRAINING_GAP_MAX_REQUESTS)
        seen.clear()
        TC.recover_training_gaps([bar(3660)],60,3720,fetch)
        self.assertEqual(seen,[(60,3660)])
        seen.clear()
        TC.recover_training_gaps([],60,3720,fetch)
        self.assertEqual(seen,[])

    def test_exact_oanda_bids_only_and_completion_required(self):
        response={"instrument":"XAU_USD","granularity":"M1","candles":[
            {"time":"60","complete":True,"bid":{"o":"1","h":"2","l":"1","c":"2"}},
            {"time":"120","complete":False,"bid":{"o":"2","h":"3","l":"2","c":"3"}},
            {"time":"120","complete":True,"mid":{"o":"2","h":"3","l":"2","c":"3"}}]}
        with patch("oanda_data._get",return_value=response) as get:
            rows=feeds.training_bid_gap(60,180)
        self.assertEqual(len(rows),1)
        get.assert_called_once_with("/instruments/XAU_USD/candles",{"price":"B","granularity":"M1","from":60,"to":180,"includeFirst":"true"})
        with patch("oanda_data._get", return_value={**response,"instrument":"OTHER"}):
            with self.assertRaises(ValueError): feeds.training_bid_gap(60,180)
        with patch("oanda_data._get") as get:
            with self.assertRaises(ValueError): feeds.training_bid_gap(60,3720)
            get.assert_not_called()

class TrainingGapIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_debrief_persists_recovery_evidence_and_never_assumes_fill(self):
        import json,sqlite3,tempfile,types
        from contextlib import contextmanager,ExitStack
        from unittest.mock import AsyncMock,Mock
        for recover in (True,False):
            with self.subTest(recover=recover),tempfile.TemporaryDirectory() as tmp,ExitStack() as es:
                @contextmanager
                def db():
                    con=sqlite3.connect(tmp+"/training.sqlite")
                    try:
                        with con: yield con
                    finally: con.close()
                S=types.SimpleNamespace(db=db,_history=AsyncMock(return_value=[bar(60)]),
                    agents=types.SimpleNamespace(quant_score=Mock(),scan_candidates=Mock()))
                day="2026-12-14"
                with db() as con:
                    TC.schema(con)
                    con.execute("INSERT INTO training_briefings VALUES(?,?)",(day,'{"frozen":true}'))
                es.enter_context(patch.object(TC,"bounds",return_value=(60,180)))
                source=es.enter_context(patch("feeds.training_bid_gap",return_value=[bar(120)] if recover else []))
                sweep=es.enter_context(patch("sweep_displacement.report",return_value={"research":1}))
                es.enter_context(patch("trading_intelligence.historical",return_value={"study":1}))
                es.enter_context(patch("chronological_training.simulate",return_value={"state":"technical replay complete"}))
                es.enter_context(patch.object(TC,"cohort",return_value={"observations":1}))
                es.enter_context(patch("asia_paper.research_report",return_value={"coverage":{}}))
                await TC.run_day(S,day)
                source.assert_called_once_with(120,180)
                with db() as con:
                    report=json.loads(con.execute("SELECT report FROM training_days WHERE day=?",(day,)).fetchone()[0])
                self.assertEqual(report["state"],"complete" if recover else "partial")
                self.assertEqual(report["coverage"]["received_minutes"],2 if recover else 1)
                self.assertEqual(report["coverage"]["gap_recovery"]["recovered_minutes"],1 if recover else 0)
                self.assertEqual([x["time"] for x in sweep.call_args.args[0]],[60,120] if recover else [60])
