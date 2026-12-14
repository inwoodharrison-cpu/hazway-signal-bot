import unittest
from ob_reaction import aggregate, reaction, technical_gate
def bar(t,o,h,l,c):return dict(time=t,open=o,high=h,low=l,close=c)
class ReactionTests(unittest.TestCase):
    def setUp(self):self.z=dict(id="z",tf=15,side="BUY",bottom=98,top=100,formed_at=0,strength=2)
    def test_wait(self):self.assertEqual(reaction(self.z,[bar(0,102,103,101,102)])["state"],"WATCHING")
    def test_touch_only(self):self.assertEqual(reaction(self.z,[bar(0,101,102,99,99.5)])["state"],"TOUCHED")
    def test_rejection_only(self):self.assertEqual(reaction(self.z,[bar(0,99.6,100.5,99,100.3)])["state"],"REJECTED_WAIT_BOS")
    def test_confirm(self):
        x=[bar(0,99.6,100.5,99,100.3),bar(300,100.3,101.3,100.1,100.6)]
        self.assertEqual(reaction(self.z,x)["state"],"CONFIRMED")
        self.assertEqual(reaction(self.z,x+[bar(600,100.6,101,100.4,100.8)])["state"],"CONSUMED")
    def test_invalid(self):self.assertEqual(reaction(self.z,[bar(0,100,101,97,100.5)])["state"],"INVALIDATED")
    def test_aggregate_gap(self):self.assertEqual(aggregate([bar(0,1,2,1,2),bar(600,1,2,1,2)],15),[])
    def test_trend(self):
        c=dict(side="BUY",entry=100,tp1=104)
        self.assertIsNotNone(technical_gate(c,{"tfs":{"H4":{"trend":"DOWN"},"H1":{"trend":"UP"}}},[]))
    def test_opposition(self):
        c=dict(side="BUY",entry=100,tp1=104)
        self.assertIsNotNone(technical_gate(c,{"tfs":{k:{"trend":"UP"} for k in ("H4","H1")}},[dict(side="SELL",state="WATCHING",bottom=102,top=103)]))
if __name__=="__main__":unittest.main()
