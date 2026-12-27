import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import jarvis as J


class Wake(unittest.TestCase):
    def test_wake_words_and_speech_variants(self):
        for phrase in ("Jarvis", "Hazway", "hey jarvis", "hey hazway", "hasway", "has way", "haz way", "jarvish", "Hey Jarvis"):
            got = J.wake(phrase)
            self.assertTrue(got["hit"], phrase)
            self.assertTrue(got["only"], phrase)
        mixed = J.wake("Jarvis, show me the gold chart on the five minute")
        self.assertTrue(mixed["hit"]); self.assertFalse(mixed["only"])
        self.assertIn("gold chart", mixed["rest"])
        self.assertFalse(J.wake("show me the news")["hit"])


class Intent(unittest.TestCase):
    def test_news_trades_and_navigation(self):
        self.assertEqual(J.parse("Is there any news today?")["do"], "news")
        self.assertEqual(J.parse("Show me the news")["do"], "news")
        self.assertEqual(J.parse("Any high-impact news?")["do"], "news")
        self.assertTrue(J.parse("Any high-impact news?")["high"])
        t = J.parse("Has there been any trades today?")
        self.assertEqual((t["do"], t["go"]), ("trades", "auto"))
        self.assertEqual(J.parse("Show me today's trades")["do"], "trades")
        self.assertEqual(J.parse("What's my P&L?")["do"], "trades")
        self.assertEqual(J.parse("Show me Auto")["go"], "auto")
        self.assertEqual(J.parse("Go to Markets")["go"], "markets")
        self.assertEqual(J.parse("Open Settings")["go"], "settings")
        self.assertEqual(J.parse("Show Brain")["go"], "live")
        self.assertEqual(J.parse("What's the status?")["do"], "status")

    def test_gold_chart_on_the_five_minute(self):
        g = J.parse("Can you show me the gold chart on the five minute?")
        self.assertEqual((g["do"], g["sym"], g["tf"]), ("chart", "XAUUSD", 5))
        b = J.parse("Open Bitcoin 15 minute chart")
        self.assertEqual((b["sym"], b["tf"]), ("BTCUSD", 15))
        e = J.parse("Show EURUSD 1 hour")
        self.assertEqual((e["do"], e["sym"], e["tf"]), ("chart", "EURUSD", 60))
        self.assertEqual(J.parse("Jarvis, show me the gold chart on the five minute")["tf"], 5)
        self.assertEqual(J.parse("nasdaq 4 hour chart")["sym"], "NAS100")
        self.assertEqual(J.parse("oil daily chart")["tf"], 1440)
        self.assertEqual(J.chart_tf("BTCUSD", 5)[0], 15)          # scanner charts start at 15 minutes
        self.assertEqual(J.chart_tf("XAUUSD", 5)[0], 5)

    def test_voice_cannot_enable_live_trading_or_place_orders(self):
        for q in ("go live", "enable live trading", "turn on real money", "set SCANNER_LIVE", "buy gold"):
            self.assertEqual(J.parse(q)["do"], "block", q)
        self.assertEqual(J.parse("kill switch")["do"], "kill")
        self.assertEqual(J.parse("pause trading")["do"], "pause")


class LiveSummary(unittest.TestCase):
    def test_trades_prefer_mt5_pnl_when_connected(self):
        mt5 = {"demo": True, "currency": "GBP", "equity": 10120.5, "day_start": 10000, "positions": [{"sym": "XAUUSD", "side": "BUY", "profit": 40}], "closed": [], "bots": {"gold": {"pnl_today": 12.5}}}
        say = J.snapshot({"mt5": mt5, "paper_open": [{"s": "EURUSD"}], "today_r": 1.2}, {"do": "trades"})
        self.assertIn("MT5 demo", say); self.assertIn("+120.50", say); self.assertIn("XAUUSD", say); self.assertNotIn("paper book", say)
        paper = J.snapshot({"mt5": None, "paper_open": [{}, {}], "paper_closed": [{}], "today_r": -0.4}, {"do": "trades"})
        self.assertIn("paper book", paper); self.assertIn("2 paper trades", paper)

    def test_news_and_status_summaries(self):
        news = J.snapshot({"news": {"ok": True, "next": {"title": "CPI", "in_min": 25}}}, {"do": "news", "high": True})
        self.assertIn("CPI", news); self.assertIn("high-impact", news)
        st = J.snapshot({"paused": False, "auto": True, "count": {"scored": 120, "live": 80}, "mt5": {"live": True}}, {"do": "status"})
        self.assertIn("Auto is on", st); self.assertIn("MT5 connected", st)


if __name__ == "__main__":
    unittest.main()
