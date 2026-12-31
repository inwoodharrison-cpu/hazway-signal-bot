import unittest
from unittest.mock import patch
from scanner.hayz_forward import candidates

class H1Forward(unittest.TestCase):
    def test_confirmation_only_and_no_repeat(self):
        start=36000
        zone={"born":start,"side":"demand","bottom":100.,"top":110.,"distal":100.}
        def bar(t,o,l,h,c):return dict(time=t,open=o,low=l,high=h,close=c,complete=True)
        rows=[bar(start,112.,111.,113.,112.),bar(start+60,112.,105.,113.,107.),bar(start+120,107.,106.,113.,112.)]
        with patch("scanner.hayz_forward.h1_poi",return_value=zone) as poi:
            first,_=candidates({}, rows,start+120)
            self.assertFalse(first)
            first,_=candidates({"bars":{}},rows,start+120)
            self.assertEqual([x["strat"].split(" · ")[1] for x in first],["first retest"])
            later,_=candidates({"bars":{}},rows,start+180)
            self.assertEqual([x["strat"].split(" · ")[1] for x in later],["proximal reclaim"])
            self.assertLess(later[0]["sl"],100)
            self.assertEqual(poi.call_args.args[1],start+120)
            self.assertTrue(later[0]["research_only"])
            self.assertEqual(candidates({"bars":{}},rows[1:],start+180)[1],"POI minute coverage incomplete")
    def test_invalidated_zone_cannot_reenter(self):
        start=36000; zone={"born":start,"side":"demand","bottom":100.,"top":110.,"distal":100.}
        rows=[dict(time=start,open=101,low=98,high=102,close=99,complete=True),dict(time=start+60,open=99,low=98,high=108,close=107,complete=True)]
        with patch("scanner.hayz_forward.h1_poi",return_value=zone):
            self.assertEqual(candidates({"bars":{}},rows,start+120),([],"POI invalidated by completed minute"))
