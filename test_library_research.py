import sqlite3
import unittest
from library_research import record, advance, report

class LibraryResearchTests(unittest.TestCase):
    def test_duplicate_and_outcome(self):
        con = sqlite3.connect(":memory:")
        sig = {"strat":"test","time":60,"side":"BUY","entry":100,"sl":99,"tp1":101,"tp2":102}
        record(con, [(sig,"not_armed")], 60, "range")
        record(con, [(sig,"armed")], 61, "trend")
        self.assertEqual(con.execute("SELECT COUNT(*) FROM library_opportunities").fetchone()[0],1)
        self.assertEqual(report(con)[0]["pending"],1)
        minutes = [{"time":120,"low":99.5,"high":100.5},
                   {"time":180,"low":100,"high":102.1}]
        advance(con, minutes, 240)
        row = report(con)[0]
        self.assertEqual(row["pending"],0)
        self.assertEqual(row["statuses"],{"TP2":1})
        self.assertEqual(row["eligibility"],"not_armed")

    def test_same_bar_stop_is_conservative(self):
        con = sqlite3.connect(":memory:")
        sig = {"strat":"test","time":60,"side":"BUY","entry":100,"sl":99,"tp1":101,"tp2":102}
        record(con, [(sig,"benched")],60,"range")
        advance(con,[{"time":120,"low":98,"high":103}],180)
        self.assertEqual(report(con)[0]["statuses"],{"SL":1})

if __name__ == "__main__":
    unittest.main()
