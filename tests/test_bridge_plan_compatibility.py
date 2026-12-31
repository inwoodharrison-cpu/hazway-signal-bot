"""Source-only MT5 plan compatibility; no orders, no sizing or feed calls."""
import json
import sqlite3
import time
import types
import unittest
from unittest.mock import patch
from scanner import book as B
from scanner import bridge_compatibility as C


def signal(mode="part", **extra):
    out={"status":"OPEN","side":"BUY","entry":2000.,"sl":1992.,"tp1":2016.,"tp2":2040.,
         "raw":json.dumps({"paper_v2":{"exit":mode},"private":"PRIVATE_ACCOUNT_X"}),"be80_bar":None}
    out.update(extra)
    return out


def auto(profile=None, **extra):
    out={"status":"OPEN","origin":"gold","sym":"XAUUSD","side":"BUY","entry":2000.,"stop":1992.,"target":2040.,
         "rr":5.,"trail":None,"lock":None,"manual_target":None,"partial_at":123. if profile else None,"partial_profile":profile}
    out.update(extra)
    return out


class Compatibility(unittest.TestCase):
    def test_volume_grid_no_sizing(self):
        self.assertEqual(C.split_volume(.01,.01,.01,100),"no_split_minimum")
        self.assertEqual(C.split_volume(.02,.01,.01,100),"equal_two_tickets")
        self.assertEqual(C.split_volume(.03,.01,.01,100),"unequal_two_tickets")
        self.assertEqual(C.split_volume(.015,.01,.01,100),"outside_volume_grid")
        self.assertEqual(C.split_volume(.02,.01,None,100),"unknown_specs")
        self.assertEqual(C.split_volume(float("nan"),.01,.01,100),"unknown_specs")
        self.assertEqual(C.split_volume(.02,True,.01,100),"unknown_specs")

    def test_signal_shape_and_missing_settings(self):
        self.assertEqual(C.signal_shape(signal()),"conditional_half_half_volume_unknown")
        self.assertEqual(C.signal_shape(signal("single",tp1=2040.)),"conditional_single_target_exit_settings_unknown")
        self.assertEqual(C.signal_shape(signal("eod",tp1=2040.)),"unsupported_signal_eod_not_serialized")
        self.assertEqual(C.signal_shape(signal(),be80_enabled=True),"unsupported_fixed_80pip_be")
        self.assertEqual(C.signal_shape(signal(status="TP1")),"existing_partial_not_new_wire")
        self.assertEqual(C.signal_shape(signal("part",tp1=2040.)),"unknown_plan")
        self.assertEqual(C.signal_shape(signal(raw="[]")),"unknown_plan")
        self.assertEqual(C.signal_shape(signal(side="SELL",entry=2000.,sl=2008.,tp1=1984.,tp2=1960.)),"conditional_half_half_volume_unknown")

    def test_auto_profiles_conflict_and_unknown(self):
        self.assertEqual(C.auto_shape(auto(B.GOLD_PARTIAL_PROFILE)),"unsupported_four_quarter_targets")
        self.assertEqual(C.auto_shape(auto(B.GOLD_PARTIAL_PROFILE_OLD)),"unsupported_three_unequal_targets")
        self.assertEqual(C.auto_shape(auto(B.GOLD_RUN_PROFILE)),"unsupported_forty_percent_and_uncapped_runner")
        self.assertEqual(C.auto_shape(auto("unknown_future_profile")),"unknown_partial_profile")
        self.assertEqual(C.auto_shape(auto(lock=3.)),"unsupported_profit_lock")
        self.assertEqual(C.auto_shape(auto(trail=10.)),"unsupported_uncapped_or_rule_exit")
        self.assertEqual(C.auto_shape(auto(rr=10.)),"unsupported_uncapped_or_rule_exit")
        self.assertEqual(C.auto_shape(auto(manual_target=2030.)),"unknown_manual_target_linkage")
        self.assertEqual(C.auto_shape(auto()),"conditional_fixed_target_no_paper_wire_link")

    def test_actual_readiness_endpoint_is_additive_and_public_safe(self):
        import server
        import training_center as TC
        from fastapi.testclient import TestClient
        con=sqlite3.connect(":memory:",check_same_thread=False)
        self.addCleanup(con.close)
        import datetime as dt
        from signal_tracking import VERSION as MID_VERSION
        now=time.time()
        con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,symbol TEXT,status TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,raw TEXT,be80_bar REAL,received TEXT,tracking_version TEXT)")
        a=signal();b=signal("eod",tp1=2040.)
        for i,r in enumerate((a,b)):
            fields=("status","side","entry","sl","tp1","tp2","raw","be80_bar")
            con.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(i+1,"XAUUSD",*(r[k] for k in fields),dt.datetime.fromtimestamp(now-120,dt.timezone.utc).isoformat(),MID_VERSION))
        con.execute("CREATE TABLE scanner_paper(id INTEGER PRIMARY KEY,status TEXT,origin TEXT,sym TEXT,side TEXT,entry REAL,stop REAL,target REAL,rr REAL,trail REAL,lock REAL,manual_target REAL,partial_at REAL,partial_profile TEXT,source TEXT,partial_be REAL,partial_tiers REAL,opened REAL,close_by REAL,best REAL,mark_at REAL)")
        r=auto(B.GOLD_PARTIAL_PROFILE,partial_at=now-60)
        con.execute("INSERT INTO scanner_paper VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(1,*r.values(),"oanda",1.,0.,now-120,now+3600,None,now-1))
        agents=types.SimpleNamespace(get_settings=lambda s:{"min_score":8},SCAN_TIMING={"last":{"at":now,"newest_confirmed_minute_age_s":1}},NEWS={},INTEL={},market_status=lambda:(True,""))
        roster={"roles":{"notifier":{"worker_state":"running","evidence":{"state":"connection verified"}}}}
        sc=types.SimpleNamespace(live_bridge=lambda now:{"login_hash":"PRIVATE_ACCOUNT_X","currency":"PRIVATE_CURRENCY","balance":98765.4321,"symbols":{"XAUUSD":{"bid":98765.4321}}})
        with patch.object(server,"db",return_value=con),patch.object(server,"SCANNER",sc),patch.object(server,"agents",agents),patch.object(server,"desk_roster",return_value=roster),patch.object(server,"shared_quote",return_value={"status":"STREAMING","streaming":True,"age_s":1}),patch.object(TC,"calendar_block",return_value=None),patch.object(server,"broker_display_enabled",return_value=False),patch.object(server,"SIGNAL_MODE","paper"),patch.dict("os.environ",{"HAZWAY_BE80":"0"}):
            client=TestClient(server.app)
            reply=client.get("/api/desk/readiness")
            with patch.dict(agents.SCAN_TIMING,{"last":{"at":now,"newest_confirmed_minute_age_s":120}}):
                stale=client.get("/api/desk/readiness").json()
            self.assertFalse(stale["ready"])
            self.assertFalse(next(x for x in stale["checks"] if x["name"]=="Confirmed scanner")["ok"])
            with patch.object(C,"report",side_effect=RuntimeError("test diagnostic failure")):
                unavailable=client.get("/api/desk/readiness")
        self.assertEqual(unavailable.status_code,200)
        self.assertTrue(unavailable.json()["ready"])
        self.assertEqual(unavailable.json()["mt5_plan_compatibility"]["state"],"unavailable")
        self.assertEqual([(x["name"],x["ok"]) for x in unavailable.json()["checks"]],[(x["name"],x["ok"]) for x in reply.json()["checks"]])
        self.assertEqual(reply.status_code,200)
        body=reply.json();self.assertTrue(body["ready"]);self.assertEqual(len(body["checks"]),7)
        c=body["mt5_plan_compatibility"]
        self.assertEqual(c["actual_execution_parity"],"not_verified")
        self.assertEqual(c["installed_ea_version"],"not_reported")
        self.assertEqual(c["broker_volume_specs"],"not_reported")
        self.assertEqual(c["terminal_receipt"],"fresh_report")
        self.assertEqual(c["signal_open_plans"]["shapes"],{"conditional_half_half_volume_unknown":1,"unsupported_signal_eod_not_serialized":1})
        self.assertEqual(c["auto_gold_open_plans"]["shapes"],{"unsupported_four_quarter_targets":1})
        contract=c["private_plan_contract"]
        self.assertFalse(contract["activation"])
        self.assertEqual(contract["wire_version"],"not_implemented")
        self.assertEqual(contract["signal_open"]["shapes"],{"described:source_geometry_and_exit_model_described":2})
        self.assertEqual(contract["auto_gold_open"]["shapes"],{"described:persisted_partial_profile_described":1})
        for secret in ("PRIVATE_ACCOUNT_X","PRIVATE_CURRENCY","98765.4321",'"entry":2000','"target":2040','"initial_stop"','"legs"','"r_ratio"'):
            self.assertNotIn(secret,reply.text)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0],2)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM scanner_paper").fetchone()[0],1)

    def test_unknown_tables_and_bounded_read(self):
        con=sqlite3.connect(":memory:");self.addCleanup(con.close)
        con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,symbol TEXT,status TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,raw TEXT,be80_bar REAL)")
        r=signal()
        vals=tuple(r[k] for k in ("status","side","entry","sl","tp1","tp2","raw","be80_bar"))
        for i in range(C.MAX_CASES+2):con.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?,?,?,?)",(i+1,"XAUUSD",*vals))
        s=types.SimpleNamespace(db=lambda:con)
        with patch.dict("os.environ",{"HAZWAY_BE80":"0"}):result=C.report(s,time.time())
        self.assertEqual(result["signal_open_plans"]["inspected"],C.MAX_CASES)
        self.assertEqual(result["signal_open_plans"]["uninspected"],2)
        self.assertIsNone(result["auto_gold_open_plans"]["open_count"])
        self.assertEqual(result["terminal_receipt"],"not_currently_verified")
        self.assertEqual(con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='scanner_paper'").fetchone()[0],0)

if __name__=="__main__":unittest.main()
