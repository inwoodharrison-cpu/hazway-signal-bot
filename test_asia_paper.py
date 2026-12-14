import unittest
from asia_paper import detect, in_window
from datetime import datetime, timezone

def bar(t):
    return dict(time=t,open=100,high=101,low=99,close=100)

class AsiaPaperTest(unittest.TestCase):
    def test_due_and_complete_only(self):
        end=3600
        lineup={"one":(None,{},1),"five":(None,{},5),"fifteen":(None,{},15)}
        def signals(name,c,mode,c1):
            last=end-(60 if name=="one" else 300)
            return [dict(time=last,side="BUY"),dict(time=last-300,side="BUY")]
        hits,checked,errors,due=detect([bar(t) for t in range(0,end,60)],end,lineup,signals)
        self.assertEqual((len(hits),len(checked),errors,due),(3,3,{},3))
        hits,checked,errors,due=detect([bar(t) for t in range(0,end,60) if t!=end-120],end,lineup,signals)
        self.assertEqual([x["strat"] for x in hits],["one"])
        self.assertEqual(set(errors),{"five","fifteen"})
    def test_not_due_or_over_budget(self):
        hits,checked,errors,due=detect([bar(0)],60,{"five":(None,{},5)},lambda *a: self.fail("unexpected scan"))
        self.assertEqual((hits,checked,errors,due),([],[],{},0))
        hits,checked,errors,due=detect([bar(0)],60,{"one":(None,{},1)},lambda *a: self.fail("unexpected scan"),budget=0)
        self.assertEqual((hits,checked,errors,due),([],[],{},1))
    def test_window(self):
        def t(h): return datetime(2026,12,15,h,tzinfo=timezone.utc).timestamp()
        self.assertTrue(in_window(t(0)))
        self.assertTrue(in_window(t(6)))
        self.assertFalse(in_window(t(7)))
