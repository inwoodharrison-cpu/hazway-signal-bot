import json
import sqlite3
import unittest
from structure_gate import evaluate, directional_checks, active_pivots, opposing_sweeps, VERSION
from strategy_direct import schema, report, record
from test_strategy_direct import rows, native_history, candidate, T
from unittest.mock import patch
import types

def context(*directions):
    return {"cutoff":T,"complete":True,**{k:dict(direction=d) for k,d in zip(
        ("4h_direction","1h_structure","15m_setup","5m_entry"),directions)}}

def failed(checks): return [c["name"] for c in checks if not c["passed"]]

class Gate(unittest.TestCase):
    def test_live_recorded_1830_rsi_buy(self):
        # Frozen market context recorded by production BEFORE official #9.
        c=context("SELL","BUY","NEUTRAL","SELL")
        sig={"side":"BUY","strat":"RSI(2) reversion 5m (10/90)"}
        self.assertIn("5M entry confirmation",failed(directional_checks(sig,c)))
        self.assertIn("reversal context",failed(directional_checks(sig,c)))
    def test_live_recorded_1705_sweep_sell(self):
        # Frozen context for official #8, subsequently stopped.
        c=context("SELL","NEUTRAL","NEUTRAL","BUY")
        sig={"side":"SELL","strat":"Liquidity sweep 5m"}
        self.assertIn("5M entry confirmation",failed(directional_checks(sig,c)))
    def test_countertrend_reversal_requires_evidence_but_can_pass(self):
        sig={"side":"BUY","strat":"RSI(2) reversion"}
        self.assertEqual(failed(directional_checks(sig,context("SELL","BUY","BUY","BUY"))),[])
        self.assertIn("1H structure",failed(directional_checks(sig,context("SELL","SELL","BUY","BUY"))))
    def test_continuation_not_all_four_required(self):
        self.assertEqual(failed(directional_checks(candidate(),context("BUY","NEUTRAL","NEUTRAL","BUY"))),[])
        self.assertIn("trend context",failed(directional_checks(candidate(),context("SELL","BUY","BUY","BUY"))))
    def test_qualifying_no_future_peek(self):
        sig=candidate(); sig.update(sl=1994,tp1=2012,tp2=2018,risk_pips=60)
        m,h=rows(),native_history()
        proof=evaluate(sig,m,h)
        self.assertEqual(proof["state"],"passed",proof)
        future=dict(time=T,open=2000,high=3000,low=1000,close=1000,complete=True)
        self.assertEqual(proof,evaluate(sig,m+[future],{k:v+[future] for k,v in h.items()}))
        self.assertEqual(evaluate(sig,m,{} )["state"],"held")
    def test_sell_mirror(self):
        sig=candidate(); sig.update(side="SELL",sl=2006,tp1=1988,tp2=1982,risk_pips=60)
        def mirror(b):
            return {**b,"open":4000-b["open"],"close":4000-b["close"],"high":4000-b["low"],"low":4000-b["high"]}
        self.assertEqual(evaluate(sig,[mirror(x) for x in rows()],{k:[mirror(b) for b in v] for k,v in native_history().items()})["state"],"passed")
    def test_final_tp_obstructions_and_pivot_break(self):
        # Established H1 resistance at 2015; widened targets must stay clear.
        h=native_history()
        v=h[60]; i=len(v)-8
        for j in range(i-2,i+3):
            v[j].update(open=1990,close=1991,low=1989,high=2015 if j==i else 1992)
        sig=candidate(); sig.update(sl=1994,tp1=2012,tp2=2018,risk_pips=60)
        proof=evaluate(sig,rows(),h,context=context("BUY","BUY","BUY","BUY"))
        self.assertIn("room to TP2",proof["failed"])
        self.assertEqual(proof["tp2_obstacles"][0]["price"],2015)
        self.assertNotIn(2015,[x["price"] for x in active_pivots(v+[dict(time=T,open=2015,close=2016,high=2017,low=2014)],60,"BUY")])
    def test_recent_sweep_is_only_known_pivot_and_can_reclaim(self):
        b=[dict(time=i*300,open=2000,close=2000,low=1999,high=2002 if i==3 else 2001) for i in range(10)]
        b[8].update(high=2003,close=2000)
        self.assertTrue(opposing_sweeps(b,5,"BUY"))
        b[9].update(high=2004,close=2003)
        self.assertFalse(opposing_sweeps(b,5,"BUY"))
    def test_advisory_record_preserves_held_candidate_and_gate(self):
        con=sqlite3.connect(":memory:")
        S=types.SimpleNamespace(db=lambda:con)
        sig=candidate(); sig["strategy_direct"]["structure_gate"]={"state":"held","version":VERSION}
        record(S,sig,"rejected","market structure")
        original=dict(sig); original.pop("strategy_direct"); original["entry"]=1999
        record(S,original,None,council="SKIP")
        row=json.loads(con.execute("SELECT evidence FROM strategy_direct_cases").fetchone()[0])
        self.assertEqual(row["signal"]["entry"],2000)
        self.assertEqual(row["mandatory"]["structure_gate"]["state"],"held")
        con.close()

if __name__=="__main__": unittest.main()
