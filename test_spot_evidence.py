import unittest
from spot_evidence import closed_five_snapshot,fresh_five_snapshot
from desk_accountability import evidence_state

class SpotEvidenceTests(unittest.TestCase):
    def test_closed_only(self):
        good={"time":600,"open":2500,"high":2502,"low":2499,"close":2501}
        rows=[good,dict(good,time=900),dict(good,time=300,high=2498),dict(good,time=601)]
        self.assertEqual(closed_five_snapshot(rows,950),[good])
        self.assertTrue(fresh_five_snapshot([good],950))
        self.assertFalse(fresh_five_snapshot([good],1276))
        self.assertFalse(fresh_five_snapshot([good],899))

    def test_evidence_age_is_not_fetch_age(self):
        stamp={"at":1000,"source":"spot","bar_close":900}
        self.assertEqual(evidence_state("structure",{"structure":stamp},1000)["state"],"fresh")
        for changes in ({"bar_close":600},{"source":"unverified chart"},{"bar_close":None},{"bar_close":1001}):
            self.assertNotEqual(evidence_state("structure",{"structure":dict(stamp,**changes)},1000)["state"],"fresh")
