import datetime as dt, sqlite3, unittest
import city_desk, review


class WeekLimit(unittest.TestCase):
    def test_week_limit_locks(self):
        now = dt.datetime(2026, 12, 18, 12, tzinfo=dt.timezone.utc)  # Friday
        rows = [{"id": i, "status": "SL", "setup": "Hazway SDP", "received": f"2026-12-{14 + i // 2} 10:00:00", "upd_bar": None, "r_out": None}
                for i in range(8)]
        r = city_desk.risk(rows, now)
        self.assertLessEqual(r["week_r"], -6)
        self.assertEqual(r["state"], "locked")

    def test_week_resets_monday(self):
        now = dt.datetime(2026, 12, 21, 9, tzinfo=dt.timezone.utc)  # Monday
        rows = [{"id": i, "status": "SL", "setup": "Hazway SDP", "received": "2026-12-18 10:00:00", "upd_bar": None, "r_out": None} for i in range(8)]
        self.assertEqual(city_desk.risk(rows, now)["week_r"], 0)


class ReviewEod(unittest.TestCase):
    def test_eod_trade_counted(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,setup,status,received,side,entry,sl,raw,upd_bar,r_out)")
        now = dt.datetime.now(dt.timezone.utc)
        con.execute("INSERT INTO signals(setup,status,received,side,entry,sl,raw,upd_bar,r_out) VALUES('Donchian breakout 15m (50) ⚡','EOD',?, 'buy',2000,1990,'{}',NULL,2.5)", (now.strftime("%Y-%m-%d %H:%M:%S"),))
        out = review.build(con, now)
        row = next(x for x in out["rows"] if x["name"] == "Donchian")
        self.assertEqual(row["trades"], 1)
        self.assertGreater(row["R"], 2)


if __name__ == "__main__":
    unittest.main()
