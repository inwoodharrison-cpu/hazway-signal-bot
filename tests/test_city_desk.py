import contextlib
import datetime as dt
import json
import pathlib
import sqlite3
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import city_desk as D

NOW = dt.datetime(2026, 12, 16, 15, 0, tzinfo=dt.timezone.utc)


def row(i, status, minutes_ago, side="BUY", votes=()):
    at = NOW - dt.timedelta(minutes=minutes_ago)
    return {"id": i, "status": status, "side": side, "received": at.isoformat(),
            "upd_bar": int(at.timestamp()) - 60, "raw": json.dumps({"council": {"votes": list(votes)}})}


class CityDeskTest(unittest.TestCase):
    def test_calm_with_no_trades(self):
        self.assertEqual(D.risk([], NOW)["state"], "calm")

    def test_warning_near_limit(self):
        rows = [row(1, "SL", 400), row(2, "SL", 300), row(3, "BE", 250), row(4, "SL", 200)]
        self.assertEqual(D.risk(rows, NOW)["state"], "warning")

    def test_three_stops_locks_then_expires(self):
        rows = [row(i, "SL", 30 + i) for i in range(3)]
        self.assertIsNotNone(D.risk(rows, NOW)["pause_until"])
        self.assertIsNone(D.risk(rows, NOW + dt.timedelta(hours=3))["pause_until"])

    def test_yesterday_does_not_count(self):
        self.assertEqual(D.risk([row(1, "SL", 60 * 30)], NOW)["today_r"], 0)

    def test_next_release_picks_soonest_high_usd(self):
        def e(title, mins, impact="High", country="USD"):
            return {"title": title, "impact": impact, "country": country, "time": (NOW + dt.timedelta(minutes=mins)).isoformat()}
        news = {"risk_calendar": [e("FOMC", 240), e("CPI", 20), e("Minor", 5, "Low"), e("ECB", 2, country="EUR"), e("Old", -60)]}
        self.assertEqual(D.next_release(news, NOW)["title"], "CPI")
        self.assertIsNone(D.next_release({}, NOW))

    def test_leaderboard_counts_only_backers(self):
        votes = [{"agent": "smc", "dir": "BUY", "conf": 70}, {"agent": "news", "dir": "SELL", "conf": 60},
                 {"agent": "risk", "dir": "BUY", "conf": 90, "veto": True}]
        board = D.leaderboard([row(1, "TP2", 10, votes=votes), row(2, "SL", 5, votes=votes), row(3, "OPEN", 1, votes=votes)])
        self.assertEqual(board, [{"agent": "smc", "trades": 2, "wins": 1, "r": 1.5, "win_rate": .5}])

    def test_summary_reads_database(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE signals(id, received, side, status, raw, upd_bar, entry, sl, tp1, tp2)")
        con.execute("INSERT INTO signals VALUES(1,?,?,?,?,?,?,?,?,?)", (NOW.isoformat(), "BUY", "OPEN", "{}", None, 100, 99, 102, 103))
        con.execute("CREATE TABLE desk_cases(case_id, confirmed_at, evidence)")
        con.execute("INSERT INTO desk_cases VALUES('a', 5, ?)", (json.dumps({"decision": "SKIP", "signal": {"side": "BUY"}, "votes": [{"agent": "risk", "veto": True}]}),))
        con.execute("INSERT INTO desk_cases VALUES('bad', 6, 'not json')")

        class S:
            @staticmethod
            @contextlib.contextmanager
            def db():
                yield con
        out = D.summary(S, {}, NOW)
        self.assertEqual(len(out["trades"]), 1)
        self.assertEqual([d["verdict"] for d in out["decisions"]], ["SKIP"])
        self.assertTrue(out["decisions"][0]["votes"][0]["veto"])


if __name__ == "__main__":
    unittest.main()
