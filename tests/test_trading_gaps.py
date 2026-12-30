"""Weekend gap, weekly loss latch, Lab trial pause, news lookback, and MT5 EA 1.28 sanity."""
import datetime as dt
import os
import sys
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import book as B, lab as L, service as V
from tests.test_scanner import Base, NOW
import go_live
import news

UK = ZoneInfo("Europe/London")
EA = Path(__file__).resolve().parent.parent / "mt5" / "Hazway_Bridge_EA.mq5"
FRI_11 = dt.datetime(2026, 12, 25, 11, 0, tzinfo=UK).timestamp()
FRI_12 = dt.datetime(2026, 12, 25, 12, 0, tzinfo=UK).timestamp()
FRI_2030 = dt.datetime(2026, 12, 25, 20, 30, tzinfo=UK).timestamp()
WED = NOW                         # Wed 23 Dec 2026 15:02 UTC


class WeekendGap(Base):
    def test_close_by_caps_fx_gold_indices_at_friday_flatten_and_leaves_crypto(self):
        fx = B.cap_close_by(WED + B.PAPER_MAX_AGE, WED, False, "EURUSD")
        gold = B.cap_close_by(WED + B.PAPER_MAX_AGE, WED, False, "XAUUSD")
        idx = B.cap_close_by(WED + B.PAPER_MAX_AGE, WED, False, "NAS100")
        coin = B.cap_close_by(WED + B.PAPER_MAX_AGE, WED, True, "BTCUSD")
        self.assertEqual(fx, FRI_2030)
        self.assertEqual(gold, FRI_2030)
        self.assertEqual(idx, FRI_2030)
        self.assertAlmostEqual(coin, WED + B.PAPER_MAX_AGE, places=0)
        self.assertEqual(L.capped_hold(5 * 86400, WED, "CRYPTO", True, "BTCUSD"), 5 * 86400)
        self.assertLess(L.capped_hold(5 * 86400, WED, "METALS", False, "XAUUSD"), 5 * 86400)

    def test_friday_midday_blocks_non_crypto_entries_and_crypto_stays_open(self):
        self.assertIsNone(B.weekend_entry_block(FRI_11, False, "EURUSD"))
        self.assertIsNotNone(B.weekend_entry_block(FRI_12, False, "EURUSD"))
        self.assertIsNotNone(B.weekend_entry_block(FRI_12, False, "XAUUSD"))
        self.assertIsNone(B.weekend_entry_block(FRI_12, True, "BTCUSD"))
        self.assertIsNone(B.weekend_entry_block(FRI_12, True, "ETHUSD"))
        blocked = B.risk_block(self.card(), self.ctx(now=FRI_12))
        self.assertIn("Friday 12:00", blocked)
        self.assertIsNone(B.risk_block(self.card(sym="BTCUSD", always_open=True), self.ctx(now=FRI_12)))
        self.assertIsNone(B.risk_block(self.card(), self.ctx(now=FRI_11)))

    def test_queue_and_paper_store_the_capped_close_by(self):
        card = self.card()
        v = B.run_gates(card, self.ctx())
        iid = B.queue(self.db, card, v, WED)
        plan = B.ideas(self.db, "id=?", (iid,))[0]["plan"]
        self.assertEqual(plan["close_by"], FRI_2030)
        paper = {**card, "spread": 0.1, "source": "oanda", "origin": "scanner", "always_open": False}
        paper["plan"] = {**card["plan"], "close_by": WED + B.PAPER_MAX_AGE}
        self.assertTrue(B.open_paper(self.db, paper, WED))
        row = B.rows(self.db, "SELECT close_by FROM scanner_paper")[0]
        self.assertEqual(row["close_by"], FRI_2030)

    def test_service_held_and_recheck_block_friday_afternoon_fx_not_kraken(self):
        crypto = type("M", (), {"always_open": True, "sym": "BTCUSD", "source": "kraken", "quote": {"bid": 1}, "currencies": ("USD",)})()
        fx = type("M", (), {"always_open": False, "sym": "EURUSD", "source": "oanda", "quote": {"bid": 1}, "currencies": ("EUR", "USD")})()
        self.assertIsNone(B.weekend_entry_block(FRI_12, crypto.always_open, crypto.sym))
        self.assertTrue(V.session_allows(crypto, FRI_12))
        self.assertFalse(V.session_allows(fx, FRI_12) and not B.weekend_entry_block(FRI_12, fx.always_open, fx.sym))


