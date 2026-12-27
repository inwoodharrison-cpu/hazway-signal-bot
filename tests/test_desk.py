import os, sqlite3, sys, tempfile, time, types, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import book as B, desk


class Desk(unittest.TestCase):
    def setUp(self):
        self.f = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        def db():
            c = sqlite3.connect(self.f); c.row_factory = sqlite3.Row; return c
        self.db = db
        with self.db() as con:
            con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
        B.init(self.db); desk.init(self.db)

    def tearDown(self):
        try: os.unlink(self.f)
        except OSError: pass

    def test_confidence_stays_blank_until_thirty_closed_paper_trades(self):
        now = time.time()
        with self.db() as con:
            for i in range(10):
                con.execute("INSERT INTO scanner_paper(sym,side,setup,status,r,opened,closed) VALUES(?,?,?,?,?,?,?)",
                            ("XAUUSD", "BUY", "pullback", "TARGET", 1.0 if i < 6 else -1.0, now - 100, now - 10))
        blank = desk.confidence(self.db, "pullback", now)
        self.assertFalse(blank["ready"]); self.assertIsNone(blank["pct"]); self.assertEqual(blank["n"], 10)
        with self.db() as con:
            for i in range(20):
                con.execute("INSERT INTO scanner_paper(sym,side,setup,status,r,opened,closed) VALUES(?,?,?,?,?,?,?)",
                            ("XAUUSD", "BUY", "pullback", "STOP", -1.0 if i < 10 else 1.0, now - 100, now - 5))
        ready = desk.confidence(self.db, "pullback", now)
        self.assertTrue(ready["ready"]); self.assertEqual(ready["n"], 30); self.assertEqual(ready["pct"], 53.3)
        self.assertIn("not a forecast", ready["note"])

    def test_command_cannot_approve_a_trade(self):
        self.assertIsNone(desk.command("approve gold"))
        self.assertIsNone(desk.command("yes take the gold trade"))
        self.assertEqual(desk.command("pause the bot")["do"], "pause")
        self.assertEqual(desk.command("show risk")["go"], "auto")

    def test_styles_switch_without_redeploy(self):
        ok, msg = desk.set_style(self.db, "lab", False)
        self.assertTrue(ok); self.assertFalse(desk.styles(self.db)["lab"])
        desk.set_style(self.db, "lab", True)
        self.assertTrue(desk.styles(self.db)["lab"])
        self.assertTrue(any(r["action"] == "style" for r in desk.recent(self.db)))

    def test_whale_parser_keeps_only_large_public_outputs(self):
        payload = {"txs": [{"hash": "abc", "out": [{"addr": "1big", "value": 60 * 10**8}, {"addr": "1small", "value": 2 * 10**8}]}]}
        moves = desk.whales_from_unconfirmed(payload)
        self.assertEqual(len(moves), 1); self.assertEqual(moves[0]["addr"], "1big"); self.assertEqual(moves[0]["btc"], 60)

    def test_regime_and_higher_frames(self):
        self.assertEqual(desk.regime({"parts": {"trend": 0.5}}, [0, 0.2, 0.1, 0.3, 0.2])["label"], "trending")
        self.assertEqual(desk.regime({"parts": {"trend": 0.1}}, [0, 3, -1, 2, 0])["label"], "volatile")
        self.assertTrue(desk.mtf_check("BUY", {"240": 62, "1440": 58})["agree"])
        self.assertFalse(desk.mtf_check("BUY", {"240": 62, "1440": 40})["agree"])

    def test_sandbox_never_unlocks_real_money_for_unproven(self):
        lab = {"strategies": [{"id": "a", "name": "A", "proven": False, "paper": {"n": 4}}]}
        got = desk.sandbox(lab, {}, 30, True)
        self.assertTrue(got["strategies"][0]["sandbox"]); self.assertFalse(got["strategies"][0]["real_money"])

    def test_feed_status_counts_stream_poll_stale_and_yahoo(self):
        now = 1_000_000.0
        M = lambda s, source="oanda", **q: types.SimpleNamespace(sym=s, source=source, quote=q or None)
        ms = {
            "XAUUSD": M("XAUUSD", streaming=True, received_at=now - 1, ts=now - 2, tradeable=True, bid=1, ask=1.1, mid=1.05),
            "EURUSD": M("EURUSD", streaming=False, ts=now - 1, tradeable=True, bid=1, ask=1.1, mid=1.05),
            "GBPUSD": M("GBPUSD", ts=now - 1, tradeable=True, bid=1, ask=1.1, mid=1.05),
            "USDJPY": M("USDJPY", ts=now - 400, tradeable=True, bid=1, ask=1.1, mid=1.05),
            "AUDUSD": M("AUDUSD", "yahoo", ts=now, tradeable=False, bid=None, ask=None, mid=1),
            "NZDUSD": M("NZDUSD"),
            "USDCAD": M("USDCAD", ts=now - 90000, tradeable=False, bid=1, ask=1.1, mid=1.05),
        }
        got = desk.feed_status(ms, now, now - 12, "oanda")
        self.assertEqual(got["stream"], 1)
        self.assertEqual(got["poll"], 2)
        self.assertEqual(got["stale"], 1)
        self.assertEqual(got["delayed"], 1)
        self.assertEqual(got["missing"], 1)
        self.assertFalse(got["yahoo"])
        self.assertEqual(got["scan_age_s"], 12)
        self.assertEqual(got["shut"], 1)                          # shut for the weekend is not a stale feed
        self.assertEqual(desk.feed_kind(ms["XAUUSD"], now), "stream")
        self.assertEqual(desk.feed_kind(ms["EURUSD"], now), "poll")
        takeover = desk.feed_status(ms, now, now - 400, "yahoo")
        self.assertTrue(takeover["yahoo"])
        stale_stream = M("XAUUSD", streaming=True, received_at=now - 40, ts=now - 40, tradeable=True, bid=1, ask=1.1, mid=1.05)
        self.assertEqual(desk.feed_kind(stale_stream, now), "stale")

    def test_memory_keeps_last_turns_only(self):
        past = [{"role": "user", "text": "q" + str(i)} for i in range(12)]
        saved = desk.memory_set(self.db, past)
        self.assertEqual(len(saved), 8); self.assertEqual(desk.memory_get(self.db)[0]["text"], "q4")
