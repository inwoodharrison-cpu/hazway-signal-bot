import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
import trade_room as R

NOW=1798653600  # test clock; native synthetic candles only
class Broker:
    def __init__(self):
        self.history_at={tf:NOW for tf in R.TF}
        self.history={}
        for tf in (1,5,15,60,240,1440):
            step=tf*60;end=NOW//step*step
            self.history[tf]=[dict(time=end-idx*step,open=3500.,high=3501.,low=3499.,close=3500.,complete=True) for idx in range(200,0,-1)]
    def snapshot(self,now):return {"fresh":True,"source":"OANDA practice XAU_USD","quote":{"price":3500.,"timestamp":now-1}}

def service(allowed=True):
    return SimpleNamespace(app=FastAPI(),BROKER=Broker(),broker_display_enabled=lambda:True,broker_authorized=lambda req:allowed,
        SCANNER=SimpleNamespace(zone_watch=SimpleNamespace(zone_snapshot={"checked_at":NOW,"zones":[{"born":NOW-300,"side":1,"color":"orange","top":3500.5,"bottom":3499.5}]})),
        agents=SimpleNamespace(INTEL={},NEWS={},market_status=lambda:(True,"open")))

class Room(unittest.TestCase):
    def test_real_adapter_provenance_and_zone(self):
        data=R.build(service(),NOW)
        self.assertEqual(data["quote"]["price"],3500)
        self.assertEqual(data["analysis"]["state"],"observed")
        self.assertTrue(data["poi"]["zones"][0]["at_zone"])
        self.assertEqual(data["fundamentals"]["available"],0)
        self.assertIsNone(data["fundamentals"]["score"])
        self.assertFalse(data["news"]["primary_fresh"])
        self.assertEqual(data["mode"],"paper research only")
        self.assertTrue(data["charts"]["30"])
        self.assertTrue(data["charts"]["120"])
        self.assertEqual(len(data["fib"]),5)
    def test_stale_or_cross_provider_no_price(self):
        S=service()
        S.BROKER.snapshot=lambda n:{"fresh":False,"quote":{"price":3500,"timestamp":n-120},"source":"OANDA"}
        out=R.build(S,NOW)
        self.assertNotIn("price",out["quote"])
        self.assertEqual(out["analysis"]["state"],"unavailable")
        self.assertFalse(out["poi"]["zones"])
        self.assertEqual(out["charts"]["1"],[])
    def test_stale_zone_not_recommended(self):
        self.assertEqual(R.zones_from_watch({"checked_at":NOW-121,"zones":[{}]},3500,NOW)["state"],"unavailable")
    def test_macro_no_missing_as_neutral(self):
        m={"macro":{"markets":[{"key":"dxy","closed_at":NOW-60,"last":102.5,"chg_4h_pct":.2},{"key":"silver","closed_at":NOW-3600,"last":35,"chg_4h_pct":.3}]}}
        out=R.macro(m,NOW)
        self.assertEqual(out["factors"][0]["score"],-1)
        self.assertIsNone(out["factors"][1]["score"])
        self.assertIsNone(out["score"])
    def test_scanner_context_reuses_current_verdicts(self):
        S=service()
        S.SCANNER.state={"now":NOW-15,"cards":[{"sym":"XAUUSD","side":"BUY","plan":{"tag":"zone retest"},"origin":"scanner","verdict":{"pass":False,"why":"Waiting for confirmation"}},{"sym":"EURUSD","side":"BUY"}],"rest":[]}
        S.SCANNER.auto=True;S.SCANNER.paused=False;S.SCANNER.gold_mode=True
        S.SCANNER.news=SimpleNamespace(ok=True)
        c=R.build(S,NOW)["scanner_context"]
        self.assertEqual(c["status"],"fresh")
        self.assertEqual(c["candidates"],[{"side":"BUY","setup":"zone retest","origin":"scanner","pass":False,"reason":"Waiting for confirmation"}])
        self.assertEqual(R.scanner_context(S,NOW+300)["status"],"stale")
    def test_signal_bot_arming_distinct_from_auto_context(self):
        from strategies import session_of
        S=service()
        S.agents.SCAN_TIMING={"last":{"at":NOW-1,"signal_session":session_of(NOW),"funnel":{"version":"scan-funnel-v1","armed":0,"detected":0}}}
        c=R.scanner_context(S,NOW)
        self.assertEqual(c["status"],"unavailable")
        self.assertEqual(c["signal_coverage"]["state"],"unarmed")
        self.assertEqual(c["signal_coverage"]["armed"],0)
        self.assertEqual(R.scanner_context(S,NOW+300)["signal_coverage"]["state"],"unavailable")

    def test_private_route(self):
        S=service(False);R.install(S)
        with patch.object(S.BROKER,"snapshot",side_effect=AssertionError("must not read private feed")):
            r=TestClient(S.app).get("/api/desk/trade-room")
            self.assertEqual(r.status_code,401)
            self.assertNotIn("price",r.text)
        self.assertIn("XAUUSD · Gold / USD",TestClient(S.app).get("/trade-room").text)
        self.assertEqual(TestClient(S.app).get("/trade-room").headers["x-frame-options"],"SAMEORIGIN")
        self.assertIn("frame-ancestors 'self'",TestClient(S.app).get("/trade-room").headers["content-security-policy"])
    def test_owner_route(self):
        S=service(True);R.install(S)
        with patch("trade_room.time.time",return_value=NOW):
            r=TestClient(S.app).get("/api/desk/trade-room")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["analysis"]["state"],"observed")
        self.assertIn("private",r.headers["cache-control"])
    def test_session_timezone(self):
        self.assertEqual({x["timezone"] for x in R.sessions(NOW)},{"Asia/Tokyo","Europe/London","America/New_York"})
        self.assertTrue(all(x["countdown_seconds"]>=0 for x in R.sessions(NOW)))

if __name__=="__main__":unittest.main()