class WeeklyStop(Base):
    def tearDown(self):
        os.environ.pop("WEEKLY_LOSS_LIMIT_PCT", None)
        super().tearDown()

    def test_weekly_five_percent_blocks_alongside_daily(self):
        self.assertEqual(B.rules()["weekly_stop_pct"], 5)
        os.environ["WEEKLY_LOSS_LIMIT_PCT"] = "9"
        self.assertEqual(B.rules()["weekly_stop_pct"], 5)
        os.environ["WEEKLY_LOSS_LIMIT_PCT"] = "3"
        self.assertEqual(B.rules()["weekly_stop_pct"], 3)
        os.environ.pop("WEEKLY_LOSS_LIMIT_PCT")
        why = B.risk_block(self.card(), self.ctx(bridge=self.bridge(equity=949, week_start=1000, day_start=960)))
        self.assertEqual(why, "weekly stop reached")
        self.assertEqual(B.risk_block(self.card(), self.ctx(bridge=self.bridge(equity=979, day_start=1000))), "daily stop reached")
        self.assertEqual(B.risk_block(self.card(), self.ctx(weekly_latched=True)), "weekly stop reached")
        self.assertIsNone(B.risk_block(self.card(), self.ctx(bridge=self.bridge(equity=960, week_start=1000, day_start=960))))

    def test_weekly_latch_holds_until_monday_london(self):
        host = mock.Mock()
        host.db = self.db
        host.SCANNER = None
        with self.db() as con:
            con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        wed = WED
        go_live.latch_weekly(host, "MT5 weekly loss -5.2% (limit 5%)", wed)
        self.assertTrue(go_live.weekly_blocked(host, wed))
        sunday = dt.datetime(2026, 12, 27, 23, 0, tzinfo=UK).timestamp()
        monday = dt.datetime(2026, 12, 28, 0, 0, tzinfo=UK).timestamp()
        self.assertTrue(go_live.weekly_blocked(host, sunday))
        self.assertFalse(go_live.weekly_blocked(host, monday))
        self.assertEqual(B.next_monday(wed), monday)

    def test_paper_weekly_when_mt5_is_away(self):
        week0 = B.week_start(WED)
        with self.db() as con:
            for i in range(6):
                con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,status,closed,r) VALUES(1,?,'BUY','X','STOP',?,?)",
                            (str(i), week0 + 3600, -1.0))
        why = go_live.paper_weekly(self.db, WED, B.rules())
        self.assertIsNotNone(why)
        self.assertIn("paper weekly loss", why)


