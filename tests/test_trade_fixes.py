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


class BreakevenReplay(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {'HAZWAY_BE80': '1'}); p.start(); self.addCleanup(p.stop)

    """The server saves be80_bar and re-evaluates from the first minute on every check."""
    def run_trade(self, side, tail):
        s = ts(2027,1,12,10); d = 1 if side == "BUY" else -1
        def px(t, a, b):
            lo, hi = sorted((4000+d*a, 4000+d*b)); return dict(time=t, open=lo, high=hi, low=lo, close=hi)
        path = [(1,2), (.5,1), (-1,2), (2,5), (5,9)] + tail
        bars = [px(s-60+i*60, a, b) for i, (a, b) in enumerate(path)]
        row = {**sig(s), "side": side, "sl": 4000-d*9, "tp1": 4000+d*18, "tp2": 4000+d*27, "be80_bar": None}
        out = None
        for n in range(3, len(bars)+1):          # one check per new closed minute
            now = bars[n-1]["time"]+61
            for _ in range(2):                    # and a repeat check with no new data
                out = T.evaluate(row, bars[:n], now)
                if out.get("status") == "TP1": row.update(status="TP1", upd_bar=out["bar"]); break
                if out.get("status"): return out["status"]
                if out.get("be80_bar") is not None: row["be80_bar"] = out["be80_bar"]
        return row["status"]

    def test_stays_open_after_arming(self):
        for side in ("BUY", "SELL"): self.assertEqual(self.run_trade(side, [(8.5,11)]), "OPEN")

    def test_breakeven_only_when_price_comes_back_later(self):
        for side in ("BUY", "SELL"): self.assertEqual(self.run_trade(side, [(8.5,11), (-.5,8)]), "BE0")

    def test_runs_to_target(self):
        for side in ("BUY", "SELL"): self.assertEqual(self.run_trade(side, [(8.5,19), (19,28)]), "TP2")


class Fill(unittest.TestCase):
    def reset(self):
        GF._bars.clear(); GF._settled.clear(); GF._conflicts.clear(); GF._seen.clear(); GF._last_try = 0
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
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, status TEXT, upd_bar INTEGER, tracking_version TEXT, tracking_state TEXT, be80_bar INTEGER, r_out REAL, side TEXT, entry REAL, tp1 REAL, tp2 REAL, risk_pips REAL)")
        for age, alerts in [(120, True), (5*3600, False)]:
            with self.subTest(age=age):
                with self.db() as con:
                    con.execute("DELETE FROM signals")
                    con.execute("INSERT INTO signals VALUES(1,'OPEN',NULL,NULL,NULL,NULL,NULL,'BUY',4000,4018,4027,90)")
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

    def test_missing_spot_pauses_open_gold_tracking_on_the_desk(self):
        with self.db() as con:
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, status TEXT, upd_bar INTEGER, tracking_version TEXT, tracking_state TEXT, be80_bar INTEGER, r_out REAL, side TEXT, entry REAL, tp1 REAL, tp2 REAL, risk_pips REAL)")
            con.execute("INSERT INTO signals VALUES(1,'OPEN',NULL,NULL,NULL,NULL,NULL,'BUY',4000,4018,4027,90)")
        marks = []
        with mock.patch.object(self.S, "_spot_snapshot", lambda: None), \
             mock.patch.object(self.S, "mark", lambda agent, status, note, **k: marks.append((agent, status, note))):
            with mock.patch.object(self.S.agents, "market_status", lambda *a: (False, "shut")): asyncio.run(self.S.check_trades([]))
            self.assertEqual(marks, [])                                                        # a shut market is not a fault
            with mock.patch.object(self.S.agents, "market_status", lambda *a: (True, "open")): asyncio.run(self.S.check_trades([]))
        self.assertFalse(hasattr(self.S, "tracker_loop"))                                      # the desk loop already tracks: a second one would send every close twice
        with self.db() as con:
            self.assertEqual(con.execute("SELECT status FROM signals").fetchone()[0], "OPEN")
        self.assertTrue(marks)
        self.assertEqual(marks[0][0], "archive")
        self.assertEqual(marks[0][1], "failed")
        self.assertIn("Gold tracking paused", marks[0][2])
        self.assertIn("not updating", marks[0][2])



class ClosedTrades(unittest.TestCase):
    def test_board_is_told_whether_the_stop_or_target_closed_it(self):
        import sqlite3, tempfile, os
        from scanner import book as B, history as HI
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        def db():
            con = sqlite3.connect(path); con.row_factory = sqlite3.Row; return con
        B.init(db); now = 2_000_000_000
        with db() as con:
            for tick, pos, e, t, net, magic, why in (("1", "7", 0, now - 99, -1, 20270202, 3), ("2", "7", 1, now - 9, 50, 20270202, 5), ("3", "8", 1, now - 9, -20, 20270202, 4),
                                                     ("4", "9", 1, now - 9, 5, 111, 5), ("5", "6", 1, now - 9999, 5, 20270202, 5)):
                con.execute("INSERT INTO scanner_deals VALUES('a',?,?,?,?,'XAUUSD','BUY',1,1,?,?,?,'')", (tick, pos, e, t, net, magic, why))
        got = {c["pos"]: (c["net"], c["end"]) for c in HI.just_closed(db, "a", now)}
        self.assertEqual(got, {"7": (49, "TARGET"), "8": (-20, "STOP")})
        self.assertEqual(HI.just_closed(db, "b", now), [])


if __name__ == "__main__": unittest.main()
