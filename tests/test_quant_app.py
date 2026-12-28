import unittest
import os
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import quant_app


class QuantAppTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        quant_app.install(app)
        self.client = TestClient(app)

    def test_page_and_every_script_it_names_are_served(self):
        page = self.client.get("/quant")
        self.assertEqual(page.status_code, 200)
        import re
        for name in re.findall(r'(?:src|href)="([a-z0-9._-]+\.(?:js|css))(?:\?v=[a-z0-9]+)?"', page.text):
            self.assertEqual(self.client.get("/quant/" + name).status_code, 200, name)
        for name in ("lib/sdp-levels.txt", "lib/sdp-v7.txt", "worker.js"):
            self.assertEqual(self.client.get("/quant/" + name).status_code, 200, name)

    def test_document_version_tracks_actual_deployed_commit_and_cache(self):
        with patch.dict(os.environ, {"RAILWAY_GIT_COMMIT_SHA": "abcdef0123456789",
                                     "RAILWAY_GIT_COMMIT_MESSAGE": "Add compact release (#223)"}):
            for route in ("/quant", "/quant/", "/quant/index.html"):
                r = self.client.get(route)
                self.assertEqual(r.headers["X-HazView-Version"], "V1.223")
                self.assertEqual(r.headers["X-HazView-Build"], "abcdef0")
                self.assertIn("no-store", r.headers["cache-control"])
                self.assertIn('data-build="abcdef0" title="Build abcdef0">V1.223</span>', r.text)
                self.assertIn('src="voice.js?v=abcdef0"', r.text)
                self.assertIn('href="tv.css?v=abcdef0"', r.text)
            self.assertEqual(self.client.get("/quant/voice.js?v=abcdef0").status_code, 200)
            with patch.dict(os.environ, {"RAILWAY_GIT_COMMIT_SHA": "123456789abcdef",
                                         "RAILWAY_GIT_COMMIT_MESSAGE": "Direct deployment"}):
                self.assertEqual(self.client.get("/quant").headers["X-HazView-Version"], "V1.1234567")
        with patch.dict(os.environ, {"RAILWAY_GIT_COMMIT_SHA": '<script>', "RAILWAY_GIT_COMMIT_MESSAGE": 'bad (#223)'}):
            self.assertEqual(self.client.get("/quant").headers["X-HazView-Version"], "V1.dev")

    def test_nothing_outside_the_app_folder_is_served(self):
        for name in ("..%2Fserver.py", "%2E%2E/server.py", "lib/..%2F..%2Fserver.py", "quant_app.py"):
            self.assertNotEqual(self.client.get("/quant/" + name).status_code, 200, name)

    def test_signed_out_viewers_get_no_prices(self):
        app = FastAPI()
        quant_app.install(app, lambda request: False)
        client = TestClient(app)
        for url in ("/quant/data/XAUUSD_15.csv", "/quant/live?sym=XAUUSD&res=5", "/quant/ticks?sym=XAUUSD",
                    "/quant/quotes", "/quant/history-index?sym=XAUUSD&res=1", "/quant/history?sym=XAUUSD&res=15&chunk=2012"):
            self.assertEqual(client.get(url).status_code, 401, url)
        page = client.get("/quant", follow_redirects=False)
        self.assertEqual((page.status_code, page.headers["location"]), (303, "/broker-access?next=quant"))

    def test_unknown_market_is_refused_without_inventing_prices(self):
        self.assertEqual(self.client.get("/quant/data/NOPE_15.csv").status_code, 404)

    def test_failed_feed_gives_an_error_not_made_up_candles(self):
        with patch.object(quant_app, "_load", side_effect=RuntimeError("down")):
            quant_app.CACHE.clear()
            reply = self.client.get("/quant/data/XAUUSD_15.csv")
        self.assertGreaterEqual(reply.status_code, 400)

    def test_history_goes_back_to_2003_for_gold_and_refuses_unknown_blocks(self):
        chunks = self.client.get("/quant/history-index?sym=XAUUSD&res=1").json()["chunks"]
        self.assertEqual(chunks[0], "2003-01")
        self.assertEqual(self.client.get("/quant/history?sym=XAUUSD&res=1&chunk=1990-01").status_code, 404)
        self.assertEqual(self.client.get("/quant/history?sym=XAUUSD&res=1&chunk=..%2Fx").status_code, 404)

    def test_history_block_holds_only_its_own_dates(self):
        import datetime as dt, tempfile
        from pathlib import Path
        inside = int(dt.datetime(2012, 3, 1, tzinfo=dt.timezone.utc).timestamp())
        outside = int(dt.datetime(2014, 3, 1, tzinfo=dt.timezone.utc).timestamp())
        rows = {inside: (1.0, 2.0, 0.5, 1.5, 1.0), outside: (1.0, 2.0, 0.5, 1.5, 1.0)}
        with tempfile.TemporaryDirectory() as tmp, patch.object(quant_app, "HIST", Path(tmp)), \
             patch.object(quant_app, "_load", return_value=rows):
            reply = self.client.get("/quant/history?sym=XAUUSD&res=15&chunk=2012")
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(len(reply.text.strip().splitlines()), 2)




class ChartTradesTests(unittest.TestCase):
    """HazView's bot-trade markers: an open trade's prices are for the owner only."""

    def test_open_prices_hidden_from_public(self):
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        import mainframe, server
        row = {"id": 1, "symbol": "XAUUSD", "side": "BUY", "status": "OPEN", "setup": "x", "entry": None, "sl": None, "tp1": None, "opened": 1, "closed_at": None, "auto_r": None, "live_r": 0.0}
        with patch.object(mainframe, "trades", return_value=[row, {**row, "id": 2, "symbol": "EURUSD"}]) as trades:
            r = TestClient(server.app).get("/api/chart-trades?sym=XAUUSD")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([t["id"] for t in r.json()["trades"]], [1])
        self.assertIs(trades.call_args.args[1], False)


class FastCandles(unittest.TestCase):
    def test_a_cold_chart_gets_recent_candles_first_and_the_rest_behind(self):
        import time
        asked = []

        def fake(sym, res, start, end):
            asked.append((end - start).days)
            return {int(end.timestamp()) - 900: (1, 2, 0.5, 1.5, 1)}

        with patch.object(quant_app, "_load", fake):
            quant_app.CACHE.clear()
            self.assertTrue(quant_app.series("XAUUSD", 15)["part"])
            quant_app.series("XAUUSD", 15)               # returns at once, fills the full range behind
            for _ in range(200):
                if not quant_app.CACHE[("XAUUSD", 15)]["part"]:
                    break
                time.sleep(0.01)
        self.assertEqual(asked, [quant_app.QUICK[15], quant_app.DAYS[15]])

    def test_stale_candles_are_served_without_waiting_for_the_provider(self):
        import time

        def slow(*a):
            time.sleep(1)
            raise RuntimeError("down")

        now = time.time()
        quant_app.CACHE[("XAUUSD", 5)] = {"rows": {1: (1, 1, 1, 1, 1)}, "source": "OANDA", "at": now - 60}
        with patch.object(quant_app, "_load", slow):
            began = time.time()
            self.assertEqual(list(quant_app.series("XAUUSD", 5)["rows"]), [1])
            self.assertLess(time.time() - began, 0.5)
            time.sleep(1.2)
        quant_app.CACHE.clear()
