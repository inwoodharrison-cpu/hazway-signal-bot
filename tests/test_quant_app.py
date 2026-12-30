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
        with patch.object(mainframe, "chart_trades", return_value=[row]) as trades:
            r = TestClient(server.app).get("/api/chart-trades?sym=XAUUSD")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([t["id"] for t in r.json()["trades"]], [1])
        self.assertIs(trades.call_args.args[1], False)
        self.assertEqual(trades.call_args.kwargs["symbol"], "XAUUSD")


    def test_chart_selects_active_market_before_history_limit(self):
        import sqlite3, tempfile
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        import mainframe, server
        from scanner import book as B, history as H

        with tempfile.TemporaryDirectory() as tmp:
            def db():
                return sqlite3.connect(tmp + "/ledger.db")
            B.init(db)
            insert = """INSERT INTO scanner_paper(opened,sym,side,setup,entry,stop,target,rr,status,closed,r,live_r)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"""
            def row(market, setup, opened, status="OPEN"):
                return (opened, market, "SELL", setup, 2700, 2708, 2676, 3, status,
                        None if status == "OPEN" else opened+60,
                        None if status == "OPEN" else 3, .5)
            with db() as con:
                con.execute(insert, row("XAUUSD", "Older active", H.FRESH-600))
                con.execute(insert, row("XAUUSD", "Active with partials", H.FRESH+60))
                con.execute(insert, row("XAUUSD", "Before fresh start", H.FRESH-600, "TARGET"))
                con.execute("UPDATE scanner_paper SET partial_at=?,partial_tiers=1,partial_realized=.4,partial_be=1,partial_profile=? WHERE id=2",
                            (H.FRESH+60,B.GOLD_PARTIAL_PROFILE_OLD))
                con.executemany(insert, [row("XAUUSD", str(i), H.FRESH+120+i, "TARGET") for i in range(205)])
                con.executemany(insert, [row("EURUSD", str(i), H.FRESH+500+i, "TARGET") for i in range(2001)])
                con.execute("CREATE TABLE scanner_paper_before_20261228 AS SELECT * FROM scanner_paper WHERE id=1")
            with patch.object(server,"db",db), patch.object(server,"SCANNER",None), patch.object(server,"broker_authorized",return_value=True):
                response=TestClient(server.app).get("/api/chart-trades?sym=XAUUSD")
                self.assertEqual(response.status_code,200)
                got=response.json()
                self.assertEqual(len(got["trades"]),202)
                self.assertEqual([r["id"] for r in got["trades"][:2]],[2,1])
                self.assertEqual(got["book"]["closed"],205)
                self.assertTrue(all(t["status"]!="OPEN" for t in got["trades"][2:]))
                self.assertEqual([r["id"] for r in got["trades"][2:]],list(range(208,8,-1)))
                partial=got["trades"][0]
                self.assertEqual((partial["entry"],partial["sl"],partial["trail_stop"],partial["tp1"]),(2700,2708,2700,None))
                self.assertEqual([t["price"] for t in partial["exit_plan"]["partial"]["targets"]],[2692,2684,2676])
                self.assertTrue(partial["exit_plan"]["partial"]["targets"][0]["filled"])
                self.assertEqual(got["trades"][1]["tp1"],2676)
                # All active Auto rows, including pre-fresh and aged behind
                # unrelated closed history, are now retained across surfaces.
                active=[r["id"] for r in mainframe.trades(server,True) if r["status"]=="OPEN"]
                self.assertEqual(active,[2,1])
                with patch.object(server,"broker_authorized",return_value=False):
                    public=TestClient(server.app).get("/api/chart-trades?sym=XAUUSD").json()
                    self.assertTrue(public["positions_private"])
                    for t in public["trades"][:2]:
                        for field in ("entry","sl","tp1","trail_stop","exit_plan"):
                            self.assertIsNone(t[field])
                    self.assertEqual(public["broker"]["state"],"private")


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
