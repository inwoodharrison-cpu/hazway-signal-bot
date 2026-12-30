import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from scanner.hazview_markers import projection

class HistoricalMarkers(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        path=Path(self.tmp.name)/'db'
        @contextmanager
        def db():
            with sqlite3.connect(path) as con:
                yield con
        self.db=db
        with db() as con:
            con.executescript("""
            CREATE TABLE scanner_paper(sym, side, opened, entry, sl, tp1, setup, status);
            INSERT INTO scanner_paper VALUES('XAUUSD','BUY',100,2500,2495,2510,'actual','OPEN');
            INSERT INTO scanner_paper VALUES('EURUSD','BUY',100,1,0.9,1.1,'other','OPEN');
            INSERT INTO scanner_paper VALUES('XAUUSD','SELL',90,NULL,2501,2490,'invalid','OPEN');
            CREATE TABLE scanner_paper_before_20261228 AS SELECT * FROM scanner_paper WHERE 0;
            INSERT INTO scanner_paper_before_20261228 VALUES('XAUUSD','SELL',50,2499,2505,2490,'archive','OPEN');
            CREATE TABLE signals_before_20261217(symbol,side,received,entry,sl,tp1,setup,status);
            INSERT INTO signals_before_20261217 VALUES('XAUUSD','BUY','1970-01-01T00:01:15Z',2501,2495,2510,'signal','OPEN');
            CREATE TABLE gold_entry_research(variant,side,opened,entry,stop,target,status);
            INSERT INTO gold_entry_research VALUES('close','BUY',110,2502,2495,2510,'OPEN');
            INSERT INTO gold_entry_research VALUES('retest','BUY',110,2502,2496,2514,'LOSS');
            CREATE TABLE gold_score_research(setup,side,cohort,opened,entry,stop,target,status);
            INSERT INTO gold_score_research VALUES('score','SELL','score_blocked',120,2500,2507,2490,'WIN');
            CREATE TABLE gold_review(setup,side,reason,at,entry,stop,target,status);
            INSERT INTO gold_review VALUES('review','SELL','spread',130,2500,2507,2490,'WIN');
            """)
    def tearDown(self):
        self.tmp.cleanup()

    def test_projection_all_sources_and_variants(self):
        rows=projection(self.db)
        self.assertEqual([r['kind'] for r in rows],['skipped','research','research','paper','signal','paper'])
        self.assertEqual(rows[2]['count'],2)
        self.assertIsNone(rows[2]['stop'])
        self.assertEqual(rows[-1]['status'],'ARCHIVED (was open)')
        self.assertEqual(rows[1]['reason'],'Score blocked')
        self.assertEqual(len(projection(self.db,100)),4)

    def test_as_of_excludes_future_observations(self):
        rows=projection(self.db,as_of=105)
        self.assertEqual([r["opened"] for r in rows],[100,75,50])
        self.assertTrue(all(r["opened"]<=105 for r in rows))

    def test_owner_only(self):
        import server
        with patch.object(server,'db',self.db),patch.object(server,'broker_authorized',return_value=False):
            r=TestClient(server.app).get('/api/chart-markers')
            self.assertEqual(r.status_code,401)
            self.assertNotIn('2500',r.text)
        with patch.object(server,'db',self.db),patch.object(server,'broker_authorized',return_value=True):
            c=TestClient(server.app)
            r=c.get('/api/chart-markers')
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.headers['cache-control'],'no-store')
            self.assertEqual(len(r.json()['markers']),6)
            self.assertEqual(c.get('/api/chart-markers?sym=EURUSD').json()['markers'],[])
            self.assertEqual(c.get('/api/chart-markers?since=-1').status_code,400)

    def test_shared_plan_only_for_entitled_gold_chart(self):
        import server,trade_room
        fixture={"shared_plan":{"snapshot_id":"abc123","as_of":123.,"state":"observed","poi":{"side":"demand","top":2500.,"bottom":2499.},"verdict":"bullish structure","reaction":{"state":"watching"}}}
        with patch.object(server,"db",self.db),patch.object(server,"broker_authorized",return_value=True),patch.object(server,"broker_display_enabled",return_value=True),patch.object(trade_room,"shared_snapshot",return_value=fixture) as fn:
            c=TestClient(server.app)
            self.assertIsNone(c.get("/api/chart-markers").json()["shared_plan"])
            self.assertIsNone(c.get("/api/chart-markers?sym=EURUSD&shared=true").json()["shared_plan"])
            self.assertEqual(c.get("/api/chart-markers?shared=true").json()["shared_plan"]["snapshot_id"],"abc123")
            self.assertEqual(fn.call_count,1)
        with patch.object(server,"broker_authorized",return_value=False),patch.object(trade_room,"shared_snapshot",side_effect=AssertionError("private")):
            self.assertEqual(TestClient(server.app).get("/api/chart-markers?shared=true").status_code,401)

    def test_exact_scanner_snapshot_owner_only(self):
        import server
        from types import SimpleNamespace
        zones=[{"key":"orange:1", "color":"orange", "side":1, "top":2500, "bottom":2499, "born":100}]
        watch=SimpleNamespace(zone_snapshot={"zones":zones,"as_of":101,"checked_at":102})
        with patch.object(server,"db",self.db),patch.object(server,"SCANNER",SimpleNamespace(zone_watch=watch)),patch.object(server,"broker_authorized",return_value=True):
            r=TestClient(server.app).get("/api/chart-markers")
            self.assertEqual(r.json()["scanner_zones"],zones)
            self.assertEqual(r.json()["zones_as_of"],101)
            self.assertEqual(r.json()["zones_checked_at"],102)
            self.assertEqual(TestClient(server.app).get("/api/chart-markers?sym=EURUSD").json()["scanner_zones"],[])
        with patch.object(server,"broker_authorized",return_value=False):
            self.assertEqual(TestClient(server.app).get("/api/chart-markers").status_code,401)
