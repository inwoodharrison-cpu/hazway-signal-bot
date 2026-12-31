import asyncio, datetime as dt, os, sqlite3, tempfile, time, types, unittest
from unittest import mock
from fastapi import FastAPI
from fastapi.testclient import TestClient

import go_live
from scanner import book as B

TOKEN = "k" * 32
NOW = 1798038120.0        # Wed 23 Dec 2026 15:02 UTC, session open


class Host:
    def __init__(self):
        self.path = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        def db():
            c = sqlite3.connect(self.path)
            c.row_factory = sqlite3.Row
            return c
        self.db = db
        B.init(self.db)
        with self.db() as con:
            con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
            con.execute("CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY, received TEXT, symbol TEXT, side TEXT, entry REAL, sl REAL, tp1 REAL, tp2 REAL, score REAL, setup TEXT, status TEXT, upd_bar INTEGER, r_out REAL)")
        self.app = FastAPI()
        self.TG_TOKEN = "t"
        self.TG_CHAT = "42"
        self.sent = []
        async def send(chat, text, **k):
            self.sent.append((chat, text)); return 1
        self.tg_send = send
        self.SIGNAL_MODE = "paper"
        self.SCANNER = types.SimpleNamespace(S=self, paused=False, auto=True, cmds=[], bridge=None, src=None,
                                             last_error=None, desk_watch=None,
                                             set_paused=lambda on: setattr(self.SCANNER, "paused", on),
                                             set_auto=lambda on: setattr(self.SCANNER, "auto", on),
                                             live_bridge=lambda now: self.SCANNER.bridge if self.SCANNER.bridge and now - self.SCANNER.bridge["at"] <= 30 else None)


