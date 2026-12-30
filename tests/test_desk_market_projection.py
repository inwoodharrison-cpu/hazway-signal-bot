"""Real API access paths, synthetic snapshots only; no broker requests."""
import unittest
import copy
import os
import sqlite3
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
import server, mainframe, training_center


class DeskProjection(unittest.TestCase):
    def setUp(self):
        self.raw=3137.125
        self.signal={"id":1,"entry":2725.25,"side":"BUY","status":"TARGET"}
        self.atlas={"at":"2026-12-28T12:00:00Z","price":self.raw,"trend_4h":"UP","trend_daily":"DOWN",
                    "levels":[{"name":"Round 3,125","price":3125,"dist":-12.125}],
                    "support":{"name":"Round 3,125","price":3125,"dist":-12.125},
                    "resistance":{"name":"Day high","price":3150,"dist":12.875}}
        self.note={"agent":"atlas","note":"gold 3137.125 · 4h UP · daily DOWN · support Round 3,125 3125 · resistance Day high 3150","status":"ok"}
        self.decision={"agent":"atlas","note":"BUY @ 2725.25 · recorded paper decision","status":"ok"}
        self.quote={"price":self.raw,"bid":3137.12,"confirmed_5m_close":3137.125,"provider":"oanda","status":"POLLED SPOT","streaming":False}
        self.intel={"atlas":self.atlas,"structure":{"bias":"BULLISH"}}
        self.listener={"agent":"listener","note":"gold 3137.125 · OVERLAP session · calling: S/D zone rejection 5m (1h zones)","status":"ok","evidence":{"state":"STREAMING","source":"OANDA"}}
        self.manager={"agent":"manager","note":"managing 2 open call(s) · gold 3137.12","status":"ok"}
        self.vote={"agent":"analyst","note":"BUY @ 3137.125: extra confirmation · reaction near 3150","status":"ok","recipient":"head","kind":"council_evidence"}
        self.head={"agent":"head","note":"SELL @ 3137.125 · TAKE · 85% support · 4 for, 1 against · 1% risk","status":"ok"}
        self.strong={"agent":"listener","note":"strong-call review: BUY @ 3137.125","status":"running"}
        self.veto={"agent":"head","note":"SELL @ 3137.125 · NO TRADE · opposing level 3150","status":"failed"}
        self.notes=[self.note,self.decision,self.listener,self.manager,self.vote,self.head,self.strong,self.veto]
        self.roles={"atlas":self.note,"listener":self.listener,"manager":self.manager,"analyst":self.vote,"head":self.head}
        self.readiness={"roles":self.roles,"checks":[{"name":"Market","ok":True}],"ready":True}
        self.snapshot={"quote":self.quote,"intel":self.intel,"agents":self.roles,
                       "desk_roles":{"roles":self.roles},"agent_log":{**{k:[v] for k,v in self.roles.items()},"atlas":[self.note,self.decision],"listener":[self.listener,self.strong],"head":[self.head,self.veto]},
                       "chat":self.notes,"events":self.notes,"transfers":self.notes,
                       "signals":[self.signal],"strategy_direct":{"recent":[]},"record":{"calls":1}}
        patches=[
            patch.object(server,"state",return_value=self.snapshot),patch.object(server,"desk_roster",return_value={"roles":self.roles,"total":len(self.roles)}),
            patch.object(training_center,"readiness",return_value=self.readiness),patch.object(mainframe,"state",side_effect=lambda s,p:{"signals":[self.signal],"auto_log":[],"record":{"calls":1}}),
            patch.object(server,"AGENTS",self.snapshot["agents"]),patch.object(server,"AGENT_LOG",self.snapshot["agent_log"]),
            patch.object(server.agents,"INTEL",self.intel),patch.object(server.agents,"COUNCILS",[self.signal]),patch.object(server,"_leaderboard",return_value={}),
            patch.object(server,"EVENTS",self.snapshot["events"]),patch.object(server,"CHAT",self.snapshot["chat"]),
            patch.object(server,"DESK_TRANSFERS",self.snapshot["transfers"]),patch.object(server,"city_event_snapshot",return_value=[self.signal]),
            patch.object(server,"shared_quote",return_value=self.quote),
        ]
        for p in patches:p.start();self.addCleanup(p.stop)
        self.client=TestClient(server.app)

    def assertPrivate(self,r):
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers["Cache-Control"],"private, no-store")
        self.assertEqual(r.headers["Vary"],"Cookie")
        text=r.text
        for value in ("3137.125","3137.12","3125","3,125","3150","-12.125","12.875"):
            self.assertNotIn(value,text)

    def test_public_and_display_disabled_cannot_bypass(self):
        for display,owner in [(True,False),(False,True),(False,False)]:
            with patch.object(server,"broker_display_enabled",return_value=display),patch.object(server,"broker_authorized",return_value=owner):
                for book in ("auto","gold"):
                    r=self.client.get("/api/state?book="+book)
                    self.assertPrivate(r)
                    v=r.json()
                    self.assertEqual(v["quote"]["status"],"PRIVATE FEED")
                    self.assertIsNone(v["quote"]["price"])
                    self.assertEqual(v["signals"],[self.signal])
                    self.assertEqual(v["intel"]["atlas"]["trend_4h"],"UP")
                    self.assertEqual(v["intel"]["atlas"]["trend_daily"],"DOWN")
                    self.assertEqual(v["intel"]["structure"]["bias"],"BULLISH")
                    self.assertIn("sign in",v["agents"]["atlas"]["note"])
                    self.assertIn(self.decision,v["events"])
                for url in ("/api/desk/readiness","/api/desk/roles"):
                    rr=self.client.get(url);self.assertPrivate(rr)
                    roles=rr.json()["roles"]
                    self.assertIn("OVERLAP session · calling: S/D zone rejection 5m (1h zones)",roles["listener"]["note"])
                    self.assertEqual(roles["listener"]["evidence"],self.listener["evidence"])
                    self.assertIn("managing 2 open call(s)",roles["manager"]["note"])
                    self.assertIn("candidate review",roles["analyst"]["note"])
                    self.assertIn("85% support · 4 for, 1 against · 1% risk",roles["head"]["note"])
                    self.assertTrue(rr.json().get("ready",True))
                r=self.client.get("/api/desk/terminal")
                self.assertPrivate(r)
                self.assertIn(self.decision,r.json()["agent_log"]["atlas"])
                r=self.client.get("/api/desk/transfers")
                self.assertPrivate(r)
                self.assertEqual(r.json()["city_trade_events"],[self.signal])
                self.assertIn(self.decision,r.json()["chat"])
                self.assertIsNone(self.client.get("/api/live-quote").json()["quote"]["price"])

    def test_owner_data_and_source_remain_unchanged_after_public(self):
        with patch.object(server,"broker_display_enabled",return_value=True),patch.object(server,"broker_authorized",return_value=False):
            self.assertPrivate(self.client.get("/api/state?book=gold"))
        with patch.object(server,"broker_display_enabled",return_value=True),patch.object(server,"broker_authorized",return_value=True):
            for url in ("/api/state?book=gold","/api/state","/api/desk/terminal","/api/desk/transfers","/api/desk/readiness","/api/desk/roles"):
                r=self.client.get(url)
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.headers["Vary"],"Cookie")
                self.assertIn("3137.125",r.text)
            self.assertEqual(self.snapshot["intel"]["atlas"],self.atlas)
            self.assertEqual(self.snapshot["quote"]["price"],self.raw)
            self.assertEqual(self.snapshot["agents"]["atlas"],self.note)
            for url in ("/api/desk/readiness","/api/desk/roles"):
                self.assertEqual(self.client.get(url).json()["roles"],self.roles)
            self.assertEqual(self.snapshot["agents"]["listener"],self.listener)
            self.assertEqual(self.snapshot["agents"]["manager"],self.manager)
            self.assertEqual(self.snapshot["agents"]["analyst"],self.vote)

    def test_shared_projection_redacts_generated_candidate_formats_only(self):
        from desk_market_projection import public_snapshot
        before=copy.deepcopy(self.snapshot)
        out=public_snapshot(self.snapshot)
        for path in ("chat","events","transfers"):
            self.assertIn(self.decision,out[path])
            self.assertNotIn("3137.125",str(out[path]))
            self.assertNotIn("3150",str(out[path]))
        self.assertIn("candidate review",out["agent_log"]["listener"][1]["note"])
        self.assertIn("held or vetoed",out["agent_log"]["head"][1]["note"])
        self.assertEqual(out["signals"],[self.signal])
        self.assertEqual(self.snapshot,before)

    def test_score_status_matches_actual_strategy_direct_policy(self):
        con=sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.execute("CREATE TABLE signals (score INTEGER,status TEXT)")
        service=SimpleNamespace(SIGNAL_MODE="paper",db=lambda:nullcontext(con))
        st={"min_score":8}
        for focus,direct,mode,expected in (("1","0","paper","advisory only"),("0","1","paper","advisory only"),
                                          ("0","0","paper","score floor 8/10"),("1","1","live","score floor 8/10")):
            with patch.dict(os.environ,{"HAZWAY_FOCUS":focus,"HAZWAY_STRATEGY_DIRECT":direct}):
                service.SIGNAL_MODE=mode
                con.execute("DELETE FROM signals")
                analyst=server.agents.market_score_note(service,st,6,9)
                self.assertIn("BUY 6/10",analyst)
                self.assertIn("SELL 9/10",analyst)
                self.assertIn(expected,analyst)
                self.assertIn(expected,server.agents.ledger_calibrate(service,st))
                con.executemany("INSERT INTO signals VALUES (?,?)",[(8,"TP2")]*20)
                archived=server.agents.ledger_calibrate(service,st)
                self.assertIn(expected,archived)
                self.assertIn("20 closed · 100% win",archived)
                if expected=="advisory only":
                    self.assertNotIn("score floor",analyst)
                    self.assertNotIn("minimum",archived)


if __name__=="__main__":unittest.main()
