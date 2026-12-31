"""Regression tests: live-loss benching, stop-streak pause, /lot sizing, New York session clock."""
import asyncio, datetime as dt, os, sqlite3, tempfile, unittest
from types import SimpleNamespace
from unittest import mock
import agents as A

UTC = dt.timezone.utc

def store():
    path = tempfile.mkstemp(suffix=".db")[1]
    def db(): return sqlite3.connect(path)
    with db() as con:
        con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, received TEXT, side TEXT, setup TEXT, status TEXT, upd_bar INTEGER)")
        con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT)")
    return SimpleNamespace(db=db, mark=lambda *a, **k: None, SIGNAL_MODE="paper", MAX_SL_PIPS=80)

def add(S, setup, status, received, closed=None):
    with S.db() as con:
        con.execute("INSERT INTO signals(received,side,setup,status,upd_bar) VALUES(?,?,?,?,?)",
                    (received.isoformat(), "SELL", setup, status, int(closed.timestamp()) if closed else None))

class Bench(unittest.TestCase):
    def test_strategy_direct_losses_bench_that_strategy(self):
        S = store(); now = dt.datetime.now(UTC)
        for _ in range(5): add(S, "STRATEGY DIRECT · Donchian", "SL", now - dt.timedelta(days=1))
        self.assertIn("Donchian", A.ledger_drop(S))

    def test_expired_bench_needs_new_losses(self):
        S = store(); now = dt.datetime.now(UTC)
        for _ in range(5): add(S, "SNIPER · Donchian", "SL", now - dt.timedelta(days=30))
        A.set_setting(S, "dropped", {"Donchian": (now - dt.timedelta(days=1)).isoformat()})
        self.assertNotIn("Donchian", A.ledger_drop(S))
        self.assertNotIn("Donchian", A.ledger_drop(S))
        for _ in range(5): add(S, "SNIPER · Donchian", "SL", now)
        self.assertIn("Donchian", A.ledger_drop(S))

class Streak(unittest.TestCase):
    def check(self, closed_ago):
        S = store(); now = dt.datetime(2026, 12, 16, 12, tzinfo=UTC)
        for i in range(3): add(S, f"s{i}", "SL", now - dt.timedelta(hours=5), now - closed_ago)
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None): return now
        with mock.patch.object(A.dt, "datetime", Clock), mock.patch.dict(A.NEWS, {}, clear=True):
            return A.hedge(S, {"risk_pips": 70, "side": "BUY", "setup": "new"}, {"max_per_day": 10})
    def test_pause_counts_from_when_the_stop_hit(self):
        self.assertIn("3 stops", self.check(dt.timedelta(minutes=10)) or "")
    def test_pause_ends_after_two_hours(self):
        self.assertIsNone(self.check(dt.timedelta(hours=3)))

class Lot(unittest.TestCase):
    sig = {"entry": 2600.0, "sl": 2592.0, "risk_pct": 1}
    def test_never_rounds_risk_up(self):
        lots, _ = A._lots(5000, self.sig, 1.27)
        self.assertLessEqual(lots * 100 * 8 / 1.27, 50.0001)
    def test_account_too_small_for_minimum_lot(self):
        self.assertEqual(A._lots(100, self.sig, 1.27)[0], 0)
    def test_exact_size_not_floored_by_float_error(self):
        self.assertEqual(A._lots(800, self.sig, 1.0)[0], 0.01)
    def test_parse(self):
        self.assertEqual(A._balance("/lot £5,000"), 5000)
        for bad in ("/lot", "/lot .", "/lot ,", "/lot 1.2.3", "/lot 0"):
            self.assertIsNone(A._balance(bad), bad)

class Session(unittest.TestCase):
    def part(self, when):
        t0 = int(when.timestamp())
        c = [{"time": t0 - 300 * i, "open": 1, "high": 2, "low": 0, "close": 1} for i in range(400, 0, -1)]
        return A.quant_score({"side": "BUY", "time": t0, "risk_pips": 50}, c, None, {}, {})[1]["Session"]
    def test_summer(self):   # 07:30 UTC = 03:30 New York in July
        self.assertEqual(self.part(dt.datetime(2026, 7, 15, 7, 30, tzinfo=UTC)), 1)
    def test_winter(self):   # 07:30 UTC = 02:30 New York in December
        self.assertEqual(self.part(dt.datetime(2026, 12, 16, 7, 30, tzinfo=UTC)), 2)

class CouncilFinalSay(unittest.TestCase):
    def test_council_has_final_say_without_focus(self):
        import strategy_direct as SD
        with mock.patch.dict(os.environ, {"HAZWAY_FOCUS": "0"}, clear=True):
            self.assertFalse(SD.enabled("paper"))
    def test_focus_is_paper_only(self):
        import strategy_direct as SD
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(SD.enabled("paper"))
            self.assertFalse(SD.enabled("live"))

class Learning(unittest.TestCase):
    def settings(self, flag):
        S = store(); A.set_setting(S, "research_agent_accuracy", {"smc": {"n": 40, "right": 30}})
        with mock.patch.dict(os.environ, {"HAZWAY_AGENT_LEARNING": flag}):
            return A.get_settings(SimpleNamespace(db=S.db)).get("agent_accuracy") or {}
    def test_on(self): self.assertNotIn("smc", self.settings("1"))  # legacy research grades never auto-promote
    def test_off(self): self.assertNotIn("smc", self.settings("0"))

class Lock(unittest.TestCase):
    def post(self, path, env, headers):
        from fastapi.testclient import TestClient
        import server
        def no_task(coro): coro.close()
        with mock.patch.dict(os.environ, env), mock.patch.dict(server.WF, {"running": False}), \
             mock.patch.object(server.asyncio, "create_task", side_effect=no_task) as task:
            if "HAZWAY_ADMIN_KEY" not in env: os.environ.pop("HAZWAY_ADMIN_KEY", None)
            code = TestClient(server.app).post(path, headers=headers).status_code
        return code
    def test_locked(self):
        k = {"HAZWAY_ADMIN_KEY": "right"}
        for p in ("/api/walkforward/run", "/api/walkforward/compare"):
            self.assertEqual(self.post(p, {}, {}), 403)
            self.assertEqual(self.post(p, k, {}), 401)
            self.assertEqual(self.post(p, k, {"X-Hazway-Key": "wrong"}), 401)

if __name__ == "__main__": unittest.main()
