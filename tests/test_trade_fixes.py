import asyncio, datetime as dt, os, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gap_fill as GF
import signal_tracking as T
U = dt.timezone.utc
def ts(*a): return int(dt.datetime(*a, tzinfo=U).timestamp())
def bar(t, p): return dict(time=t, open=p, high=p+.5, low=p-.5, close=p)
def sig(start):
    return dict(received=dt.datetime.fromtimestamp(start+10, U).isoformat(), side="BUY", entry=4000., sl=3991.,
                tp1=4018., tp2=4027., status="OPEN", tracking_version=T.VERSION, upd_bar=None)


class Tracking(unittest.TestCase):
    def test_tracks_through_market_closures(self):
        cases = [(ts(2027,1,12,20), ts(2027,1,12,22), ts(2027,1,12,23)),   # winter nightly break
                 (ts(2027,7,13,19), ts(2027,7,13,21), ts(2027,7,13,22)),   # summer nightly break
                 (ts(2027,1,15,20), ts(2027,1,15,22), ts(2027,1,17,23))]   # weekend
        for start, close, reopen in cases:
            with self.subTest(start=start):
                bars = [bar(t, 4000) for t in range(start-600, close, 60)]
                bars += [bar(t, 4000) for t in range(reopen, reopen+3600, 60)] + [bar(reopen+3600, 4040)]
                self.assertEqual(T.evaluate(sig(start), bars, reopen+3800),
                                 {"state": "modelled_transition", "status": "TP2", "bar": reopen+3600})

    def test_ticks_while_closed_cannot_close_a_trade(self):
        start, close = ts(2027,1,15,20), ts(2027,1,15,22)
        bars = [bar(t, 4000) for t in range(start-600, close, 60)] + [bar(close+7200, 3900)]
        self.assertEqual(T.evaluate(sig(start), bars, close+7500)["state"], "monitoring")


class Fill(unittest.TestCase):
    def reset(self):
        GF._bars.clear(); GF._settled.clear(); GF._last_try = 0
    setUp = tearDown = reset

    def test_real_gap_waits_until_filled(self):
        start = ts(2027,1,12,10); hole = start+1800; now = start+7300
        truth = [bar(t, 3980 if t == hole else 4000) for t in range(start-600, start+7200, 60)]
        live = [b for b in truth if b["time"] != hole]
        self.assertEqual(T.evaluate(sig(start), live, now), {"state": "data_gap", "missing_minute": hole})
        self.assertTrue(asyncio.run(GF.fill(hole, now, fetch=lambda a, b: truth)))
        out = T.evaluate(sig(start), GF.merged(live), now, GF.settled())
        self.assertEqual((out["status"], out["bar"]), ("SL", hole))

    def test_failed_fill_changes_nothing(self):
        def boom(a, b): raise OSError
        self.assertFalse(asyncio.run(GF.fill(ts(2027,1,12,10), ts(2027,1,12,12), fetch=boom)))
        self.assertFalse(GF._bars or GF.settled())

    def test_only_old_empty_minutes_are_settled(self):
        start = ts(2027,1,12,10); now = start+7200; old, recent = start+600, now-600
        truth = [bar(t, 4000) for t in range(start, now, 60) if t not in (old, recent)]
        self.assertTrue(asyncio.run(GF.fill(old, now, fetch=lambda a, b: truth)))
        self.assertIn(old, GF.settled()); self.assertNotIn(recent, GF.settled())


class Server(unittest.TestCase):
    def setUp(self):
        import server
        self.S = server
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        def db():
            c = sqlite3.connect(os.path.join(d.name, "t.db")); c.row_factory = sqlite3.Row; return c
        self.db = db
        p = mock.patch.object(server, "db", db); p.start(); self.addCleanup(p.stop)

    def test_daily_loss_limit(self):
        now = int(dt.datetime.now(U).timestamp())
        with self.db() as con:
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, received TEXT, status TEXT, setup TEXT, upd_bar INTEGER)")
        for statuses, blocked in [([], False), (["SL","SL"], False), (["SL"]*3, True), (["SL"]*3+["BE"], False), (["SL"]*5, True)]:
            with self.subTest(statuses=statuses), mock.patch.dict(os.environ, {"HAZWAY_CITY_DAY_LIMIT_R": "3"}):
                with self.db() as con:
                    con.execute("DELETE FROM signals")
                    for s, at in [(s, now-60) for s in statuses] + [("SL", 1600000000)]:
                        con.execute("INSERT INTO signals(received,status,setup,upd_bar) VALUES(?,?,?,?)", ("2020-01-01T00:00:00+00:00", s, "x", at))
                self.assertIs(bool(self.S.daily_loss_block()), blocked)

    def test_catch_up_is_recorded_without_alerting(self):
        import hazway_push, trade_quality, skipped
        now = int(dt.datetime.now(U).timestamp())
        with self.db() as con:
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, status TEXT, upd_bar INTEGER, tracking_version TEXT, tracking_state TEXT, be80_bar INTEGER, side TEXT, entry REAL, tp1 REAL, tp2 REAL, risk_pips REAL)")
        for age, alerts in [(120, True), (5*3600, False)]:
            with self.subTest(age=age):
                with self.db() as con:
                    con.execute("DELETE FROM signals")
                    con.execute("INSERT INTO signals VALUES(1,'OPEN',NULL,NULL,NULL,NULL,'BUY',4000,4018,4027,90)")
                sent = []
                async def publish(*a, **k): sent.append(a)
                out = {"state": "modelled_transition", "status": "TP2", "bar": now-age}
                with mock.patch.object(self.S, "_spot_snapshot", lambda: {"source": "spot", "c1": []}), \
                     mock.patch.object(self.S, "mark", lambda *a, **k: None), \
                     mock.patch.object(self.S, "TG_TOKEN", None), \
                     mock.patch.object(trade_quality, "advance", lambda *a: None), \
                     mock.patch.object(skipped, "advance", lambda *a: None), \
                     mock.patch.object(T, "evaluate", lambda *a: out), \
                     mock.patch.object(hazway_push, "publish", publish):
                    asyncio.run(self.S.check_trades([]))
                with self.db() as con:
                    self.assertEqual(con.execute("SELECT status FROM signals").fetchone()[0], "TP2")
                self.assertIs(bool(sent), alerts)


if __name__ == "__main__": unittest.main()
