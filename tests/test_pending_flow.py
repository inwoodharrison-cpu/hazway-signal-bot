import asyncio, datetime as dt, json, os, sqlite3, tempfile, unittest
from unittest import mock
import paper_v2 as V2

TUE = int(dt.datetime(2027, 1, 12, 8, tzinfo=dt.timezone.utc).timestamp())


class Flow(unittest.TestCase):
    def setUp(self):
        import server
        self.S = server
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        def db():
            c = sqlite3.connect(os.path.join(d.name, "t.db")); c.row_factory = sqlite3.Row; return c
        self.db = db
        for p in (mock.patch.object(server, "db", db), mock.patch.object(server, "mark", lambda *a, **k: None)):
            p.start(); self.addCleanup(p.stop)
        with db() as con:
            con.execute("""CREATE TABLE signals(id INTEGER PRIMARY KEY AUTOINCREMENT, received TEXT, symbol TEXT, tf TEXT, side TEXT,
                entry REAL, sl REAL, tp1 REAL, tp2 REAL, risk_pips REAL, setup TEXT, score INTEGER, verdict TEXT, review TEXT, raw TEXT,
                status TEXT DEFAULT 'OPEN', tg_msg_id INTEGER, upd_bar INTEGER, tracking_version TEXT, tracking_state TEXT,
                tg_private_id INTEGER, be80_bar INTEGER, r_out REAL)""")
            con.execute("CREATE TABLE paper_pending(case_id TEXT PRIMARY KEY, created REAL, ca INTEGER, sig TEXT, state TEXT DEFAULT 'pending', reason TEXT)")

    def test_queue_fill_and_open(self):
        sig = {"strat": "London ORB 15m (retest)", "setup": "ORB", "side": "BUY", "symbol": "XAUUSD", "tf": "15", "entry": 4000.0, "sl": 3993.0,
               "tp1": 4010.0, "tp2": 4015.0, "time": TUE, "risk_pips": 70, "strategy_direct": {"verified": True, "risk_checks": {}}}
        self.assertIsNone(V2.apply(sig))
        self.assertTrue(self.S.queue_pending(sig))
        self.assertTrue(self.S.queue_pending(sig))          # a repeat offer does not add a second order
        with self.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM paper_pending").fetchone()[0], 1)
        ca = TUE + 300; lim = sig["entry"]
        minutes = [{"time": ca + 60 * k, "open": 4001, "high": 4002, "low": 4000.5, "close": 4001, "complete": True} for k in range(3)]
        minutes.append({"time": ca + 180, "open": 4001, "high": 4001.5, "low": lim - .5, "close": 4000, "complete": True})
        stamp = ca + 600
        sent = []
        async def notify(*a, **k): sent.append(a)
        with mock.patch.object(self.S, "daily_loss_block", lambda *a: None), mock.patch.object(self.S, "notify", notify), \
             mock.patch("desk_accountability.calendar_block", lambda *a: None), mock.patch("scanner.gold_guard.signal_block", lambda *a: None), mock.patch.object(self.S, "record_city_event", lambda *a, **k: None):
            asyncio.run(self.S.resolve_pending(minutes, stamp))
        with self.db() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM signals")]
            self.assertEqual(tuple(con.execute("SELECT state,reason FROM paper_pending").fetchone()), ("filled", None))
        self.assertEqual((len(rows), rows[0]["status"], rows[0]["entry"], rows[0]["sl"]), (1, "OPEN", lim, 3991.25))
        self.assertEqual(len(sent), 1)
        self.assertEqual(json.loads(rows[0]["raw"])["pending_fill_version"],V2.FILL_VERSION)
        got = dt.datetime.fromisoformat(rows[0]["received"]).timestamp()
        self.assertEqual(got, ca + 180 + 59)

    def test_pending_fill_cannot_bypass_kill_switch(self):
        sig = {"strat": "London ORB 15m (retest)", "setup": "ORB", "side": "BUY", "symbol": "XAUUSD", "tf": "15",
               "entry": 4000.0, "sl": 3993.0, "tp1": 4010.0, "tp2": 4015.0, "time": TUE,
               "risk_pips": 70, "strategy_direct": {"verified": True}}
        V2.apply(sig)
        self.S.queue_pending(sig)
        with self.db() as con:
            con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            con.execute("INSERT INTO settings VALUES('go_live',?)", ('{"killed":true}',))
            key = con.execute("SELECT case_id FROM paper_pending").fetchone()[0]
        with mock.patch.object(self.S, "notify", mock.AsyncMock()) as send:
            self.assertFalse(asyncio.run(self.S.open_filled(key, sig, TUE + 300, False)))
            send.assert_not_awaited()
        with self.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0], 0)
            self.assertEqual(tuple(con.execute("SELECT state,reason FROM paper_pending").fetchone()), ("cancelled", "kill switch is on"))

    def test_expiry_without_history_is_unresolved(self):
        sig = {"strat": "Donchian breakout 15m (50) \u26a1", "setup": "D", "side": "SELL", "symbol": "XAUUSD", "tf": "15", "entry": 4000.0, "sl": 4005.0,
               "tp1": 3990.0, "tp2": 3985.0, "time": TUE, "risk_pips": 70, "strategy_direct": {"verified": True}}
        V2.apply(sig); self.S.queue_pending(sig)
        with mock.patch.object(self.S.agents, "NEWS", {}):
            asyncio.run(self.S.resolve_pending([], TUE + 300 + 3600 + 400))
        with self.db() as con:
            state,reason=con.execute("SELECT state,reason FROM paper_pending").fetchone()
            self.assertEqual(state,"unresolved");self.assertIn("missing confirmed MID minute",reason)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0],0)


    def test_gap_wait_then_valid_expiry(self):
        sig = {"strat": "London ORB 15m (retest)", "setup": "ORB", "side": "BUY", "symbol": "XAUUSD", "tf": "15",
               "entry": 4000.0, "sl": 3993.0, "tp1": 4010.0, "tp2": 4015.0, "time": TUE, "risk_pips": 70,
               "strategy_direct": {"verified": True}}
        V2.apply(sig); self.S.queue_pending(sig)
        ca = TUE + 300
        seq = [{"time": ca+60*k, "open": 4001, "high": 4002, "low": 4000.5, "close": 4001, "complete": True} for k in range(60)]
        asyncio.run(self.S.resolve_pending(seq[1:2], ca+120))
        with self.db() as con:
            state, reason = con.execute("SELECT state,reason FROM paper_pending").fetchone()
            self.assertEqual(state, "pending"); self.assertIn("missing confirmed MID minute", reason)
        asyncio.run(self.S.resolve_pending(seq[:2], ca+120))
        with self.db() as con:
            self.assertEqual(tuple(con.execute("SELECT state,reason FROM paper_pending").fetchone()), ("pending",None))
        asyncio.run(self.S.resolve_pending(seq, ca+3600+400))
        with self.db() as con:
            self.assertEqual(con.execute("SELECT state FROM paper_pending").fetchone()[0], "cancelled")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0],0)


if __name__ == "__main__":
    unittest.main()
