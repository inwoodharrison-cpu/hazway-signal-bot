"""Private source plan contract; no broker, no wire activation or sizing."""
import datetime as dt
import json
import unittest
from unittest.mock import patch
from scanner import book as B
from scanner import paper_plan_contract as P
from signal_tracking import VERSION as MID_VERSION
from paper_v2 import eod_for

NOW=1798614000
OPENED=NOW-120
RECEIVED=dt.datetime.fromtimestamp(OPENED,dt.timezone.utc).isoformat()

def signal(mode="part",**extra):
    row={"symbol":"XAUUSD","status":"OPEN","side":"BUY","entry":2000.,"sl":1992.,"tp1":2016.,"tp2":2040.,
         "raw":json.dumps({"paper_v2":{"exit":mode}}),"received":RECEIVED,"tracking_version":MID_VERSION,"be80_bar":None}
    row.update(extra)
    return row

def auto(profile=B.GOLD_PARTIAL_PROFILE,**extra):
    row={"sym":"XAUUSD","origin":"gold","source":"oanda","status":"OPEN","side":"BUY","entry":2000.,"stop":1992.,
         "target":2040.,"partial_at":OPENED+1,"partial_profile":profile,"partial_be":1.0,"partial_tiers":0.0,
         "opened":OPENED,"close_by":NOW+3600,"trail":None,"lock":None,"manual_target":None,"best":None,"mark_at":NOW-1}
    row.update(extra)
    return row

def parts(p,total,minimum="0.01",maximum="10",step="0.01"):
    return P.partition_volume(p,total=total,minimum=minimum,maximum=maximum,step=step)

