import datetime as dt
import unittest
from unittest.mock import patch
import walkforward as wf
import replay

DAY = dt.date(2026, 12, 14)
T = int(dt.datetime.combine(DAY, dt.time(12), dt.timezone.utc).timestamp())
def bar(t, price=2000):
    return dict(time=t, open=price, high=price+1, low=price-1, close=price, complete=True)

class WalkForwardCoverage(unittest.TestCase):
    def test_failed_partial_and_successful_days_remain_explicit(self):
        history = [bar(T-300-i*300) for i in reversed(range(4000))]
        def picks(*a, coverage, **kw):
            coverage.update(attempted=2, completed=1, failed=1)
            return [], {}, {}
        ok = dict(ok=True, summary=dict(calls=0, closed=0, wins=0, R=0),
                  evaluation_coverage=dict(failed=0, unsupported_strategies=[]), calls=[])
        partial = {**ok, "evaluation_coverage": dict(failed=1, unsupported_strategies=["fib"])}
        with patch.object(wf, "picks_from",side_effect=picks), patch.object(replay,"run",side_effect=[ok, ValueError("fixture"), partial, ok, ok]):
            r=wf.run(history, [DAY], lambda *a: (9, {}))
        tot=r["total"]
        self.assertEqual((tot["days_requested"],tot["days_completed"],tot["days_partial"]), (5,4,1))
        self.assertEqual(tot["training_failures"],1)
        self.assertEqual(tot["weeks_complete"],0)
        self.assertFalse(tot["scheduled_replays_complete"])
        self.assertEqual(r["weeks"][0]["day_errors"][0]["date"], "2026-12-15")
        self.assertFalse(tot["portfolio_simulated"])
    def test_all_missing_history_is_not_a_complete_zero_trade_week(self):
        r=wf.run([], [DAY], lambda *a: (9, {}))
        self.assertEqual(r["total"]["weeks_requested"],1)
        self.assertEqual(r["total"]["weeks"],0)
        self.assertEqual(r["total"]["days_completed"],0)
        self.assertFalse(r["total"]["scheduled_replays_complete"])
    def test_replay_reports_actual_failed_and_unsupported_evaluations(self):
        with patch.object(replay.SG,"ALL",{"bad":(None,{},5),"fib":(None,{},5)}), patch.object(replay.SG,"session_of",return_value="ASIA"), patch.object(replay.SG,"signals",side_effect=RuntimeError("fixture")):
            r=replay.run([bar(T),bar(T+300)], DAY.isoformat(), {"ASIA":["bad","fib"]}, {"fib":"fib"}, lambda *a:(9,{}), zones=False)
        self.assertEqual(r["evaluation_coverage"],{"attempted":2,"failed":2,"unsupported_strategies":["fib"]})
    def test_sdp_does_not_book_target_across_gap_or_missing_fill(self):
        signals=[dict(time=T,side="BUY",entry=2000,sl=1994,tp1=2012,tp2=2018)]
        for c,expected in [([bar(T),bar(T+600,2020)],"DATA_GAP"),([bar(T),bar(T+300,2020)],"UNFILLED")]:
            trades=[]; weeks=[dict(week=DAY.isoformat(),ok=True,calls=0,closed=0,wins=0,R=0)]
            with patch("sdp.compute",return_value={"signals":signals}):
                wf._add_sdp(c,[DAY],weeks,trades,7,80)
            self.assertEqual(trades[0]["result"],expected)
            self.assertIsNone(trades[0]["R"])
            self.assertEqual(weeks[0]["calls"],1)
            self.assertEqual(weeks[0]["closed"],0)
