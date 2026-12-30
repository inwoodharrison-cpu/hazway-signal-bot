"""Standalone DEMO lot-grid preflight, never an order or sizing recommendation."""
import copy
import re
import unittest
from pathlib import Path
from mt5 import plan_preflight as P

ROOT=Path(__file__).resolve().parents[1]
MQL=ROOT/"mt5"/"Hazway_Demo_Plan_Preflight_v1.mq5"
EA=ROOT/"mt5"/"Hazway_Bridge_EA.mq5"
QUARTERS=["0.25"]*4


class Grid(unittest.TestCase):
    def split(self,total,fractions,kinds=None,minimum="0.01",maximum="100",step="0.01"):
        if kinds is None:kinds=["target"]*len(fractions)
        return P.allocate(total,minimum,maximum,step,kinds,fractions)

    def reject(self,result,reason):
        self.assertEqual(result["state"],reason)
        self.assertIsNone(result["legs"])
        self.assertFalse(result["activation"])
        self.assertEqual(result["wire_version"],"not_implemented")

    def test_quarters_hypothetical_not_a_recommendation(self):
        self.reject(self.split("0.01",QUARTERS),"fraction_not_representable")
        self.reject(self.split("0.05",QUARTERS),"fraction_not_representable")
        good=self.split("0.04",QUARTERS)
        self.assertEqual(good["state"],"volume_only_representable")
        self.assertFalse(good["activation"])
        self.assertEqual(good["wire_version"],"not_implemented")
        self.assertEqual([x["steps"] for x in good["legs"]],[1,1,1,1])
        self.assertEqual([x["volume"] for x in good["legs"]],["0.01000000"]*4)
        # Even exact shares can be below the actual minimum.
        self.reject(self.split("0.04",QUARTERS,minimum="0.02"),"leg_outside_grid")

    def test_unequal_targets_and_uncapped_runner(self):
        three=self.split("0.10",["0.40","0.40","0.20"])
        self.assertEqual([x["steps"] for x in three["legs"]],[4,4,2])
        self.assertEqual([x["fraction"] for x in three["legs"]],["0.40","0.40","0.20"])
        runner=self.split("0.10",["0.4","0.6"],["target","runner"])
        self.assertEqual([x["kind"] for x in runner["legs"]],["target","runner"])
        self.assertEqual([x["volume"] for x in runner["legs"]],["0.04000000","0.06000000"])
        self.reject(self.split("0.1",["0.4","0.6"],["runner","target"]),"invalid_legs")
        self.reject(self.split("0.1",["0.4","0.6"],["runner","runner"]),"invalid_legs")

    def test_reject_bad_decimal_specs_and_grid(self):
        for invalid in (None,True,0.01,"","NaN","inf","+0.01","-0.01","0.01 ",".01",
                        "1e-2","0.000000001","1000000.00000001","0","1.","０.０１"):
            with self.subTest(value=invalid):
                self.reject(self.split("0.04",QUARTERS,step=invalid),"invalid_specs_or_total")
        for minimum,maximum,step in [("0.015","100","0.01"),("0.01","100.005","0.01"),
                                      ("1","0.1","0.01")]:
            self.reject(self.split("0.04",QUARTERS,minimum=minimum,maximum=maximum,step=step),"invalid_spec_grid")
        for total,minimum,maximum,step in [("0.01","0.02","100","0.01"),
                                             ("0.11","0.01","0.1","0.01"),
                                             ("0.045","0.01","100","0.01")]:
            self.reject(self.split(total,QUARTERS,minimum=minimum,maximum=maximum,step=step),"outside_total_grid")

    def test_bad_fraction_set_never_returns_partial_allocation(self):
        for fractions,kinds,reason in [
            (["0.25","0.25"],["target","target"],"fraction_sum_not_one"),
            (["0.7","0.4"],["target","target"],"fraction_sum_not_one"),
            (["1","0"],["target","target"],"invalid_legs"),
            (["0.5",0.5],["target","target"],"invalid_legs"),
            (["0.5","0.5"],["target"],"invalid_legs"),
            (["1"],["unknown"],"invalid_legs"),
            (["0.5","0.5"],["runner","target"],"invalid_legs"),
            (["0.1"]*10,["target"]*10,"invalid_legs")]:
            self.reject(self.split("0.10",fractions,kinds),reason)

    def test_reduced_integer_arithmetic_large_exact_grid(self):
        result=self.split("1000000",["0.33333333","0.33333333","0.33333334"],
                          minimum="0.00000001",maximum="1000000",step="0.00000001")
        self.assertEqual(result["state"],"volume_only_representable")
        self.assertEqual([x["steps"] for x in result["legs"]],[33333333000000,33333333000000,33333334000000])
        self.assertEqual(sum(x["steps"] for x in result["legs"]),100000000000000)



