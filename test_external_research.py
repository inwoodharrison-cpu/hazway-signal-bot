import unittest
from external_research import load_rows, compare, replay

ROW=dict(channel="test",message_id="1",published_utc="2026-01-01T00:00:00Z",side="BUY",
         entry="3000",sl="2998",tp1="3004",order_type="market",evidence="original_verified")
T=1767225600
def bar(t,o,h,l,c): return dict(time=t,open=o,high=h,low=l,close=c)
class ResearchTests(unittest.TestCase):
    def test_edited_and_duplicate(self):
        rows=[ROW,ROW,{**ROW,"message_id":"2","evidence":"edited"}]
        valid,excluded=load_rows(rows)
        self.assertEqual(len(valid),1)
        self.assertEqual(excluded,{"duplicate message":1,"original unverified/edited":1})
    def test_market_no_prepublication_credit(self):
        rows=[bar(T,3000,3005,2999,3004),bar(T+60,3000,3001,2999,3001),bar(T+120,3001,3005,3000,3004)]
        r=compare([ROW],rows,0)["trades"][0]
        self.assertEqual(r["status"],"TP1")
        self.assertEqual(r["fill_time"],T+60)
        self.assertEqual(r["R"],2)
    def test_ambiguous(self):
        r=compare([ROW],[bar(T+60,3000,3005,2997,3000)],0)["trades"][0]
        self.assertEqual(r["status"],"ambiguous exit bar")
        self.assertIsNone(r["R"])
    def test_unfilled_limit(self):
        r=compare([{**ROW,"order_type":"limit"}],[bar(T+60,3002,3005,3001,3004)],0)["trades"][0]
        self.assertEqual(r["status"],"pending")
    def test_missing_data(self):
        r=compare([ROW],[bar(T+120,3000,3005,2999,3004)],0)["trades"][0]
        self.assertEqual(r["status"],"missing data")
if __name__=="__main__":unittest.main()
