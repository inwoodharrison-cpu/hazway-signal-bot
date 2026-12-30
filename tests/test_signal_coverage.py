import unittest
from scanner.signal_coverage import snapshot

class SignalCoverage(unittest.TestCase):
    def setUp(self):
        self.now=1000
        self.session=lambda now:"NEW YORK"
        self.last={"at":990,"signal_session":"NEW YORK","funnel":{"version":"scan-funnel-v1","armed":0,"detected":0}}

    def test_operational_unarmed_is_not_unknown_or_no_market(self):
        c=snapshot(self.last,self.now,self.session)
        self.assertEqual((c["state"],c["armed"],c["detected"]),("unarmed",0,0))
        self.assertIn("Gold Auto",c["scope"])

    def test_armed_but_no_detections_is_distinct(self):
        self.last["funnel"]["armed"]=2
        c=snapshot(self.last,self.now,self.session)
        self.assertEqual((c["state"],c["armed"],c["detected"]),("armed",2,0))

    def test_exact_strategy_names_must_match_observed_count(self):
        self.last["funnel"]["armed"]=1
        self.last["signal_strategies"]=["Observed example"]
        self.assertEqual(snapshot(self.last,self.now,self.session)["strategies"],["Observed example"])
        self.last["signal_strategies"]=["A","B"]
        self.assertIsNone(snapshot(self.last,self.now,self.session)["strategies"])

    def test_stale_future_invalid_or_other_session_is_not_zero(self):
        for overrides in [{"at":819},{"at":1001},{"at":True},{"signal_session":"OVERLAP"},
                          {"signal_session":None},{"funnel":None},
                          {"funnel":{"version":"old","armed":0,"detected":0}},
                          {"funnel":{"version":"scan-funnel-v1","armed":False,"detected":0}},
                          {"funnel":{"version":"scan-funnel-v1","armed":0,"detected":1}}]:
            with self.subTest(overrides=overrides):
                c=snapshot({**self.last,**overrides},self.now,self.session)
                self.assertEqual(c["state"],"unavailable")
                self.assertIsNone(c["armed"])
                self.assertIsNone(c["detected"])

if __name__=="__main__":unittest.main()