class LabTrialPause(Base):
    def _paper(self, setup, rs):
        with self.db() as con:
            for i, r in enumerate(rs):
                con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,score,entry,stop,target,rr,level,spread,source,origin,close_by,last_bar,status,r,closed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (NOW - 1000 + i, "EURUSD", "BUY", setup, 80, 100, 98, 106, 3, 99, 0.1, "oanda", "lab", NOW, i, "TARGET" if r > 0 else "STOP", r, NOW - 500 + i))

    def test_lab_trial_pauses_demo_auto_after_ten_non_positive_trades(self):
        tag = "Breakout 20 · H1 · swing"
        card = self.card(origin="lab", strategy_ok=True, passed=False, plan={**self.PLAN, "tag": tag})
        fresh = B.run_gates(card, self.ctx(auto=True, bridge=self.bridge()))
        self.assertTrue(fresh["pass"])
        self._paper(tag, [-0.2] * 9)
        nine = B.run_gates(card, self.ctx(auto=True, bridge=self.bridge(), edge=B.rolling_edges(self.db, NOW)))
        self.assertTrue(nine["pass"])
        with self.db() as con:
            con.execute("DELETE FROM scanner_paper")
        self._paper(tag, [-0.2] * 10)
        edge = B.rolling_edges(self.db, NOW)
        paused = B.run_gates(card, self.ctx(auto=True, bridge=self.bridge(), edge=edge))
        self.assertEqual((paused["gate"], paused["pass"]), (4, False))
        self.assertIn("Lab trial paused", paused["why"])
        self.assertIn("10 trades", paused["why"])
        self._paper("Fair value gap 100 · H1 · quick", [0.3] * 10)
        ok = B.run_gates(self.card(origin="lab", strategy_ok=True, passed=False, plan={**self.PLAN, "tag": "Fair value gap 100 · H1 · quick"}),
                         self.ctx(auto=True, bridge=self.bridge(), edge=B.rolling_edges(self.db, NOW)))
        self.assertTrue(ok["pass"])
        self.assertEqual(os.getenv("SCANNER_LIVE", "0"), "0")
        self.assertEqual(os.getenv("SCANNER_AUTO_LIVE", "0"), "0")


class NewsLookback(unittest.TestCase):
    def test_city_calendar_keeps_the_last_sixty_minutes(self):
        now = dt.datetime(2026, 12, 23, 15, 2, tzinfo=dt.timezone.utc)
        cal = [
            {"title": "Old CPI", "country": "USD", "impact": "High", "time": (now - dt.timedelta(minutes=90)).isoformat(timespec="minutes"), "forecast": "", "previous": "", "actual": "3.1"},
            {"title": "Just released NFP", "country": "USD", "impact": "High", "time": (now - dt.timedelta(minutes=10)).isoformat(timespec="minutes"), "forecast": "", "previous": "", "actual": "200"},
            {"title": "ECB rate", "country": "EUR", "impact": "High", "time": (now - dt.timedelta(minutes=8)).isoformat(timespec="minutes"), "forecast": "", "previous": "", "actual": ""},
            {"title": "Later GDP", "country": "USD", "impact": "High", "time": (now + dt.timedelta(minutes=40)).isoformat(timespec="minutes"), "forecast": "", "previous": "", "actual": ""},
        ]
        got = news.city_calendar_events(cal, now)
        titles = [e["title"] for e in got]
        self.assertNotIn("Old CPI", titles)
        self.assertIn("Just released NFP", titles)
        self.assertIn("ECB rate", titles)
        self.assertIn("Later GDP", titles)

    def test_news_guard_sees_post_release_after_restart_when_calendar_keeps_lookback(self):
        iso = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()
        g = V.NewsGuard()
        released = NOW - 8 * 60
        n = {"calendar_valid": True, "calendar_at": iso(NOW),
             "city_calendar": [{"time": iso(released), "title": "NFP", "country": "USD", "impact": "High"},
                               {"time": iso(released), "title": "ECB", "country": "EUR", "impact": "High"}]}
        g.update(n, NOW)
        self.assertIn("NFP", g.block(("USD",), NOW))
        self.assertIn("ECB", g.block(("EUR",), NOW))
        fresh = V.NewsGuard()
        fresh.update(n, NOW)
        self.assertIn("NFP", fresh.block(("USD",), NOW))
        self.assertIn("ECB", fresh.block(("EUR",), NOW))
        self.assertIsNone(fresh.block(("USD",), NOW + 8 * 60))


