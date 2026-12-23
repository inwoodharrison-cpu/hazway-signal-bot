import unittest, tempfile, os
import server, strategies as SG, paper_lineup as PL


class CoreLineup(unittest.TestCase):
    def test_only_core_in_their_sessions(self):
        by = PL.focus({}, SG, "paper")["by_session"]
        for session, names in by.items():
            self.assertEqual(names, [n for n, s in PL.CORE.items() if session in s])

    def test_second_trade_same_direction_is_held(self):
        with tempfile.TemporaryDirectory() as d:
            con = __import__("sqlite3").connect(os.path.join(d, "t.db"))
            con.row_factory = __import__("sqlite3").Row
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, received TEXT, status TEXT, setup TEXT)")
            con.execute("ALTER TABLE signals ADD COLUMN side TEXT")
            con.execute("INSERT INTO signals(received,status,side) VALUES('2026-01-01T00:00:00+00:00','OPEN','SELL')")
            con.commit()
            from unittest import mock
            with mock.patch.object(server, "db", lambda: con):
                self.assertIn("one open trade per direction", server.daily_loss_block("SELL"))
                self.assertNotIn("per direction", server.daily_loss_block("BUY") or "")


if __name__ == "__main__":
    unittest.main()
