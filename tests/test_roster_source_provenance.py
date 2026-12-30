import unittest
from desk_accountability import roster,age_of

class CalendarSource(unittest.TestCase):
    def test_calendar_timestamp_and_actual_source_are_reported(self):
        r=roster({}, {}, {}, {"calendar_source":"Trading Economics","calendar_at":950,"at":999,
                  "sources":["Trading Economics"],"calendar_valid":True}, {}, True,1000)
        self.assertEqual(r["roles"]["news"]["evidence"]["source"],"Trading Economics")
        self.assertEqual(r["roles"]["news"]["evidence"]["age_s"],50)
        r=roster({}, {}, {}, {"sources":[],"at":999}, {}, True,1000)
        self.assertIsNone(r["roles"]["news"]["evidence"]["source"])
        self.assertEqual(r["roles"]["news"]["evidence"]["state"],"unavailable")
        self.assertIsNone(age_of(True,100))
if __name__=="__main__":unittest.main()