class BridgeEA(unittest.TestCase):
    def test_ea_128_weekend_weekly_breakeven_trail_and_real_account_lock(self):
        src = EA.read_text()
        self.assertRegex(src, r'#property version\s+"1.28"')
        self.assertRegex(src, r"InpAllowRealAccount\s*=\s*false")
        self.assertRegex(src, r"InpDailyStopPct\s*=\s*2\.0")
        self.assertRegex(src, r"InpWeeklyStopPct\s*=\s*5\.0")
        self.assertIn("InpFridayFlatten", src)
        self.assertIn("InpFridayFlattenHour", src)
        self.assertIn("InpFridayNoEntryHour", src)
        self.assertIn("InpBreakevenR", src)
        self.assertIn("InpTrailAfterR", src)
        self.assertIn("InpTrailStepR", src)
        self.assertIn("WeekStart()", src)
        self.assertIn("WeeklyStop", src)
        self.assertIn("FridayFlattenNow", src)
        self.assertIn("FridayNoEntry", src)
        self.assertIn("CryptoSym", src)
        self.assertIn("SYMBOL_TRADE_STOPS_LEVEL", src)
        self.assertIn("HZR_", src)
        self.assertIn("week_stop_latched", src)
        self.assertIn("ProtectModify", src)
        self.assertNotIn("SCANNER_LIVE=1", src)

    def test_bridge_disabled_real_account_is_reporting_only(self):
        src = EA.read_text()
        self.assertIn("return IsDemo() || InpAllowRealAccount;", src)
        self.assertIn('if(!AccountActionsAllowed() || (!IsDemo() && f[9] != "0"))', src)
        for signature, guard in (
            ("void ManageOpen()", "if(!AccountActionsAllowed() ||"),
            ("bool ProtectModify(", "if(!AccountActionsAllowed()) return false;"),
            ("void Follow(", "if(!AccountActionsAllowed()) return;"),
            ("bool SendCommand(", "if(!AccountActionsAllowed()) return false;"),
            ("void RunCommand(", "if(!AccountActionsAllowed()) return;"),
            ("void PauseAtStop(", "if(!AccountActionsAllowed()) return;"),
        ):
            with self.subTest(function=signature):
                first = src.split(signature, 1)[1].split("{", 1)[1].strip()
                if signature == "void ManageOpen()":
                    first = first.split(";", 1)[1].strip()  # local static quiet timer only
                self.assertTrue(first.startswith(guard), first[:150])
        self.assertIn("if(AccountActionsAllowed() && DailyStop(start) && InpPauseBotsAtStop)", src)
        self.assertIn("if(AccountActionsAllowed()) WeeklyStop(week);", src)
        self.assertIn('if(Online()) Sync(start, week);', src)
        self.assertIn('REPORTING ONLY', src)

    def test_bridge_raw_broker_mutations_have_account_guards(self):
        src = EA.read_text()
        self.assertEqual(src.count("trade.PositionClose("), 1)
        self.assertEqual(src.count("trade.PositionModify("), 1)
        self.assertIn("return AccountActionsAllowed() && trade.PositionClose(ticket);", src)
        self.assertIn("return AccountActionsAllowed() && trade.PositionModify(ticket, sl, tp);", src)
        # Every actual close and stop change is through the guarded wrapper.
        self.assertEqual(src.count("AllowedClose(t)"), 4)
        self.assertEqual(src.count("AllowedModify(t,"), 1)
        self.assertEqual(src.count("AllowedModify(ticket,"), 1)
        self.assertEqual(src.count("trade.Buy("), 1)
        self.assertEqual(src.count("trade.Sell("), 1)
        send = src.split("int Send(", 1)[1].split("\n}", 1)[0]
        self.assertLess(send.index("if(!AccountActionsAllowed()) return 0;"), send.index("trade.Buy("))
        self.assertLess(send.index("if(!AccountActionsAllowed()) return 0;"), send.index("trade.Sell("))
        self.assertNotIn("trade.OrderDelete(", src)
        self.assertNotIn("trade.OrderModify(", src)


if __name__ == "__main__":
    unittest.main()
