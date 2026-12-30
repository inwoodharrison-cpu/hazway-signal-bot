import unittest
from tools.strategy_causal_audit import inspect_strategy
def rows(n=400):
    return [{"time":i*300} for i in range(n)]
def signal(t):
    return dict(time=t,side="BUY",entry=100,sl=95,tp1=110,tp2=115,risk_pips=50)
class Audit(unittest.TestCase):
    def test_causal_signals_stable(self):
        fn=lambda n,r,e:[signal(x["time"]) for x in r if x["time"]%900==0]
        a=inspect_strategy("fixture",rows(),fn,cuts=(.7,),short=60,long=100,tail=20)
        self.assertEqual(a["status"],"checked")
        self.assertEqual(a["prefix_checks"][0]["missing"],0)
        self.assertEqual(a["warmup_checks"][0]["extra_or_changed"],0)
    def test_future_data_backdating_detected(self):
        fn=lambda n,r,e:[signal(x["time"]) for x in r[:-1]]
        a=inspect_strategy("fixture",rows(),fn,cuts=(.7,),short=60,long=100,tail=20)
        self.assertEqual(a["prefix_checks"][0]["missing"],1)
    def test_history_dependency_separate_from_lookahead(self):
        def fn(n,r,e): return [signal(x["time"]) for x in r[70:]]
        a=inspect_strategy("fixture",rows(),fn,cuts=(.7,),short=60,long=100,tail=20)
        self.assertEqual(a["prefix_checks"][0]["missing"],0)
        self.assertEqual(a["warmup_checks"][0]["missing"],20)
    def test_errors_not_zero_signals(self):
        def fn(*a): raise ValueError("fixture")
        a=inspect_strategy("fixture",rows(),fn,cuts=(.7,),short=60,long=100,tail=20)
        self.assertEqual(a["status"],"error")
        self.assertEqual(a["error_type"],"ValueError")
    def test_short_input_not_pass(self):
        self.assertEqual(inspect_strategy("fixture",rows(10))["status"],"insufficient_history")

class FibFillTiming(unittest.TestCase):
    def test_stop_on_fill_is_not_backdated(self):
        import strategies as sg
        import agents
        t=1800000000
        bars=[dict(time=t+i*300,open=2000,high=2004,low=1999,close=2000) for i in range(20)]
        bars.append(dict(time=t+20*300,open=2000,high=2001,low=1990,close=1998))
        setup=sg.make(bars[19]["time"],"BUY",2000,1996)
        self.assertIsNotNone(setup)
        self.assertEqual(sg.fib_entry([setup],bars[:-1],5,.5),[])
        result=sg.fib_entry([setup],bars,5,.5)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["time"],bars[-1]["time"])
        self.assertTrue(result[0]["stopped_on_fill"])
        risk=abs(result[0]["entry"]-result[0]["sl"])
        self.assertEqual(agents.sim(bars,result),[(-1-.25/risk,bars[-1]["time"])])
