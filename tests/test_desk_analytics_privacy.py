"""Synthetic marker prices confirm owner entitlement for unpublished research."""
import copy
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import server as S
import trading_intelligence as TI
import training_center as TC
import desk_forward as DF

class AnalyticsPrivacy(unittest.TestCase):
    def setUp(self):
        self.quote={"price":9887.123,"bid":9887.122,"status":"STREAMING"}
        self.role={"roles":{"atlas":{"note":"Gold 9887.123 · 4h UP · daily DOWN · level 9889.123"}},"total":25}
        self.candidate={"family":"Test setup","side":"BUY","tf":15,"confirmed_at":123,"stage":"research confirmed",
                        "checks":[{"name":"test","pass":True,"raw_price":9887.123}],
                        "entry":9887.123,"sl":9886.123,"tp1":9889.123,"tp2":9890.123,
                        "risk":1,"result":{"status":"TP2","R":3,"entry":9887.123}}
        self.study={"version":"radar-v18.1","groups":{"sample":{"resolved":1,"avg_R":3}},"recent":[self.candidate],"promotion":"manual only"}
        self.track={"family":"Test setup","tf":15,"side":"BUY","state":"watch","first_seen":1,"last_seen":2,"evidence":self.candidate}
        self.radar={"state":"observed","at":123,"price":9887.123,"trends":{"15":"BUY"},
                    "levels":[{"name":"15m prior high","price":9889.123,"distance":2}],
                    "ranges":{"asia":{"name":"Asia","high":9889.123,"low":9886.123}},
                    "opportunities":[self.candidate]}
        self.status={"radar":self.radar,"tracks":[self.track],"quote":self.quote,"risk":{"open_buy":2}}
        self.sdp={"5":{"version":"SDP_V4","bias":"BUY","close":9887.123,"zones":[{"top":9889.123}],"active":True}}
        self.training={"readiness":self.role,"briefings":[{"readiness":self.role}],"intelligence_study":self.study,
                       "opportunity_review":{"tracks":[self.track],"assessed":1},
                       "current_cohort":{"cases":[{"status":"paper"}]}}
        self.state={"quote":self.quote,"sdp_v4":self.sdp,"signals":[{"side":"BUY","entry":123.456}]}
        self.forward={"comparison":{"pairs":1},"delivery_recent":[{"state":"sent"}]}
        self.orig=copy.deepcopy((self.status,self.study,self.training,self.role,self.state,self.forward))
        for p in (patch.object(TI,"status",return_value=self.status),patch.object(TI,"study",return_value=self.study),
                  patch.object(TC,"stored",return_value=self.training),patch.object(TC,"readiness",return_value=self.role),
                  patch.object(S,"desk_roster",return_value=self.role),patch.object(S,"state",return_value=self.state),
                  patch.object(DF,"report",return_value=self.forward),patch.object(S,"shared_quote",return_value=self.quote)):
            p.start();self.addCleanup(p.stop)
        self.client=TestClient(S.app)

    def test_public_and_display_disabled_keep_status_not_raw_prices(self):
        urls=("/api/desk/forward","/api/desk/intelligence","/api/desk/intelligence/study","/api/training/centre","/api/desk/readiness","/api/desk/roles","/api/state?book=gold")
        for display,owner in ((True,False),(False,True),(False,False)):
            with patch.object(S,"broker_display_enabled",return_value=display),patch.object(S,"broker_authorized",return_value=owner):
                for url in urls:
                    response=self.client.get(url)
                    self.assertEqual(response.status_code,200,url)
                    self.assertEqual(response.headers["Cache-Control"],"private, no-store")
                    self.assertEqual(response.headers["Vary"],"Cookie")
                    for raw in ("9887.123","9887.122","9886.123","9889.123","9890.123"):
                        self.assertNotIn(raw,response.text,url)
                radar=self.client.get(urls[1]).json()
                self.assertEqual(radar["quote"]["status"],"PRIVATE FEED")
                self.assertEqual(radar["radar"]["trends"]["15"],"BUY")
                self.assertTrue(radar["radar"]["prices_private"])
                self.assertEqual(radar["radar"]["opportunities"][0]["checks"],[{"name":"test","pass":True}])
                self.assertEqual(radar["tracks"][0]["state"],"watch")
                study=self.client.get(urls[2]).json()
                self.assertEqual(study["groups"],self.study["groups"])
                self.assertEqual(study["recent"][0]["result"]["R"],3)
                self.assertEqual(self.client.get(urls[-1]).json()["signals"],self.state["signals"])

    def test_owner_gets_full_original_snapshot_and_signout_never_mutates(self):
        with patch.object(S,"broker_display_enabled",return_value=True),patch.object(S,"broker_authorized",return_value=True):
            for url in ("/api/desk/forward","/api/desk/intelligence","/api/desk/intelligence/study","/api/training/centre","/api/desk/roles","/api/state?book=gold"):
                r=self.client.get(url);self.assertEqual(r.status_code,200,url);self.assertIn("9887.123",r.text,url)
        # forward handler adds its response-only fields; underlying report should not carry them.
        self.assertEqual((self.status,self.study,self.training,self.role,self.state,self.forward),self.orig)

if __name__=="__main__":unittest.main()
