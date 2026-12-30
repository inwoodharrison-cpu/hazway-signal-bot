"""Unpublished price geometry is owner-only across direct desk report paths."""
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import server as S
import strategy_direct as SD
import precision_engine as PE
import timeframe_review as MTF
import trade_quality as TQ
import agents
from desk_market_projection import public_snapshot
from copy import deepcopy

PX=9876.54321
LEVELS={"entry":PX,"sl":PX,"tp1":PX,"tp2":PX,"price":PX,"swing_high":PX}
MT={"version":"mtf","1h_structure":{"direction":"BUY","alignment":"aligned","swing_high":PX},"aligned":3}
GATE={"state":"passed","checks":[{"name":"room","passed":True,"detail":str(PX)}],"entry_range":LEVELS}
PREC={"version":"precision","decision_at":123,"execution":{"state":"passed","assumed_entry":PX},"variants":{"a":LEVELS}}
QUALITY={"policy":{"min_pips":60},"loss_reviews":[{"signal_id":4,"state":"complete","original":dict(LEVELS,side="BUY"),"alternatives":{"80":{"status":"SL","rr1":1.2}}}]}
PREC_REPORT={"candidates":3,"paired":{"foo":{"matched":1}},"recent":[{"strategy":"Gold","state":"held","evidence":PREC,"outcomes":{"a":{"R":1.2,"status":"TP2","tp1":True,"entry":PX}}}]}
RECENT=[{"signal":dict(LEVELS,strat="Gold",side="BUY",tf=5,time=123),"state":"rejected","signal_id":None,"mandatory":{"verified":True,"timeframe_review":MT,"structure_gate":GATE},"telegram_private_id":43210,"telegram_group_id":43211,"delivery":[{"channel":"group","state":"sent","request_ms":50}]}]
COMPARISON={"direct_published":1,"pending":3,"post_upgrade_trade_audit":[dict(LEVELS,signal_id=4,outcome={"R":2,"entry":PX})],
    "structure_gate":{"counts":{"passed":1},"reasons":{str(PX):1}},"rejection_benchmark":{"groups":{str(PX):{"recorded_holds":2}}}}
INTEL={"timeframe_review":MT,"structure_gate":GATE,"precision_entry":PREC,
       "structure":{"tfs":{"H1":{"trend":"UP","swing_high":PX}},"bias":"BULLISH"},
       "liquidity":{"levels":[LEVELS],"sweeps":[LEVELS]},"smc":{"zones":[{"top":PX}]}}

class DeskExecutionPrivacy(unittest.TestCase):
    def test_routes_keep_counts_and_checks_without_candidate_prices(self):
        before=deepcopy((RECENT,COMPARISON,PREC_REPORT,QUALITY,INTEL))
        with patch.object(SD,"recent",return_value=RECENT),patch.object(SD,"report",return_value=COMPARISON),patch.object(PE,"report",return_value=PREC_REPORT),patch.object(TQ,"report",return_value=QUALITY),patch.object(MTF,"report",return_value={"published":2}),patch.object(agents,"INTEL",INTEL):
            c=TestClient(S.app)
            routes=("/api/desk/strategy-direct","/api/desk/timeframes","/api/desk/precision","/api/desk/quality")
            for display,owner in ((True,False),(False,True),(True,True)):
                with patch.object(S,"broker_display_enabled",return_value=display),patch.object(S,"broker_authorized",return_value=owner):
                    results=[c.get(r) for r in routes]
                    for r in results:
                        self.assertEqual(r.status_code,200)
                        self.assertEqual(r.headers["Cache-Control"],"private, no-store")
                        self.assertEqual(r.headers["Vary"],"Cookie")
                        self.assertEqual(str(PX) in r.text,display and owner)
                    a,b,p,q=(r.json() for r in results)
                    self.assertEqual(a["comparison"]["pending"],3)
                    self.assertEqual(b["comparison"]["published"],2)
                    self.assertEqual(p["paired"]["foo"]["matched"],1)
                    self.assertEqual(q["loss_reviews"][0]["alternatives"]["80"]["status"],"SL")
                    self.assertEqual("telegram_private_id" in a["recent"][0],display and owner)
        self.assertEqual((RECENT,COMPARISON,PREC_REPORT,QUALITY,INTEL),before)

    def test_health_public_status_does_not_disclose_storage_path(self):
        import go_live
        with patch.object(go_live,"public_status",return_value={}), patch.object(S,"db_health",return_value={"path":"/private-db-sentinel","persistent":True,"kill_token_set":True}):
            c=TestClient(S.app)
            for owner in (False,True):
                with patch.object(S,"broker_authorized",return_value=owner):
                    r=c.get("/health")
                    self.assertTrue(r.json()["ok"])
                    self.assertTrue(r.json()["db_persistent"])
                    self.assertEqual(r.json()["db_path"],"/private-db-sentinel" if owner else None)
                    self.assertEqual(r.headers["Vary"],"Cookie")

    def test_state_and_terminal_public_snapshot_keep_existing_public_signal(self):
        published={"entry":123.456,"side":"SELL","raw":str(PX),"tg_private_id":12345,"raw_council":{"verdict":"TAKE","private_level":PX}}
        raw={"intel":INTEL,"strategy_direct":{"enabled":True,"recent":RECENT},"waiting":[dict(LEVELS,side="BUY",strat="Gold")],
            "signals":[published],"agents":{"liquidity":{"status":"ok","note":f"liquidity above {PX}"}},
            "agent_log":{"smc":[{"status":"ok","note":f"zone {PX}"}]}}
        result=public_snapshot(raw)
        import json
        s=json.dumps(result)
        self.assertNotIn(str(PX),s)
        self.assertEqual(result["signals"],[{"entry":123.456,"side":"SELL","raw":None,"tg_private_id":None,"raw_council":{"verdict":"TAKE"}}])
        self.assertEqual(result["intel"]["structure"]["tfs"]["H1"]["trend"],"UP")
        self.assertEqual(result["intel"]["liquidity"]["level_count"],1)
        self.assertEqual(result["intel"]["smc"]["zone_count"],1)
        self.assertEqual(result["waiting"][0]["strat"],"Gold")
        self.assertTrue(result["strategy_direct"]["recent"][0]["mandatory"]["verified"])

if __name__=="__main__":unittest.main()
