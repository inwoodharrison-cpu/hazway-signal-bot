"""Synthetic owner/anonymous GETs: no actual broker or research payload."""
import contextlib
import copy
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import server as S
import skipped
import mainframe

PX=98765.321
PRIVATE="private-candidate-sentinel"
SAFE_PUBLISHED=1234.567

class InboxSkipPrivacy(unittest.TestCase):
    def test_gold_skipped_rejected_geometry_and_reason_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            @contextlib.contextmanager
            def db():
                with sqlite3.connect(tmp+"/fixture") as c:
                    yield c
            with db() as con:
                skipped.schema(con)
                con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,raw TEXT)")
                con.execute("CREATE TABLE strategy_direct_cases(case_id TEXT PRIMARY KEY,confirmed_at INTEGER,evidence TEXT,signal_id INTEGER)")
                con.execute("INSERT INTO skipped_setups(key,confirmed_at,strat,tf,side,entry,sl,tp1,tp2,reason,status,r) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            ("test",1800000000,"Fixture",5,"BUY",PX,PX-1,PX+1,PX+2,
                             PRIVATE+" "+str(PX),"SL",-1.2))
                current={"strat":"Current fixture","time":1800000000,"tf":"5","side":"BUY","entry":PX,"sl":PX-1,"tp1":PX+1,"tp2":PX+2}
                skipped.detected(con,[current],observed_at=1800000310,provider="oanda")
                import strategy_direct as SD
                con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(SD.case_key(current),1800000300,'{"state":"rejected"}',None))
            with patch.object(S,"db",db),patch.object(S,"broker_display_enabled",return_value=True):
                c=TestClient(S.app)
                for owner in (False,True):
                    with patch.object(S,"broker_authorized",return_value=owner):
                        r=c.get("/api/skipped?book=gold")
                    self.assertEqual(r.status_code,200)
                    self.assertEqual(r.headers["vary"],"Cookie")
                    self.assertEqual(r.headers["cache-control"],"private, no-store")
                    self.assertEqual(r.json()["legacy"]["skipped"],{"setups":1,"finished":1,"won":0,"lost":1,"r":-1.2})
                    self.assertEqual(str(PX) in r.text,owner)
                    self.assertEqual(PRIVATE in r.text,owner)
                    self.assertEqual("entry" in r.json()["rows"][0],owner)
                    self.assertEqual(r.json()["skipped"]["setups"],1)
                    self.assertEqual(r.json()["skipped"]["finished"],0)
                    self.assertEqual(r.json()["coverage"]["current"],1)
                    self.assertEqual(r.json()["rows"][0]["integrity_version"],skipped.VERSION)
                with db() as con:
                    self.assertEqual(con.execute("SELECT entry FROM skipped_setups").fetchone()[0],PX)

    def test_auto_skip_summary_preserved_but_freeform_evidence_private(self):
        data={"taken":{"setups":1,"finished":1,"won":1,"lost":0,"r":2.1},
              "skipped":{"setups":1,"finished":0,"won":0,"lost":0,"r":0},
              "rows":[dict(time=1800000000,strategy="Known strategy",market="XAUUSD",side="SELL",taken=False,
                           reason=PRIVATE,status="watching",r=None)],
              "stopped":{"n":12,"why":[{"why":PRIVATE,"n":12}]}}
        original=copy.deepcopy(data)
        with patch.object(mainframe,"split",return_value=data),patch.object(S,"broker_display_enabled",return_value=True):
            c=TestClient(S.app)
            for owner in (False,True):
                with patch.object(S,"broker_authorized",return_value=owner):
                    r=c.get("/api/skipped")
                self.assertEqual(PRIVATE in r.text,owner)
                self.assertEqual(r.json()["taken"],data["taken"])
                self.assertEqual(r.json()["stopped"]["why"][0]["n"],12)
        self.assertEqual(data,original)

    def test_state_alert_and_inbox_payload_owner_only(self):
        state={"agents":{"listener":{"note":f"got BUY XAUUSD @ {PX}"}},"events":[{"agent":"listener","note":f"got BUY XAUUSD @ {PX}"}],
               "agent_log":{"listener":[{"note":f"got BUY XAUUSD @ {PX}"}]},
               "intel":{"sdp_v4":{"5":{"tf":5,"entry":PX,"bar_close":1800000000}},"tradingview_candidate":{"symbol":"XAUUSD","tf":PRIVATE,"side":"BUY","confirmed_at":1800000000,
                                                      "entry":PX,"sl":PX-1,"tp1":PX+1,"tp2":PX+2,"risk_pips":10}},
               "signals":[{"entry":SAFE_PUBLISHED,"side":"BUY","raw":None}],
               "research":[{"strategy":PRIVATE,"source":PRIVATE,"settings":str(PX),"market":PRIVATE,
                             "claimed_verdict":PRIVATE,"fingerprint":PRIVATE,"date_tested":"2026-12-29",
                             "sharpe_is":1.2,"sharpe_oos":.9,"verdict":"Unverified — research only","validation_state":"unverified"}]}
        original=copy.deepcopy(state)
        with patch.object(S,"state",return_value=state):
            c=TestClient(S.app)
            for display,owner in ((True,False),(False,True),(True,True)):
                with patch.object(S,"broker_display_enabled",return_value=display),patch.object(S,"broker_authorized",return_value=owner):
                    r=c.get("/api/state?book=gold")
                self.assertEqual(r.status_code,200)
                self.assertEqual(str(PX) in r.text,display and owner)
                self.assertEqual(PRIVATE in r.text,display and owner)
                self.assertEqual(r.json()["research"][0]["sharpe_is"],1.2)
                self.assertEqual(r.json()["signals"][0]["entry"],SAFE_PUBLISHED)
                self.assertEqual(r.json()["intel"]["tradingview_candidate"]["side"],"BUY")
        self.assertEqual(state,original)

    def test_sdp_direct_route_preserves_evidence_status_only_for_public(self):
        data={"5":{"tf":5,"entry":PX,"bar_close":1800000000,"fresh":True,"zones":[{"top":PX}]}}
        with patch.object(S,"sdp_snapshots",return_value=data),patch.object(S,"broker_display_enabled",return_value=True):
            for owner in (False,True):
                with patch.object(S,"broker_authorized",return_value=owner):
                    r=TestClient(S.app).get("/api/sdp-v4")
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.headers["vary"],"Cookie")
                self.assertEqual(str(PX) in r.text,owner)
                self.assertTrue(r.json()["snapshots"]["5"]["fresh"])
