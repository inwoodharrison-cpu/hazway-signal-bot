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
        self.assertEqual(J.parse("Is there any news today?")["do"], "ask")
        self.assertEqual(J.parse("Show me the news")["do"], "news")
        self.assertEqual(J.parse("Any high-impact news?")["do"], "ask")
        t = J.parse("Has there been any trades today?")
        self.assertEqual(t["do"], "ask")
        self.assertEqual(J.parse("Show me today's trades")["do"], "trades")
        self.assertEqual(J.parse("What's my P&L?")["do"], "ask")
        self.assertEqual(J.parse("draw the support levels")["mode"], "support")
        self.assertEqual(J.parse("clear drawings")["mode"], "clear")
        self.assertEqual(J.parse("Show me Auto")["go"], "auto")
        self.assertEqual(J.parse("Go to Markets")["go"], "markets")
        self.assertEqual(J.parse("Open Settings")["go"], "settings")
        self.assertEqual(J.parse("Show Brain")["go"], "live")
        self.assertEqual(J.parse("What's the status?")["do"], "ask")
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
        self.assertEqual(J.parse("open the city")["do"], "city")
        self.assertEqual(J.parse("take me to Hazway City")["do"], "city")
        self.assertEqual(J.parse("what's going on in the city")["do"], "ask")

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
        self.assertIn("MT5 demo", say); self.assertIn("+£120.50", say); self.assertIn("XAUUSD", say); self.assertNotIn("paper trade", say)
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
        self.assertEqual(J.tts_voice("en-GB-SoniaNeural"), "en-GB-RyanNeural")
        page = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scanner.html"), encoding="utf-8").read()
        js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "jarvis.js"), encoding="utf-8").read()
        self.assertNotIn('id="tkVoice"', page)
        self.assertIn("Sound on", page)
        self.assertIn("decodeAudioData", js)
        self.assertIn("playsInline", js)
        self.assertNotIn("new Audio(url)", js)
        os.environ["OPENAI_API_KEY"] = "sk-test"
        self.assertEqual(J.tts_provider(), "openai")
        self.assertEqual(J.tts_voice(), "onyx")
        self.assertEqual(J.tts_voice("fable"), "onyx")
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


def _bars(closes):
    return [[i * 60, c, c + 1.2, c - 1.2, c] for i, c in enumerate(closes)]


