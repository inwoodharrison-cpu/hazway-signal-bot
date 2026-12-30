"""Real API access paths, synthetic snapshots only; no broker requests."""
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import server, mainframe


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
        self.snapshot={"quote":self.quote,"intel":self.intel,"agents":{"atlas":self.note,"head":{"status":"ok"}},
                       "desk_roles":{"roles":{"atlas":self.note}},"agent_log":{"atlas":[self.note,self.decision]},
                       "chat":[self.note,self.decision],"events":[self.note,self.decision],"transfers":[self.note,self.decision],
                       "signals":[self.signal],"strategy_direct":{"recent":[]},"record":{"calls":1}}
        patches=[
            patch.object(server,"state",return_value=self.snapshot),patch.object(mainframe,"state",side_effect=lambda s,p:{"signals":[self.signal],"auto_log":[],"record":{"calls":1}}),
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
            for url in ("/api/state?book=gold","/api/state","/api/desk/terminal","/api/desk/transfers"):
                r=self.client.get(url)
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.headers["Vary"],"Cookie")
                self.assertIn("3137.125",r.text)
            self.assertEqual(self.snapshot["intel"]["atlas"],self.atlas)
            self.assertEqual(self.snapshot["quote"]["price"],self.raw)
            self.assertEqual(self.snapshot["agents"]["atlas"],self.note)


if __name__=="__main__":unittest.main()