def explicit_plan():
    return {"version":P.PLAN_VERSION,"source_book":"auto","source_policy":P.AUTO_LEGACY,
            "source_version":P.AUTO_LEGACY,"state":"described","side":"BUY",
            "entry":"2000.00","initial_stop":"1990.00","recorded_effective_stop":"1990.00",
            "early_be":{"mode":"none"},
            "legs":[{"kind":"target","fraction":"0.4","target":"2010.00","filled":False},
                    {"kind":"target","fraction":"0.4","target":"2020.00","filled":False},
                    {"kind":"target","fraction":"0.2","target":"2030.00","filled":False}],
            "be":{"mode":"after_target","after_leg":1,"to":"entry"},"trail":{"mode":"none"},
            "profit_lock":{"mode":"none"},"deadline":{"mode":"utc_deadline","at":"1798614000"},
            "uncapped_runner":False,"partial_tiers_already_filled":0,
            "activation":False,"wire_version":"not_implemented"}


class ExplicitPlan(unittest.TestCase):
    def run_plan(self,plan):
        return P.preflight_plan(plan,"0.10","0.01","100","0.01")

    def test_preserve_targets_and_flags_and_leave_frozen_plan_unchanged(self):
        plan=explicit_plan(); prior=copy.deepcopy(plan)
        result=self.run_plan(plan)
        self.assertEqual(result["state"],"volume_only_representable")
        self.assertEqual(plan,prior)
        self.assertEqual([(x["kind"],x["fraction"],x["target"]) for x in result["legs"]],
                         [("target","0.4","2010.00"),("target","0.4","2020.00"),("target","0.2","2030.00")])
        self.assertEqual([x["steps"] for x in result["legs"]],[4,4,2])
        self.assertNotIn("be",result)
        self.assertFalse(result["activation"])

    def test_exact_price_text_and_recorded_exit_state(self):
        p=explicit_plan()
        p["legs"][-1]["target"]="2031.8400000000001"
        self.assertEqual(self.run_plan(p)["legs"][-1]["target"],"2031.8400000000001")
        for change in ({"recorded_effective_stop":None},{"recorded_effective_stop":"2000.00"},
                       {"early_be":None},{"early_be":{"mode":"fixed_distance"}},{"early_be":{"mode":"unknown"}},
                       {"profit_lock":{"mode":"after_gain"}},{"profit_lock":None}):
            with self.subTest(change=change):
                got=self.run_plan(dict(p,**change))
                self.assertEqual(got["state"],"unsupported_recorded_exit_state")
                self.assertIsNone(got["legs"])
        self.assertEqual(self.run_plan(dict(p,early_be={"mode":"disabled"}))["state"],"volume_only_representable")
        for target in ("2031.84000000000010001","1e4","+2030","0","NaN"):
            bad=copy.deepcopy(p);bad["legs"][-1]["target"]=target
            self.assertEqual(self.run_plan(bad)["state"],"invalid_legs")

    def test_unknown_unsupported_or_already_partial_never_allocated(self):
        p=explicit_plan()
        for change in ({"state":"unknown"},{"state":"unsupported"},{"activation":True},{"wire_version":"v1"},
                       {"partial_tiers_already_filled":1},{"partial_tiers_already_filled":None},
                       {"uncapped_runner":True},{"side":"unknown"},{"version":"other"}):
            result=self.run_plan(dict(p,**change))
            self.assertEqual(result["state"],"plan_unknown")
            self.assertIsNone(result["legs"])
        for bad in ([{"kind":"target","fraction":"1","target":None,"filled":False}],
                    [{"kind":"runner","fraction":"1","target":"2020.00","filled":False}],
                    [{"kind":"target","fraction":"1"}],
                    [dict(p["legs"][0],filled=True)]+p["legs"][1:],
                    [dict(p["legs"][0],filled=None)]+p["legs"][1:]):
            result=self.run_plan(dict(p,legs=bad))
            self.assertEqual(result["state"],"invalid_legs")
            self.assertIsNone(result["legs"])
        runner=dict(p,source_version="gold-40-run-trail-v1",source_policy="gold-40-run-trail-v1",
                    state="unsupported",uncapped_runner=True,
                    legs=[{"kind":"target","fraction":"0.4","target":"2010","filled":False},
                          {"kind":"runner","fraction":"0.6","target":None,"filled":False}])
        self.assertEqual(self.run_plan(runner)["state"],"plan_unknown")
        # Even a falsely described runner cannot pass this source adapter.
        runner["state"]="described";runner["uncapped_runner"]=False
        self.assertEqual(self.run_plan(runner)["state"],"invalid_legs")

    def test_source_profile_fraction_and_target_geometry_require_exact_shape(self):
        p=explicit_plan()
        for change in ({"source_version":None},{"source_version":"future"},
                       {"source_policy":P.AUTO_QUARTER},
                       {"legs":[dict(leg,fraction=f) for leg,f in zip(p["legs"],("0.5","0.4","0.1"))]}):
            got=self.run_plan(dict(p,**change))
            self.assertEqual(got["state"],"invalid_source_profile")
            self.assertIsNone(got["legs"])
        bad=copy.deepcopy(p);bad["legs"][0]["target"]="1990"
        self.assertEqual(self.run_plan(bad)["state"],"invalid_target_geometry")
        bad=copy.deepcopy(p);bad["legs"][1]["target"]="2010"
        self.assertEqual(self.run_plan(bad)["state"],"invalid_target_geometry")
        signal=dict(p,source_book="signal",source_version=P.SIGNAL_VERSION,source_policy="part",
            legs=[{"kind":"target","fraction":"0.5","target":"2020","filled":False},
                  {"kind":"target","fraction":"0.5","target":"2050","filled":False}])
        self.assertEqual([x["steps"] for x in self.run_plan(signal)["legs"]],[5,5])
        signal["source_version"]="post-publication-minute-v1"
        self.assertEqual(self.run_plan(signal)["state"],"invalid_source_profile")
        quarter=dict(p,source_version=P.AUTO_QUARTER,source_policy=P.AUTO_QUARTER,
                         legs=[{"kind":"target","fraction":"0.25","target":str(2010+10*i),"filled":False} for i in range(4)])
        self.assertEqual(P.preflight_plan(quarter,"0.04","0.01","100","0.01")["state"],"volume_only_representable")
        self.assertEqual(P.preflight_plan(quarter,"0.05","0.01","100","0.01")["state"],"fraction_not_representable")


