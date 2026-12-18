import pathlib, sqlite3, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import competition as C, paper_lineup as PL


class League(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.execute("CREATE TABLE signals(setup TEXT,status TEXT,received TEXT,side TEXT,entry REAL,sl REAL)")

    def add(self, i, status):
        self.con.execute("INSERT INTO signals VALUES(?,?,?,?,?,?)", ("STRATEGY DIRECT · " + PL.FOCUS[i], status, "t", "BUY", 4000, 3995))

    def test_all_level(self):
        self.assertEqual({b["rank"] for b in C.standings(self.con)}, {1})
        self.assertIn("all level", C.line(self.con, {"strat": PL.FOCUS[0]}))

    def test_order_and_line(self):
        self.add(2, "TP2"); self.add(0, "SL"); self.add(1, "OPEN")
        rows = C.standings(self.con)
        self.assertEqual([b["name"] for b in rows], ["Hazway SDP", "London Breakout", "VWAP Pullback", "London ORB", "Liquidity Sweep", "Donchian"])
        self.assertAlmostEqual(rows[0]["R"], 3.95)
        self.assertIn("Hazway SDP is 1st · 1W 0L", C.line(self.con, {"strat": PL.FOCUS[2]}))
