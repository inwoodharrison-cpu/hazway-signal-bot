"""Historical and current training detail uses existing owner/price entitlement."""
import unittest
from unittest.mock import patch
from copy import deepcopy
from fastapi.testclient import TestClient
import server as S
import training_center as T
PX=98765.4321
P={"entry":PX,"sl":PX,"tp1":PX,"tp2":PX}
SCAN={"at":1000,"session":"LONDON","armed":["A"],"detected":[dict(P,strat="A",tf=5,time=900,side="BUY")],
      "rejected":[dict(P,strategy="A",tf=5,time=900,side="BUY",reason=str(PX))],"quote_at_detection":{"price":PX,"status":"STREAMING"}}
CO={"cases":[{"time":900,"strategy":"A","signal":dict(P,side="BUY"),"result":{"status":"SL","R":-1,"entry":PX}}],"scan_audit":{"scans_recorded":1,"timing_rejections":1,"recent":[SCAN]},"groups":{"baseline":{"resolved":1,"total_R":-1}}}
REPORT={"day":"2026-12-29","state":"partial","cohort":CO,"coverage":{"received_minutes":10,"expected_minutes":20},
        "technical_replay":{"armed":["A"],"cases":1,"examples":[dict(P,at=900,strategy="A",side="BUY",reasons=[str(PX)])],"positions":[P],"metrics":{"resolved":1}},
        "research":{"groups":{"sample":{"resolved":1}},"examples":[{"confirmed_at":900,"side":"BUY","outcome":{"status":"SL","entry":PX},**P}]},
        "debrief":[str(PX)]}
CITY={"session_paper_research":{"coverage":{},"strategies":[],"official_scans":[SCAN],"recent_cases":[{"strategy":"A","side":"BUY","plan":P,"result":{"status":"SL","entry":PX}}],
         "latest_review":{"note":str(PX),"t":"abc"},"latest_scan":{"checkpoint":900,"checked":["A"],"due":1,"errors":{"A":str(PX)}}},
         "rooms":[{"name":"Review Room","rows":["Last scan","1 detected",str(PX)]}]}
class Privacy(unittest.TestCase):
    def test_training_routes_owner_and_public_payloads(self):
        raw={"reports":[REPORT],"current_cohort":CO}
        before=deepcopy((raw,CITY))
        with patch.object(T,"stored",return_value=raw),patch.object(T,"city_view",return_value=CITY):
            c=TestClient(S.app)
            for display,owner in ((True,False),(False,True),(True,True)):
                with patch.object(S,"broker_display_enabled",return_value=display),patch.object(S,"broker_authorized",return_value=owner):
                    a=c.get("/api/training/centre");b=c.get("/api/training/city")
                    for resp in (a,b):
                        self.assertEqual(resp.status_code,200)
                        self.assertEqual(resp.headers["Cache-Control"],"private, no-store")
                        self.assertEqual(resp.headers["Vary"],"Cookie")
                        self.assertEqual(str(PX) in resp.text,display and owner)
                    self.assertEqual(a.json()["reports"][0]["coverage"]["received_minutes"],10)
                    self.assertEqual(a.json()["current_cohort"]["groups"]["baseline"]["total_R"],-1)
                    self.assertEqual(len(b.json()["session_paper_research"]["official_scans"][0]["detected"]),1)
                    self.assertEqual(b.json()["session_paper_research"]["recent_cases"][0]["result"]["status"],"SL")
        self.assertEqual((raw,CITY),before)
if __name__=="__main__":unittest.main()