class MQLSourceContracts(unittest.TestCase):
    def test_standalone_demo_guard_no_execution_or_bridge_wiring(self):
        src=MQL.read_text()
        start=src.split("void OnStart()",1)[1]
        self.assertIn("AccountInfoInteger(ACCOUNT_TRADE_MODE)!=ACCOUNT_TRADE_MODE_DEMO",start)
        self.assertLess(start.index("ACCOUNT_TRADE_MODE_DEMO"),start.index("Allocate("))
        self.assertNotRegex(src,r"(?im)^\s*#include\b")
        self.assertNotRegex(src,r"(?i)\b(?:OrderSend(?:Async)?|PositionClose|PositionModify|OrderModify|OrderDelete|WebRequest|FileOpen|FileWrite|SymbolInfoDouble|OrderCalcProfit|OrderCalcMargin)\s*\(")
        self.assertNotRegex(src,r"\bCTrade\b|\btrade\.|\binput\s+double\b")
        ea=EA.read_text()
        self.assertRegex(ea,r'#property version\s+"1.28"')
        self.assertNotIn("Hazway_Demo_Plan_Preflight",ea)
        self.assertNotIn(P.VERSION,ea)
        self.assertRegex(ea,r"InpAllowRealAccount\s*=\s*false")

    def test_exact_integer_algorithm_and_reject_no_fallback(self):
        src=MQL.read_text()
        self.assertIn("#define HZPF_SCALE 100000000",src)
        self.assertIn("#define HZPF_MAX_WHOLE 1000000",src)
        self.assertIn("if(sum!=HZPF_SCALE)",src)
        self.assertIn("long common=Gcd(f[i],HZPF_SCALE)",src)
        self.assertIn("if(steps%den!=0)",src)
        self.assertIn("ns[i]=(steps/den)*num",src)
        self.assertIn("if(allocated!=steps)",src)
        self.assertIn('if(result!="volume_only_representable") return;',src)
        self.assertNotRegex(src,r"\b(?:NormalizeDouble|MathRound|MathFloor|StringToDouble)\s*\(")
        self.assertIn("ArrayResize(volumes,0);ArrayResize(leg_steps,0)",src)
        self.assertIn('if(!SplitInput(InpLegKinds,kinds) || !SplitInput(InpLegFractions,fractions))',src)


if __name__=="__main__":
    unittest.main()
