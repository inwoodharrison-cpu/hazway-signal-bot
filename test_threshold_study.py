import unittest
from threshold_study import compare,report

class ThresholdStudyTests(unittest.TestCase):
    def votes(self):
        return [{"agent":a,"dir":d,"conf":c,"veto":False,"reason":"fixture"} for a,d,c in [("risk","NEUTRAL",0),("structure","BUY",80),("liquidity","BUY",80),("macro","SELL",50)]]
    def test_thresholds(self):
        x=compare({"side":"BUY"},self.votes(),{}, {},7,{"state":"reviewed"})
        self.assertFalse(x["configs"]["strict_8_80"]["eligible"])
        self.assertTrue(x["configs"]["score7_support70"]["eligible"])
        r=report([(x,{"status":"TP2","R":2.4,"tp1":True})])
        self.assertEqual(r["groups"]["score7_support70"]["eligible"],1)
        self.assertEqual(r["groups"]["score7_support70"]["additional_vs_configured"]["resolved"],1)
    def test_safety(self):
        v=self.votes()
        v[0]["veto"]=True
        x=compare({"side":"BUY"},v,{}, {},10,{"state":"reviewed"})
        self.assertTrue(all(not c["eligible"] for c in x["configs"].values()))
        x=compare({"side":"BUY"},self.votes(),{}, {},10,{"state":"unavailable"})
        self.assertTrue(all(not c["eligible"] for c in x["configs"].values()))
