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

    def test_shared_plan_same_authority_and_private_route(self):
        S=service(True);R.install(S)
        with patch("trade_room.time.time",return_value=NOW):
            client=TestClient(S.app);room=client.get("/api/desk/trade-room").json()
            direct=client.get("/api/desk/shared-plan").json()
        self.assertEqual(room["shared_plan"],direct)
        self.assertEqual(direct["poi"]["provenance"],"canonical scanner zone")
        self.assertEqual(direct["scanner_context"],room["scanner_context"])
        self.assertEqual(direct["targets"],[])  # mixed structure must not invent a target
        denied=service(False);R.install(denied)
        with patch.object(denied.BROKER,"snapshot",side_effect=AssertionError("must not access prices")):
            self.assertEqual(TestClient(denied.app).get("/api/desk/shared-plan").status_code,401)

    def test_snapshot_revision_shared_and_expired(self):
        S=service()
        first=R.shared_snapshot(S,NOW)
        with patch.object(S.BROKER,"snapshot",side_effect=AssertionError("snapshot should be shared")):
            self.assertIs(first,R.shared_snapshot(S,NOW+1))
        self.assertNotEqual(first["shared_plan"]["snapshot_id"],R.shared_snapshot(S,NOW+3)["shared_plan"]["snapshot_id"])

    def test_reaction_is_exact_forward_watch_not_new_trade(self):
        import sqlite3,tempfile
        from pathlib import Path
        from scanner.live_zone_watch import init
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"watch.sqlite"
            def db():
                con=sqlite3.connect(path);con.row_factory=sqlite3.Row;return con
            S=service();S.db=db;init(db)
            S.SCANNER.zone_watch.zone_snapshot["zones"][0]["key"]="fixture-zone"
            with db() as con:con.execute("INSERT INTO gold_zone_watch(zone_key,side,color,top,bottom,born,opened,entry,quote_at,status,last_seen,m1_at,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",("fixture-zone","BUY","orange",3500.5,3499.5,NOW-300,NOW-90,3500.,NOW-91,"CONFIRMED",NOW-5,NOW-30,"Closed reclaim confirmed; separate paper research"))
            p=R.build(S,NOW)["shared_plan"]
            self.assertEqual(p["reaction"]["state"],"confirmed_research")
            self.assertEqual(p["reaction"]["confirmed"],{"M1":NOW-30})
            self.assertIn("no entry inferred",p["coach"])
            with db() as con:con.execute("UPDATE gold_zone_watch SET top=3502")
            self.assertEqual(R.build(S,NOW)["shared_plan"]["reaction"]["state"],"unavailable")

    def test_h1_window_ignores_scheduled_partial_but_not_unknown_gap(self):
        from scanner.shared_trade_plan import _h1_window
        end=NOW//3600*3600; omitted=end-4*3600
        rows=[dict(time=end-n*3600,open=100.,high=102.,low=98.,close=100.,complete=True) for n in range(1,32) if end-n*3600!=omitted]
        snap=dict(source="oanda",sym="XAUUSD",price_basis="mid",observed_at=end,bars={60:rows})
        with patch("agent_market_data.scheduled_closed",side_effect=lambda x,s: omitted<=x<omitted+300):
            self.assertEqual(len(_h1_window(snap,end)),30)
            snap["bars"][60]=[r for r in rows if r["time"]!=end-7*3600]
            self.assertEqual(_h1_window(snap,end),[])
    @patch("agent_market_data.scheduled_closed",return_value=False)
    def test_h1_research_poi_causal_and_invalidated(self,_):
        from scanner.shared_trade_plan import h1_poi
        end=NOW//3600*3600
        rows=[dict(time=end-(30-i)*3600,open=100.,high=102.,low=98.,close=100.,complete=True) for i in range(30)]
        # A strict confirmed pivot at 105, followed by displacement and FVG.
        rows[20].update(high=105.)
        rows[27].update(open=100.,high=102.,low=98.,close=101.)
        rows[28].update(open=101.,high=109.,low=101.,close=108.)
        rows[29].update(open=108.,high=113.,low=107.,close=111.)
        snap=dict(source="oanda",sym="XAUUSD",price_basis="mid",observed_at=end,bars={60:rows,15:[]})
        z=h1_poi(snap,end,111.)
        self.assertIsNotNone(z)
        self.assertEqual((z["side"],z["bottom"],z["top"]),("demand",102.,112.))
        self.assertEqual((z["fvg_bottom"],z["fvg_top"]),(102.,107.))
        self.assertEqual(z["swing_break"],105.)
        self.assertEqual(z["width_pips"],100)
        # No claim if an intervening M15 is missing, or closes beyond distal.
        snap["observed_at"]=end+900
        self.assertIsNone(h1_poi(snap,end+900,111.))
        snap["bars"][15]=[dict(time=end,open=103.,high=105.,low=99.,close=100.,complete=True)]
        self.assertIsNone(h1_poi(snap,end+900,100.))
        snap["bars"][15]=[dict(time=end,open=104.,high=110.,low=103.,close=109.,complete=True)]
        self.assertEqual(h1_poi(snap,end+900,109.)["touch_bars"],1)
        # Forming H1 candle cannot create the gap.
        rows[29]["complete"]=False
        self.assertIsNone(h1_poi(snap,end+900,109.))

    def test_targets_observed_before_projected(self):
        from scanner.shared_trade_plan import compose
        def level(px,tf):return {"price":px,"name":str(px),"tf_minutes":tf}
        out=compose(quote={"price":3500.,"state":"streaming"},poi={"state":"observed","zones":[]},analysis={"amd":{"phase":"accumulation"},"targets":{"observed_above":[level(3499.,5),level(3501.,5),level(3501.,60),level(3510.,60)],"observed_below":[level(3490.,15)]}},
            verdict="bullish structure",fundamentals={"bias":"mixed"},scanner={"status":"fresh"},charts={},previous_levels=[],snapshot=None,now=NOW)
        self.assertEqual([(t["slot"],t["level"]["price"],t["kind"]) for t in out["targets"]],[(1,3501.,"observed"),(2,3510.,"observed")])
        self.assertEqual(out["draws"][1]["level"]["price"],3490.)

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
