"""Regression coverage for the actual paper insert boundary, not an MT5 session."""
import datetime as dt
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

from scanner import book as B

NOW = dt.datetime(2026, 12, 30, 12, tzinfo=ZoneInfo("Europe/London")).timestamp()


class PaperEntryGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "paper.db"
        self.db = lambda: sqlite3.connect(path, timeout=10)
        B.init(self.db)
        with self.db() as c:
            c.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            c.execute("CREATE TABLE signals(symbol TEXT,status TEXT)")
        self.card = {"sym": "XAUUSD", "side": "BUY", "strength": 80, "origin": "gold", "source": "oanda", "spread": .2,
                     "plan": {"tag": "RETEST", "entry": 4000, "stop": 3993, "target": 4014, "rr": 2, "level": 4000}}

    def setting(self, key, value):
        with self.db() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, value))

    def row(self, r, at, status="STOP"):
        with self.db() as c:
            c.execute("INSERT INTO scanner_paper(sym,side,setup,status,closed,r,live_r) VALUES('XAUUSD','BUY','old',?,?,?,?)", (status, at, r, r))

    def test_kill_and_weekly_latch_prevent_insertion(self):
        for state in ({"killed": True}, {"weekly_until": NOW+60}):
            self.setting("go_live", json.dumps(state))
            self.assertFalse(B.open_paper(self.db, self.card, NOW))
        self.assertEqual(B.rows(self.db, "SELECT * FROM scanner_paper"), [])

    def test_paper_daily_loss_blocks_actual_insert(self):
        self.row(-3, NOW-60)
        self.assertFalse(B.open_paper(self.db, self.card, NOW))

    def test_paper_weekly_loss_blocks_even_when_today_clear(self):
        self.row(-6, NOW-86400)
        self.assertFalse(B.open_paper(self.db, self.card, NOW))

    def test_signals_and_scanner_share_one_gold_slot(self):
        with self.db() as c:
            c.execute("INSERT INTO signals VALUES('XAUUSD','TP1')")
        self.assertFalse(B.open_paper(self.db, self.card, NOW))
        with self.db() as c:
            c.execute("UPDATE signals SET status='TP2'")
        self.assertTrue(B.open_paper(self.db, self.card, NOW))
        with self.db() as c:
            self.assertEqual(B.paper_entry_block(c, "XAUUSD", NOW), "a gold trade is already open")

    def test_concurrent_different_strategies_cannot_double_gold(self):
        second = {**self.card, "side": "SELL", "plan": {**self.card["plan"], "tag": "OTHER"}}
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda c: B.open_paper(self.db, c, NOW), [self.card, second]))
        self.assertEqual(sum(outcomes), 1)

    def test_pause_gold_mode_and_wrong_provider(self):
        self.setting("scanner_paused", "1")
        self.assertFalse(B.open_paper(self.db, self.card, NOW))
        self.setting("scanner_paused", "0")
        self.setting("scanner_gold_mode", "1")
        self.assertFalse(B.open_paper(self.db, {**self.card, "sym": "EURUSD"}, NOW))
        self.assertFalse(B.open_paper(self.db, {**self.card, "source": "kraken"}, NOW))
        self.assertTrue(B.open_paper(self.db, self.card, NOW))


    def test_mixed_book_cap_survives_reconnect(self):
        with self.db() as c:
            c.execute("INSERT INTO signals VALUES('GOLD','TP1')")
        cards = [dict(self.card, sym=s) for s in ("EURUSD", "GBPUSD")]
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(lambda c: B.open_paper(self.db, c, NOW), cards)), 1)
        B.init(self.db)
        self.assertFalse(B.open_paper(self.db, dict(self.card, sym="USDJPY"), NOW+1))

    def test_stop_required_on_loss_side(self):
        for side, stop in [("BUY", None), ("BUY", float("nan")), ("BUY", 0),
                           ("BUY", 4000), ("BUY", 4001), ("SELL", 3999), ("SELL", float("inf"))]:
            card = dict(self.card, side=side, plan=dict(self.card["plan"], stop=stop))
            self.assertFalse(B.open_paper(self.db, card, NOW))
        self.assertTrue(B.open_paper(self.db, self.card, NOW))

    def test_no_stacking_across_setups(self):
        card = dict(self.card, sym="EURUSD")
        self.assertTrue(B.open_paper(self.db, card, NOW))
        card["plan"]["tag"] = "other"
        self.assertFalse(B.open_paper(self.db, card, NOW))


if __name__ == "__main__":
    unittest.main()
