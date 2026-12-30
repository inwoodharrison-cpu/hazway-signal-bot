"""Live trade formatting, progress track and the colour of the top-bar balance."""
import os, sqlite3, tempfile, time, types, unittest
from pathlib import Path

from scanner import book as B
from scanner import live as LV

ROOT = Path(__file__).resolve().parents[1]
NOW = 1798038120.0


class Format(unittest.TestCase):
    def test_r_progress_and_balance_tone(self):
        self.assertAlmostEqual(LV.r_multiple("BUY", 100, 98, 101.3), 0.65)
        self.assertAlmostEqual(LV.r_multiple("SELL", 100, 102, 98.7), 0.65)
        self.assertIsNone(LV.r_multiple("BUY", 100, 100, 101))
        t = LV.progress("BUY", 100, 98, 106, 101.3)
        self.assertLess(t["marks"]["sl"], t["marks"]["entry"])
        self.assertLess(t["marks"]["entry"], t["marks"]["now"])
        self.assertLess(t["marks"]["now"], t["marks"]["tp"])
        self.assertEqual(t["mood"], "up")
        short = LV.progress("SELL", 100, 102, 94, 99.2, be=100)
        self.assertIn("be", short["marks"])
        self.assertEqual(LV.mood(0.02), "flat")
        self.assertEqual(LV.mood(-0.4), "dn")
        self.assertEqual(LV.balance_tone(12.4), "up")
        self.assertEqual(LV.balance_tone(-3.1), "dn")
        self.assertEqual(LV.balance_tone(0.0), "flat")
        self.assertEqual(LV.tick_dir(100, 101), "up")
        self.assertEqual(LV.tick_dir(100, 99), "dn")
        self.assertEqual(LV.fmt_duration(258), "04m 18s")
        self.assertEqual(LV.fmt_duration(4472), "01:14:32")
        self.assertEqual(LV.fmt_r(0.65), "+0.65R")
        self.assertEqual(LV.pip_size("EURUSD", 5), 0.0001)
        self.assertEqual(LV.pip_size("USDJPY", 3), 0.01)
        self.assertEqual(LV.pip_size("XAUUSD", 3), 0.1)
        self.assertEqual(LV._tf_name({"15": 51, "60": 80, "240": 50, "1440": 49}), "H1")
        self.assertEqual(LV._tf_name(15), "M15")

    def test_page_and_live_script_are_wired(self):
        page = (ROOT / "scanner.html").read_text()
        js = (ROOT / "static/live.js").read_text()
        self.assertIn("/scanner-file/live.js", page)
        self.assertIn('id="liveDesk"', page)
        self.assertIn("liveDeskAuto", page)
        self.assertIn("/api/scanner/live", js)
        self.assertIn("Open chart", js)
        self.assertIn("prefers-reduced-motion", page)
        self.assertNotIn("SCANNER_LIVE=1", page)
        self.assertEqual(os.getenv("SCANNER_LIVE", "0"), "0")
        self.assertIn("InpAllowRealAccount  = false", (ROOT / "mt5/Hazway_Bridge_EA.mq5").read_text())


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.f = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        def db():
            c = sqlite3.connect(self.f); c.row_factory = sqlite3.Row; return c
        self.db = db; B.init(db)
        for k in list(os.environ):
            if k.startswith("SCANNER_"): os.environ.pop(k)

    def tearDown(self):
        os.unlink(self.f)

    def scanner(self, quote=101.3):
        m = types.SimpleNamespace(quote={"bid": quote, "ask": quote + 0.02, "mid": quote + 0.01, "ts": NOW, "tradeable": True}, bars={15: [(NOW - 900, 100, 101, 99.5, 100.4, 1), (NOW, 100.4, 101.5, 100.2, quote, 1)]}, source="oanda", digits=5)
        sc = types.SimpleNamespace(S=types.SimpleNamespace(db=self.db), src=types.SimpleNamespace(markets={"EURUSD": m}), state={"score": {"EURUSD": {"tf": {"15": 62.0, "60": 71.0, "240": 55.0, "1440": 51.0}}}}, bridge=None, pos_seen={})
        sc.digits = lambda s: 5
        sc.live_bridge = lambda now: sc.bridge if sc.bridge and now - sc.bridge["at"] <= B.BRIDGE_FRESH else None
        return sc

    def test_paper_trade_snapshot_has_live_price_and_cash(self):
        B.open_paper(self.db, {"sym": "EURUSD", "side": "BUY", "strength": 80, "origin": "scanner", "source": "oanda", "spread": 0.02,
                               "plan": {"tag": "PULLBACK", "entry": 100.0, "stop": 98.0, "target": 106.0, "rr": 3.0, "level": 99.0}}, NOW)
        with self.db() as con:
            con.execute("UPDATE scanner_paper SET live_r=? WHERE status='OPEN'", (0.65,))
        snap = LV.snapshot(self.scanner(101.3), True, NOW)
        self.assertEqual(snap["n"], 1)
        t = snap["trades"][0]
        self.assertEqual((t["src"], t["sym"], t["side"], t["tf"]), ("PAPER", "EURUSD", "BUY", "H1"))
        self.assertAlmostEqual(t["now"], 101.3)
        self.assertAlmostEqual(t["r"], 0.65)
        self.assertGreater(len(t["path"]), 1)
        self.assertEqual(snap["account"]["tag"], "paper")
        self.assertEqual(snap["account"]["tone"], "up")

    def test_mt5_positions_are_private_and_skip_the_matching_paper_row(self):
        B.open_paper(self.db, {"sym": "EURUSD", "side": "BUY", "strength": 80, "origin": "scanner", "source": "oanda", "spread": 0.02,
                               "plan": {"tag": "PULLBACK", "entry": 100.0, "stop": 98.0, "target": 106.0, "rr": 3.0, "level": 99.0}}, NOW)
        sc = self.scanner(101.3)
        sc.bridge = {"at": NOW, "demo": True, "currency": "GBP", "balance": 1000, "equity": 1012.5, "day_start": 1000,
                     "positions": [{"ticket": "77", "sym": "EURUSD", "side": "BUY", "magic": 20270202, "comment": "HZS1", "lots": 0.1, "open": 100.0, "sl": 98.0, "tp": 106.0, "profit": 12.5}],
                     "symbols": {"EURUSD": {"bid": 101.3, "ask": 101.32}}}
        public = LV.snapshot(sc, False, NOW)
        self.assertEqual(public["trades"][0]["src"], "PAPER")
        for role in ("public", "collab"):
            view = LV.snapshot(sc, False, NOW, role)
            self.assertTrue(view["prices_private"])
            self.assertEqual(view["n"], 1)
            for field in ("entry", "sl", "tp", "tp2", "be", "now", "path"):
                self.assertNotIn(field, view["trades"][0])
        owned = LV.snapshot(sc, True, NOW, "owner")
        self.assertEqual(owned["n"], 1)
        self.assertEqual(owned["trades"][0]["src"], "AUTO")
        self.assertEqual(owned["account"]["tone"], "up")
        self.assertAlmostEqual(owned["account"]["bal"], 1012.5)
        self.assertAlmostEqual(owned["trades"][0]["cash"], 12.5)


class LiveApi(unittest.TestCase):
    def test_live_route_is_on_the_scanner(self):
        text = (ROOT / "scanner/service.py").read_text()
        self.assertIn('@app.get("/api/scanner/live")', text)
        self.assertIn("LV.snapshot", text)
        self.assertIn('"live.js"', text)


if __name__ == "__main__":
    unittest.main()