class Contract(unittest.TestCase):
    def test_exact_quarter_plan_and_step_partition(self):
        p=P.auto_plan(auto(),now=NOW)
        self.assertEqual(p["state"],"described")
        self.assertFalse(p["activation"])
        self.assertEqual(p["wire_version"],"not_implemented")
        self.assertEqual(p["wire_v1_support"],"unsupported")
        self.assertEqual([x["fraction"] for x in p["legs"]],["0.25"]*4)
        self.assertEqual([x["target"] for x in p["legs"]],["2008","2016","2024","2032"])
        self.assertEqual(p["be"],{"mode":"after_target","after_leg":1,"to":"entry"})
        self.assertEqual(p["recorded_effective_stop"],"1992")
        self.assertEqual([x["target"] for x in p["legs"]],[P._str(t["price"]) for t in B.partial_info(auto())["targets"]])
        self.assertEqual(parts(p,"0.01")["state"],"rejected")
        r=parts(p,"0.04");self.assertEqual(r["leg_step_units"],[1,1,1,1]);self.assertFalse(r["activation"])
        self.assertEqual(parts(p,"0.05")["reason"],"nonintegral_exact_fraction")
        self.assertEqual(parts(p,"0.04",minimum="0.02")["reason"],"leg_outside_broker_volume_bounds")
        self.assertEqual(parts(p,"0.04",maximum="0.03")["reason"],"total_outside_volume_grid")
        self.assertEqual(parts(p,"0.04",step=None)["state"],"rejected")

    def test_old_three_tier_and_runner_explicit(self):
        a=P.auto_plan(auto(B.GOLD_PARTIAL_PROFILE_OLD),now=NOW)
        self.assertEqual(a["state"],"described")
        self.assertEqual([x["fraction"] for x in a["legs"]],["0.4","0.4","0.2"])
        self.assertEqual([x["target"] for x in a["legs"]],["2008","2016","2024"])
        self.assertEqual(parts(a,"0.05")["leg_step_units"],[2,2,1])
        self.assertEqual(parts(a,"0.04")["state"],"rejected")
        b=P.auto_plan(auto(B.GOLD_RUN_PROFILE,trail=10.,partial_tiers=1.),now=NOW)
        self.assertEqual(b["state"],"unsupported")
        self.assertTrue(b["uncapped_runner"])
        self.assertEqual(b["legs"][0]["fraction"],"0.4")
        self.assertTrue(b["legs"][0]["filled"])
        self.assertEqual(b["legs"][1],{"kind":"runner","fraction":"0.6","target":None,"r_ratio":None,"filled":False})
        self.assertEqual(b["trail"],{"mode":"distance","distance":"10"})
        self.assertEqual(b["recorded_effective_stop"],"2000")
        self.assertEqual(parts(b,"0.05")["reason"],"source_plan_not_described")

    def test_exact_stored_signal_targets_and_eod(self):
        p=P.signal_plan(signal(),now=NOW,be80_enabled=False)
        self.assertEqual(p["state"],"described")
        self.assertEqual(p["source_version"],MID_VERSION)
        self.assertEqual([x["target"] for x in p["legs"]],["2016","2040"])
        self.assertEqual([x["fraction"] for x in p["legs"]],["0.5","0.5"])
        self.assertEqual(p["legs"][1]["r_ratio"],{"n":"5","d":"1"})
        self.assertEqual(parts(p,"0.03")["state"],"rejected")
        self.assertEqual(parts(p,"0.02")["leg_step_units"],[1,1])
        single=P.signal_plan(signal("single",tp1=2040.),now=NOW,be80_enabled=False)
        self.assertEqual(single["legs"][0]["fraction"],"1")
        self.assertEqual(single["be"],{"mode":"none"})
        eod=P.signal_plan(signal("eod",tp1=2040.),now=NOW,be80_enabled=False)
        self.assertEqual(eod["deadline"]["at"],str(eod_for(OPENED//60*60+60)))
        self.assertEqual(eod["wire_v1_support"],"unsupported")
        sell=P.signal_plan(signal(side="SELL",sl=2008.,tp1=1984.,tp2=1960.),now=NOW,be80_enabled=False)
        self.assertEqual([x["target"] for x in sell["legs"]],["1984","1960"])

    def test_unknown_legacy_future_and_existing_never_partition(self):
        for row in (signal(tracking_version=None),signal(tracking_version="post-publication-minute-v1"),signal(received="2099-01-01T00:00:00+00:00"),signal(raw="[]"),signal("part",tp1=2040.),signal(raw="{")):
            p=P.signal_plan(row,now=NOW,be80_enabled=False)
            self.assertEqual(p["state"],"unknown")
            self.assertEqual(parts(p,"0.04")["state"],"rejected")
        self.assertEqual(P.signal_plan(signal(),now=NOW,be80_enabled=None)["state"],"unknown")
        self.assertEqual(P.signal_plan(signal(),now=NOW,be80_enabled=True)["state"],"unsupported")
        self.assertEqual(P.signal_plan(signal(status="TP1"),now=NOW,be80_enabled=False)["state"],"unsupported")
        for row in (auto("owner-override"),auto("future-profile"),auto(opened=NOW+1),auto(partial_be=None),auto(partial_at=NOW+1)):
            self.assertEqual(P.auto_plan(row,now=NOW)["state"],"unknown")
        self.assertEqual(P.auto_plan(auto(partial_tiers=1.),now=NOW)["state"],"unsupported")
        self.assertEqual(P.auto_plan(auto(lock=3.),now=NOW)["state"],"unsupported")
        # The nonpartial display uses large "no target" labels, but tracker
        # still stores finite target; no uncapped runner is manufactured.
        fixed=P.auto_plan(auto(None,partial_at=None,trail=10.),now=NOW)
        self.assertEqual(fixed["state"],"unknown")
        self.assertFalse(fixed["uncapped_runner"])
        self.assertEqual(fixed["legs"][0]["target"],"2040")

    def test_recorded_stop_clock_and_actual_float_targets(self):
        # Actual float implementation can yield an extra binary representation
        # digit; preserve the exact round-trip decimal, never tick-round it.
        row=auto(stop=1992.04)
        p=P.auto_plan(row,now=NOW)
        self.assertEqual(p["state"],"described")
        self.assertEqual([l["target"] for l in p["legs"]],[P._str(t["price"]) for t in B.partial_info(row)["targets"]])
        self.assertEqual(p["legs"][-1]["target"],"2031.8400000000001")
        self.assertEqual(P.auto_plan(auto(trail=10.,best=2012.,mark_at=NOW-301),now=NOW)["state"],"unknown")
        moved=P.auto_plan(auto(trail=10.,best=2012.),now=NOW)
        self.assertEqual(moved["initial_stop"],"1992")
        self.assertEqual(moved["recorded_effective_stop"],"2002")
        self.assertEqual(moved["reason"],"recorded_stop_already_adjusted")
        self.assertEqual(parts(moved,"0.04")["state"],"rejected")
        self.assertEqual(P.auto_plan(auto(trail=10.,mark_at=None),now=NOW)["reason"],"dynamic_stop_watermark_stale_or_missing")
        with patch.object(B,"partial_info",return_value={"tiers":0,"targets":[]}):
            self.assertEqual(P.auto_plan(auto(),now=NOW)["state"],"unknown")

    def test_corrupted_source_fraction_and_geometry_fail_closed(self):
        p=P.auto_plan(auto(),now=NOW)
        p["legs"][0]["fraction"]="0.5";p["legs"][1]["fraction"]="0.1";p["legs"][2]["fraction"]="0.2";p["legs"][3]["fraction"]="0.2"
        self.assertEqual(parts(p,"0.10")["state"],"rejected")
        p=P.auto_plan(auto(),now=NOW);p["legs"][0]["target"]="1990"
        self.assertEqual(parts(p,"0.04")["reason"],"invalid_target_geometry")
        p=P.auto_plan(auto(),now=NOW)
        self.assertEqual(parts(p,"0.0400000001")["state"],"rejected")
        self.assertEqual(parts(p,"1e-1000000")["state"],"rejected")
        self.assertEqual(parts(p,True)["state"],"rejected")

if __name__=="__main__":unittest.main()