class Brain(unittest.TestCase):
    def test_chart_bias_and_levels(self):
        from scanner import jarvis_brain as B
        import math
        up = _bars([2600 + i * 1.1 + math.sin(i / 3) * 8 for i in range(72)])
        down = _bars([2720 - i * 1.1 + math.sin(i / 3) * 8 for i in range(72)])
        bull, bear = B.analyze_bars(up), B.analyze_bars(down)
        self.assertEqual(bull["bias"], "bullish")
        self.assertEqual(bear["bias"], "bearish")
        self.assertTrue(bull["support"])
        marks = B.level_marks(bull, "both")
        self.assertTrue(any(m["title"].startswith("S") for m in marks))
        self.assertEqual(B.level_marks(bull, "clear"), [])
        self.assertIn("bullish", B.chart_say(bull, "Gold", "5 minute"))

    def test_zero_key_answers_live_questions(self):
        from scanner import jarvis_brain as B
        ctx = {
            "ready": True, "auto": "on", "rules": {"risk_pct": 1.0}, "kill": {"on": False},
            "mt5": {"live": True, "demo": True, "currency": "GBP", "balance": 10000, "equity": 10120, "day_start": 10000,
                    "positions": [{"sym": "XAUUSD", "side": "BUY", "profit": 40}]},
            "paper_open": [], "today_r": 1.2, "news": {"ok": True, "next": {"title": "CPI", "in_min": 25}},
            "checks": {"why": [[2, "spread too wide", 4]], "close": [{"s": "EURUSD", "side": "BUY", "why": "spread too wide"}]},
            "verdicts": [{"s": "EURUSD", "side": "BUY", "pass": False, "why": "spread too wide"}],
            "strategies": [{"name": "Breakout retest 50", "status": "trial", "train_avg": 0.16}],
            "quotes": [{"s": "BTCUSD", "mid": 64000.5, "spread": 12.0, "feed": "kraken", "state": "current"}],
            "feed": {"mode": "oanda"},
            "chart": {"sym": "XAUUSD", "tf": 5, "analysis": B.analyze_bars(_bars([2600 + i * 1.1 + __import__("math").sin(i / 3) * 8 for i in range(72)]))},
        }
        self.assertIn("10120", B.answer_local("what's my P&L today", ctx)["answer"])
        self.assertIn("spread too wide", B.answer_local("why haven't you taken a trade", ctx)["answer"])
        self.assertIn("Breakout retest 50", B.answer_local("what strategies are running", ctx)["answer"])
        self.assertIn("64000", B.answer_local("what's bitcoin at right now", ctx)["answer"])
        self.assertIn("CPI", B.answer_local("is there any news today", ctx)["answer"])
        self.assertIn("MT5 connected", B.answer_local("is MT5 connected", ctx)["answer"])
        self.assertIn("five gates", B.answer_local("how does the auto bot work", ctx)["answer"])
        self.assertIn("bullish", B.answer_local("is it bullish or bearish", ctx)["answer"])
        self.assertIn("Gate 2", B.DOSSIER)
        self.assertIn("1.25", B.DOSSIER)
        world = B.answer_local("what's happening in London", ctx, ["Tube strike hits central London"])
        self.assertIn("London", world["answer"])
        ctx["city"] = {"desk_health": [{"role": "head", "worker": "running", "heartbeat": "ok", "status": "ok"}], "agents": {"head": {"s": "ok"}}, "events": [{"kind": "trade_called", "strategy": "London breakout", "side": "BUY"}], "risk": {"state": "calm", "today_r": 1.4}, "trades": []}
        city = B.answer_local("what's going on in the city", ctx, ["Tube strike hits central London"])
        self.assertIn("Hazway City", city["answer"])
        self.assertNotIn("Tube strike", city["answer"])
        self.assertIn("city_desk.py", B.repo_index()["summary"])
        self.assertIn("city_desk.py", B.answer_local("what does city_desk.py do", ctx)["answer"])
        vague = B.answer_local("tell me something interesting", ctx)["answer"]
        self.assertNotIn("Auto is", vague)
        self.assertIn("couldn't retrieve a verified answer", vague.lower())
        self.assertNotIn("I caught", vague)
        self.assertNotIn("tell me something interesting", vague.lower())
        self.assertIn("MT5 connected", B.answer_local("is MT5 connected", ctx)["answer"])

    def test_ask_endpoint_and_llm_mock(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from scanner import service as V
        from scanner import jarvis_brain as B
        import types, pathlib, tempfile, sqlite3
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
        r = c.post("/api/scanner/jarvis/ask", json={"question": "how does the auto bot work", "active_view": "live"}, headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["answer"])
        self.assertEqual(c.post("/api/scanner/jarvis/ask", json={"question": "hi"}).status_code, 403)

        async def fake_llm(question, ctx, past, headlines):
            self.assertEqual(past[-1]["text"], "gold")
            return {"answer": "Gold is bid because yields slipped.", "action": {"type": "chart", "sym": "XAUUSD"}}
        real = B._llm
        B._llm = fake_llm
        try:
            got = __import__("asyncio").run(B.ask(S.SCANNER, "public", "what's moving gold", past=[{"role": "user", "text": "gold"}]))
            self.assertIn("yields", got["answer"])
        finally:
            B._llm = real

    def test_llm_provider_prefers_free_groq_then_gemini(self):
        from scanner import jarvis_brain as B
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "XAI_API_KEY", "GROK_API_KEY", "OPENAI_API_KEY", "JARVIS_LLM_MODEL"):
            os.environ.pop(k, None)
        self.assertIsNone(B.llm_provider())
        os.environ["OPENAI_API_KEY"] = "sk-test"
        self.assertEqual(B.llm_provider(), "openai")
        os.environ["GEMINI_API_KEY"] = "gem-test"
        self.assertEqual(B.llm_provider(), "gemini")
        os.environ["GROQ_API_KEY"] = "gsk-test"
        self.assertEqual(B.llm_provider(), "groq")
        self.assertEqual(B._llm_model("groq"), "llama-3.3-70b-versatile")
        os.environ["JARVIS_LLM_MODEL"] = "custom-model"
        self.assertEqual(B._llm_model("groq"), "custom-model")
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "JARVIS_LLM_MODEL"):
            os.environ.pop(k, None)

    def test_news_lookup_is_cached_and_safe(self):
        from scanner import jarvis_brain as B
        B._NEWS.clear()
        B._NEWS["London news"] = (__import__("time").time(), ["Cached London headline"])
        got = __import__("asyncio").run(B.lookup_news("London news"))
        self.assertEqual(got, ["Cached London headline"])
        self.assertEqual(B._rss_titles("<rss><channel><item><title>Hello - BBC</title></item></channel></rss>"), ["Hello"])


if __name__ == "__main__":
    unittest.main()
