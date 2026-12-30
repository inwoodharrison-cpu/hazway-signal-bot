import datetime as dt
import unittest
from unittest.mock import patch

import agents
import generic_exit_shadow as G
import strategies as SG

T=1800000000
def bar(t,o=100,h=101,l=99,c=100,**extra):
    return dict(time=t,open=o,high=h,low=l,close=c,**extra)
def sig(**kw):
    return {**dict(time=T,side="BUY",entry=100,sl=98,tp1=104,tp2=106),**kw}
def tape(rows,step=300,as_of=None):
    return G.Tape(rows,step,as_of if as_of is not None else T+300*500)

class GenericExitShadow(unittest.TestCase):
    def test_legacy_tail_books_profit_shadow_unresolved(self):
        rows=[bar(T),bar(T+300,101,105,100,104)]
        self.assertGreater(agents.sim(rows,[sig()])[0][0],0)
        self.assertEqual(tape(rows).outcome(sig()),("data_end",None))
    def test_gap_refuses_future_outcome(self):
        rows=[bar(T),bar(T+600,100,107,99,106)]
        self.assertGreater(agents.sim(rows,[sig()])[0][0],0)
        self.assertEqual(tape(rows).outcome(sig()),("data_gap",None))
    def test_contiguous_stop_first_and_adverse_gap_long_short(self):
        rows=[bar(T),bar(T+300,96,107,95,103)]
        self.assertEqual(tape(rows).outcome(sig()),("stop",(-4-.25)/2))
        short=sig(side="SELL",sl=102,tp1=96,tp2=94)
        r=[bar(T),bar(T+300,104,105,93,100)]
        self.assertEqual(tape(r).outcome(short),("stop",(-4-.25)/2))
        self.assertEqual(tape([bar(T),bar(T+300,100,107,97,102)]).outcome(sig()),("stop",(-2-.25)/2))
    def test_partial_then_target_and_real_288_bar_time_expiry(self):
        rows=[bar(T),bar(T+300,100,104,99,103),bar(T+600,104,107,103,106)]
        self.assertEqual(tape(rows).outcome(sig()),("target",(5-.25)/2))
        rows=[bar(T+i*60) for i in range(289)]
        self.assertEqual(tape(rows,60).outcome(sig()),("time",-.25/2))
        self.assertEqual(tape(rows[:-1],60).outcome(sig()),("data_end",None))
    def test_conflict_incomplete_invalid_and_future(self):
        first=bar(T); next_=bar(T+300,100,107,99,106)
        for bad in [dict(next_,complete=False),dict(next_,low=200),dict(next_,close=float("nan"))]:
            self.assertEqual(tape([first,bad]).outcome(sig()),("invalid_bar",None))
        self.assertEqual(tape([first,next_,dict(next_,high=108)]).outcome(sig()),("invalid_bar",None))
        self.assertEqual(tape([first,next_],as_of=T+599).outcome(sig()),("data_end",None))
    def test_fib_fill_stop_validated_without_claiming_entry_causality(self):
        s=sig(stopped_on_fill=True)
        self.assertEqual(tape([bar(T)]).outcome(s),("invalid_fill_evidence",None))
        self.assertEqual(tape([bar(T,97,101,96,100)]).outcome(s),("stop_on_fill",(-3-.25)/2))
        reports=tape([bar(T)]).report([sig(),s,{"exit_plan":"dappa","own_R":1}])
        self.assertEqual((reports["observed"],reports["resolved"],reports["unresolved"],reports["own_exit_excluded"]),(2,0,2,1))
        self.assertIn("Fib pre-fill",reports["scope"])
    def test_alpha_shadow_cannot_change_legacy_mode_or_stats(self):
        b=[bar(T),bar(T+300,100,107,99,106)]
        with patch.object(SG,"tf_of",return_value=5),patch.object(SG,"signals",return_value=[sig()]),patch.object(agents.time,"time",return_value=T+900):
            out=agents.test_variant("test",b,T+300)
            with patch.object(G,"Tape",side_effect=RuntimeError("shadow failure")):
                failed=agents.test_variant("test",b,T+300)
        self.assertEqual(out["exit_chronology_shadow"]["market"]["resolved"],1)
        self.assertEqual(failed["exit_chronology_shadow"]["market"]["status"],"unavailable")
        for k in ("entry","qualified","total_R","market_R","fib_R","sessions"):
            self.assertEqual(out[k],failed[k])
        self.assertEqual(out["entry"],"market")

    def test_annual_shadow_failure_cannot_change_pass_or_veto(self):
        import oanda_history as OH
        rows=[bar(T+i*300) for i in range(289)]
        windows=[(f"Q{i}",T,T+300,rows,{}) for i in range(4)]
        now=dt.datetime.fromtimestamp(T+300*500,dt.timezone.utc)
        with patch.object(OH,"gold_5m",return_value=rows), \
             patch.object(OH,"annual_windows",return_value=(T,T+300*500,windows)), \
             patch.object(SG,"LINEUP",{"test":(None,{},5)}), \
             patch.object(SG,"signals",return_value=[sig()] * 6), \
             patch.object(agents,"sim",side_effect=lambda c,sigs:[(1,x["time"]) for x in sigs]):
            normal=agents.validate_year(as_of=now)["strategies"]["test"]
            with patch.object(G,"Tape",side_effect=RuntimeError("shadow failure")):
                failed=agents.validate_year(as_of=now)["strategies"]["test"]
        for k in ("status","pass","trades","total_R","sessions"):
            self.assertEqual(normal[k],failed[k])
        self.assertTrue(normal["pass"])
        self.assertEqual(normal["years"]["Q0"]["exit_chronology_shadow"]["resolved"],6)
        self.assertEqual(failed["years"]["Q0"]["exit_chronology_shadow"]["status"],"unavailable")
        with patch.object(agents,"VAULT",{"strategies":{"test":failed}}):
            self.assertTrue(agents._vault_gate_ok("test"))

if __name__=="__main__": unittest.main()