class GoLive(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {
            "HAZWAY_KILL_TOKEN": TOKEN, "SCANNER_LIVE": "0", "SCANNER_TRADE_ALERTS": "1", "SCANNER_ENABLED": "1",
        })
        self.env.start()
        go_live.PENDING.clear()
        self.H = Host()
        go_live.install(self.H)
        self.addCleanup(self.env.stop)
        self.addCleanup(lambda: os.path.exists(self.H.path) and os.remove(self.H.path))
        self.addCleanup(go_live.PENDING.clear)

    def client(self):
        return TestClient(self.H.app)

    def test_get_kill_page_does_not_latch(self):
        c = self.client()
        r = c.get("/kill", params={"token": TOKEN})
        self.assertEqual(r.status_code, 200)
        self.assertIn("KILL THE BOT", r.text)
        self.assertFalse(go_live.blocked(self.H))

    def test_wrong_token_is_rejected(self):
        c = self.client()
        self.assertEqual(c.get("/kill").status_code, 401)
        self.assertEqual(c.get("/kill", params={"token": "x" * 32}).status_code, 401)
        self.assertEqual(c.post("/api/kill", headers={"x-hazway-kill": "nope" + "k" * 28}).status_code, 401)
        self.assertFalse(go_live.blocked(self.H))

    def test_post_kill_latches_and_resume_clears(self):
        c = self.client()
        r = c.post("/api/kill", headers={"x-hazway-kill": TOKEN})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["killed"])
        self.assertTrue(go_live.blocked(self.H))
        self.assertTrue(self.H.SCANNER.paused)
        self.assertFalse(self.H.SCANNER.auto)
        self.assertEqual(os.environ["SCANNER_LIVE"], "0")
        c.post("/api/resume", headers={"Authorization": "Bearer " + TOKEN})
        self.assertFalse(go_live.blocked(self.H))
        self.assertFalse(self.H.SCANNER.paused)

    def test_form_kill_and_status(self):
        c = self.client()
        r = c.post("/kill", data={"token": TOKEN, "action": "kill"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("KILLED", r.text)
        st = c.get("/api/go-live", params={"token": TOKEN}).json()
        self.assertTrue(st["killed"])
        self.assertTrue(st["token_set"])

    def test_mt5_daily_loss_kills(self):
        self.H.SCANNER.bridge = {"at": time.time(), "equity": 970, "day_start": 1000, "stop_latched": False}
        why = go_live.daily_loss_reason(self.H, time.time())
        self.assertIn("MT5 daily loss", why)
        st = go_live.enforce(self.H, time.time())
        self.assertTrue(st["killed"])
        self.assertEqual(st["by"], "daily-loss")
        self.assertTrue(self.H.SCANNER.paused)
        bots = {c["bot"]: c["cmd"] for c in self.H.SCANNER.cmds}
        self.assertEqual(bots.get("gold"), "kill")
        self.assertEqual(bots.get("sar"), "kill")
        self.assertEqual(os.environ["SCANNER_LIVE"], "0")

    def test_stop_latched_kills(self):
        self.H.SCANNER.bridge = {"at": time.time(), "equity": 1000, "day_start": 1000, "stop_latched": True}
        self.assertEqual(go_live.daily_loss_reason(self.H, time.time()), "MT5 daily stop latched")

    def test_gold_daily_kills_when_mt5_quiet(self):
        with mock.patch("go_live.gold_daily", return_value="daily loss 3.2R (limit 3.0R)"):
            why = go_live.daily_loss_reason(self.H, time.time())
            self.assertIn("3.2R", why)
            go_live.enforce(self.H)
        self.assertTrue(go_live.blocked(self.H))

    def test_paper_daily_when_no_mt5(self):
        with self.H.db() as con:
            for i in range(4):
                con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,status,closed,r) VALUES(1,?,'BUY','X','STOP',?,?)",
                            (str(i), time.time(), -1.0))
        why = go_live.paper_daily(self.H.db, time.time(), B.rules())
        self.assertIsNotNone(why)
        self.assertIn("paper daily loss", why)

    def test_inside_limits_does_not_kill(self):
        self.H.SCANNER.bridge = {"at": time.time(), "equity": 1001, "day_start": 1000, "stop_latched": False}
        with mock.patch("go_live.gold_daily", return_value=None):
            self.assertIsNone(go_live.daily_loss_reason(self.H, time.time()))
        go_live.enforce(self.H)
        self.assertFalse(go_live.blocked(self.H))

    def test_kill_is_idempotent(self):
        go_live.kill(self.H, "first", "test")
        go_live.kill(self.H, "second", "test")
        self.assertEqual(go_live.load(self.H.db)["reason"], "first")

    def test_telegram_kill_and_resume(self):
        msg = go_live.telegram_cmd(self.H, "/kill")
        self.assertIn("ON", msg)
        self.assertTrue(go_live.blocked(self.H))
        self.assertIn("OFF", go_live.telegram_cmd(self.H, "/resume"))
        self.assertFalse(go_live.blocked(self.H))
        self.assertIn("Running", go_live.telegram_cmd(self.H, "/gostatus"))

    def test_watch_tick_kills_on_daily_loss_and_heartbeats(self):
        self.H.SCANNER.bridge = {"at": time.time(), "equity": 900, "day_start": 1000, "stop_latched": False}
        st = go_live.tick(self.H, time.time())
        self.assertTrue(st["killed"])
        self.assertTrue(st.get("watch_at"))
        pub = go_live.public_status(self.H)
        self.assertTrue(pub["killed"])
        self.assertTrue(pub["daily_hit"])
        self.assertIsNotNone(pub["watch_age_s"])

    def test_trade_alerts_flush_to_telegram(self):
        go_live.note_trade("Paper OPEN EURUSD BUY", "PULLBACK", "trade")
        asyncio.run(go_live.flush(self.H))
        self.assertEqual(self.H.sent[0][0], "42")
        self.assertIn("Paper OPEN", self.H.sent[0][1])

    def test_direct_push_does_not_wait_for_telegram(self):
        import hazway_push
        async def scenario():
            pushed=asyncio.Event()
            async def telegram(*args,**kwargs):
                await asyncio.wait_for(pushed.wait(),.5)
                self.H.sent.append(("42","delivered"))
            async def push(*args,**kwargs):
                self.assertGreater(kwargs["ttl"],0)
                self.assertLessEqual(kwargs["ttl"],60)
                pushed.set()
            self.H.tg_send=telegram
            go_live.note_trade("Paper OPEN XAUUSD BUY","Entry 3500 | SL 3494 | TP 3510","trade")
            with mock.patch.object(hazway_push,"publish",side_effect=push):
                await asyncio.wait_for(go_live.flush(self.H),1)
            self.assertTrue(pushed.is_set())
            self.assertEqual(self.H.sent,[("42","delivered")])
        asyncio.run(scenario())

    def test_missing_token_locks_the_url(self):
        with mock.patch.dict(os.environ, {"HAZWAY_KILL_TOKEN": "", "HAZWAY_ADMIN_KEY": ""}):
            self.assertEqual(self.client().get("/kill", params={"token": TOKEN}).status_code, 503)

    def test_health_fault_on_dead_scanner_task(self):
        done = mock.Mock()
        done.done.return_value = True
        done.cancelled.return_value = False
        self.H.app.state.scanner_task = done
        faults = dict(go_live.health_faults(self.H, NOW))
        self.assertIn("scanner_task", faults)

    def test_stale_scan_in_session_hours(self):
        with self.H.db() as con:
            con.execute("INSERT INTO scanner_scans VALUES(?,?,?,?,?,?)", (int(NOW - 12 * 60), 1, 1, 2, 10, "[]"))
        faults = dict(go_live.health_faults(self.H, NOW))
        self.assertIn("scan_stale", faults)

    def test_stale_mt5_report(self):
        self.H.SCANNER.bridge = {"at": NOW - 400, "equity": 1000, "day_start": 1000}
        faults = dict(go_live.health_faults(self.H, NOW))
        self.assertIn("mt5_stale", faults)

    def test_disabled_scanner_does_not_fault_on_its_own_loop(self):
        done = mock.Mock()
        done.done.return_value = True
        done.cancelled.return_value = False
        self.H.app.state.scanner_task = done
        with self.H.db() as con:
            con.execute("INSERT INTO scanner_scans VALUES(?,?,?,?,?,?)", (int(NOW - 12 * 60), 1, 1, 2, 10, "[]"))
        with mock.patch.dict(os.environ, {"SCANNER_ENABLED": "0"}):
            faults = dict(go_live.health_faults(self.H, NOW))
        self.assertNotIn("scanner_task", faults)
        self.assertNotIn("scan_stale", faults)

    def test_daily_kill_matches_gold_block_not_weekly(self):
        self.assertTrue(go_live.is_daily_kill("daily loss limit: -3.2R today (limit -3R), no new calls until midnight UK"))
        self.assertTrue(go_live.is_daily_kill("daily loss 3.2R (limit 3.0R)"))
        self.assertFalse(go_live.is_daily_kill("weekly loss limit: -7R this week"))
        self.assertFalse(go_live.is_daily_kill("one open trade per direction: BUY"))
        self.assertFalse(go_live.is_daily_kill("open trade limit: 3 already open"))
        self.assertFalse(go_live.is_daily_kill(None))

    def test_gold_city_desk_closed_losses_trip_the_day_limit(self):
        now = time.time()
        iso = dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat()
        with self.H.db() as con:
            for i in range(4):
                con.execute("INSERT INTO signals(received,symbol,side,entry,sl,tp1,tp2,setup,status,upd_bar) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (iso, "XAUUSD", "BUY", 2000, 1990, 2020, 2040, "london_breakout", "SL", int(now)))
        why = go_live.gold_daily(self.H, now)
        self.assertIsNotNone(why)
        self.assertIn("daily loss", why)
        self.H.SCANNER.bridge = None
        go_live.enforce(self.H, now)
        self.assertTrue(go_live.blocked(self.H))

    def test_trade_alerts_can_be_silenced_kill_cannot(self):
        with mock.patch.dict(os.environ, {"SCANNER_TRADE_ALERTS": "0"}):
            go_live.note_trade("Paper OPEN EURUSD BUY", "x", "trade")
            asyncio.run(go_live.flush(self.H))
            self.assertEqual(self.H.sent, [])
            go_live.kill(self.H, "test", "test")
            asyncio.run(go_live.flush(self.H))
            self.assertTrue(any("KILL SWITCH ON" in t[1] for t in self.H.sent))

    def test_public_status_does_not_leak_the_token(self):
        pub = go_live.public_status(self.H)
        blob = str(pub)
        self.assertNotIn(TOKEN, blob)
        self.assertTrue(pub["token_set"])
        self.assertIn("killed", pub)

    def test_api_kill_alerts_immediately(self):
        r = self.client().post("/api/kill", headers={"x-hazway-kill": TOKEN})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(any("KILL SWITCH ON" in t[1] for t in self.H.sent))

    def test_watch_tick_runs_without_scanner_compute(self):
        self.H.SCANNER = None
        st = go_live.tick(self.H, time.time())
        self.assertTrue(st.get("watch_at"))
        self.assertFalse(st.get("killed"))

    def _feed_src(self, mode="oanda", oanda="live 104", kraken="live 16", yahoo="standby", quote_ts=None):
        from scanner.alerts import Watch
        now = quote_ts if quote_ts is not None else NOW
        src = types.SimpleNamespace(mode=mode, status={"oanda": oanda, "kraken": kraken, "yahoo": yahoo},
                                    markets={"BTCUSD": types.SimpleNamespace(source="kraken", quote={"ts": now})})
        self.H.SCANNER.src = src
        self.H.SCANNER.last_error = None
        self.H.SCANNER.desk_watch = Watch(self.H.SCANNER, NOW)
        return src

    def test_health_reports_feed_status(self):
        self._feed_src()
        self.H.FEED = types.SimpleNamespace(status=lambda now: {
            "active": "oanda", "active_label": "OANDA practice XAU_USD", "order": ["oanda"],
            "providers": {"oanda": "ok"}})
        self.H.shared_quote = lambda: {"status": "STREAMING", "streaming": True, "age_s": 2, "provider": "oanda"}
        pub = go_live.public_status(self.H, NOW)
        feed = pub["feed"]
        self.assertEqual(feed["scanner"]["mode"], "oanda")
        self.assertIn("live", feed["scanner"]["oanda"])
        self.assertEqual(feed["gold_quote"]["status"], "STREAMING")
        self.assertFalse(feed["scanner_live"])
        self.assertFalse(feed["auto_live"])
        self.assertEqual(feed["signal_mode"], "paper")
        self.assertFalse(feed["signal_mode_stale"])
        self.assertFalse(feed["ea_allow_real_default"])
        self.assertNotIn("yahoo_mode", pub["faults"])
        self.assertNotIn(TOKEN, str(pub))

    def test_yahoo_mode_is_a_health_fault(self):
        self._feed_src(mode="yahoo", oanda="not connected", yahoo="delayed 90")
        faults = dict(go_live.health_faults(self.H, NOW))
        self.assertIn("yahoo_mode", faults)
        feed = go_live.feed_status(self.H, NOW)
        self.assertEqual(feed["scanner"]["mode"], "yahoo")
        self.assertTrue(str(feed["scanner"]["oanda"]).startswith("not connected"))

    def test_gold_polled_is_a_health_fault(self):
        self.H.shared_quote = lambda: {"status": "POLLED SPOT", "streaming": False, "age_s": 8, "provider": "oanda"}
        faults = dict(go_live.health_faults(self.H, NOW))
        self.assertIn("gold_polled", faults)
        self.H.shared_quote = lambda: {"status": "MARKET CLOSED", "streaming": False, "age_s": None}
        faults = dict(go_live.health_faults(self.H, NOW))
        self.assertNotIn("gold_polled", faults)

    def test_signal_mode_stale_without_restart(self):
        self.H.SIGNAL_MODE = "paper"
        with mock.patch.dict(os.environ, {"HAZWAY_SIGNAL_MODE": "live"}):
            fs = go_live.feed_status(self.H)
            self.assertTrue(fs["signal_mode_stale"])
            self.assertEqual(fs["signal_mode"], "paper")
            self.assertEqual(fs["signal_mode_env"], "live")
            self.assertIn("signal_mode_stale", dict(go_live.health_faults(self.H, NOW)))

    def test_desk_alerts_survive_dead_scan_loop(self):
        self._feed_src(quote_ts=NOW + 11 * 60)
        done = mock.Mock(); done.done.return_value = True; done.cancelled.return_value = False
        self.H.app.state.scanner_task = done
        go_live.PENDING.clear()
        go_live.tick(self.H, NOW + 11 * 60)
        texts = " ".join(p["body"] for p in go_live.PENDING)
        self.assertIn("scanner has stopped", texts.lower())
        self.assertIn("scanner_task", dict(go_live.health_faults(self.H, NOW + 11 * 60)))

    def test_oanda_quiet_with_kraken_live_is_not_a_price_alert(self):
        from scanner.alerts import Watch
        now = NOW + 11 * 60
        self._feed_src(mode="yahoo", oanda="not connected", kraken="live 16", yahoo="delayed 90", quote_ts=now)
        w = self.H.SCANNER.desk_watch
        got = w.check(now, scanned=True)
        self.assertFalse(any("Live prices have stopped" in x for x in got))
        self.assertIn("yahoo_mode", dict(go_live.health_faults(self.H, now)))


class ScannerControl(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"HAZWAY_KILL_TOKEN": TOKEN, "SCANNER_ENABLED": "0", "HAZWAY_MT5_TOKEN": TOKEN, "SCANNER_LIVE": "0"})
        self.env.start()
        go_live.PENDING.clear()
        self.H = Host()
        from scanner import service as V
        self.H.agents = types.SimpleNamespace(NEWS={})
        self.H.broker_authorized = lambda r: r.cookies.get("ok") == "1"
        self.H.hazway_brand = types.SimpleNamespace(page=lambda h, a: h)
        self.H.HERE = __import__("pathlib").Path(__file__).parent.parent
        self.sc = V.install(self.H)
        go_live.install(self.H)
        self.addCleanup(self.env.stop)
        self.addCleanup(lambda: os.path.exists(self.H.path) and os.remove(self.H.path))

    def test_page_resume_blocked_while_killed(self):
        go_live.kill(self.H, "test", "test")
        c = TestClient(self.H.app)
        c.cookies.set("ok", "1")
        r = c.post("/api/scanner/control", json={"bot": "scanner", "cmd": "resume"}, headers={"x-hazway-request": "1"})
        self.assertFalse(r.json()["ok"])
        self.assertIn("Kill switch", r.json()["message"])
        self.assertTrue(go_live.blocked(self.H))
        self.assertEqual(os.environ["SCANNER_LIVE"], "0")


if __name__ == "__main__":
    unittest.main()
