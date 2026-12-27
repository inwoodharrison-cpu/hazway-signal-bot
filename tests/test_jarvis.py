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
        self.assertEqual(J.parse("take me to the strategy page")["go"], "lab")
        self.assertEqual(J.parse("strategies")["go"], "lab")
        self.assertEqual(J.parse("open strategy")["go"], "lab")
        self.assertEqual(J.parse("open news")["do"], "news")
        self.assertEqual(J.parse("open trades")["do"], "trades")
        self.assertEqual(J.parse("open auto")["go"], "auto")
        self.assertEqual(J.parse("open markets")["go"], "markets")
        self.assertEqual(J.parse("open settings")["go"], "settings")
        self.assertEqual(J.parse("open brain")["go"], "live")
        self.assertEqual(J.parse("open bots")["go"], "bots")
        self.assertEqual(J.parse("open ideas")["go"], "auto")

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
        self.assertEqual(J.parse("open gold")["sym"], "XAUUSD")
        self.assertEqual(J.parse("open bitcoin")["sym"], "BTCUSD")
        self.assertEqual(J.parse("open euro")["sym"], "EURUSD")
        self.assertEqual(J.parse("5 minute")["do"], "timeframe")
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
        self.assertIn("MT5 demo", say); self.assertIn("+120.50", say); self.assertIn("XAUUSD", say); self.assertNotIn("paper trade", say)
        paper = J.snapshot({"mt5": None, "paper_open": [{}, {}], "paper_closed": [{}], "today_r": -0.4}, {"do": "trades"})
        self.assertIn("paper trade", paper); self.assertIn("2 paper trades", paper)

    def test_news_and_status_summaries(self):
        news = J.snapshot({"news": {"ok": True, "next": {"title": "CPI", "in_min": 25}}}, {"do": "news", "high": True})
        self.assertIn("CPI", news); self.assertIn("High-impact", news)
        st = J.snapshot({"paused": False, "auto": True, "count": {"scored": 120, "live": 80}, "mt5": {"live": True}}, {"do": "status"})
        self.assertIn("Auto is on", st); self.assertIn("MT5 connected", st)


class Speech(unittest.TestCase):
    def setUp(self):
        J.cache_clear()
        for k in ("ELEVENLABS_API_KEY", "OPENAI_API_KEY", "ELEVENLABS_VOICE_ID"):
            os.environ.pop(k, None)

    def test_provider_selection_prefers_optional_keys_then_edge(self):
        self.assertEqual(J.tts_provider(), "edge")
        self.assertEqual(J.tts_voice(), "en-GB-RyanNeural")
        os.environ["OPENAI_API_KEY"] = "sk-test"
        self.assertEqual(J.tts_provider(), "openai")
        self.assertEqual(J.tts_voice(), "onyx")
        os.environ["ELEVENLABS_API_KEY"] = "el-test"
        self.assertEqual(J.tts_provider(), "elevenlabs")
        self.assertEqual(J.tts_voice(), "onwK4e9ZLuTAKqWW03F9")

    def test_cache_returns_the_same_mp3_without_calling_the_provider_twice(self):
        calls = []
        async def fake(text, voice):
            calls.append((text, voice)); return b"ID3fake"
        import asyncio
        real = J._edge
        J._edge = fake
        try:
            a = asyncio.run(J.speak_mp3("Welcome, Haz. Listening."))
            b = asyncio.run(J.speak_mp3("Welcome, Haz. Listening."))
        finally:
            J._edge = real
        self.assertEqual(a, b"ID3fake"); self.assertEqual(b, a); self.assertEqual(len(calls), 1)
        self.assertEqual(J.cache_get("Welcome, Haz. Listening."), b"ID3fake")

    def test_tts_endpoint_serves_cached_audio_and_falls_back_cleanly(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from scanner import service as V
        import types, pathlib, tempfile, sqlite3
        # Use the real scanner app wiring with a stubbed speaker.
        async def fake(text, voice=None):
            if text == "fail": raise RuntimeError("offline")
            return b"ID3cached"
        real = J.speak_mp3
        J.speak_mp3 = fake
        try:
            f = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
            def db():
                c = sqlite3.connect(f); c.row_factory = sqlite3.Row; return c
            with db() as con:
                con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            S = types.SimpleNamespace(app=FastAPI(), db=db, agents=types.SimpleNamespace(NEWS={}), TG_TOKEN="", TG_CHAT="", TG_API="http://x",
                                      tg_send=lambda *a, **k: 1, HERE=pathlib.Path(__file__).resolve().parent.parent,
                                      broker_authorized=lambda r: False, hazway_brand=types.SimpleNamespace(page=lambda h, a: h))
            os.environ["SCANNER_ENABLED"] = "0"
            V.install(S)
            c = TestClient(S.app)
            h = {"x-hazway-request": "1"}
            r = c.post("/api/scanner/jarvis/tts", json={"text": "Welcome, Haz. Listening."}, headers=h)
            self.assertEqual(r.status_code, 200); self.assertEqual(r.content, b"ID3cached"); self.assertIn("audio/mpeg", r.headers.get("content-type", ""))
            bad = c.post("/api/scanner/jarvis/tts", json={"text": "fail"}, headers=h)
            self.assertEqual(bad.status_code, 503)
            self.assertEqual(c.post("/api/scanner/jarvis/tts", json={"text": "hi"}).status_code, 403)
        finally:
            J.speak_mp3 = real


if __name__ == "__main__":
    unittest.main()
