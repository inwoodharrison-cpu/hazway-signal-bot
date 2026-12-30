"""Aggregate-only audit on a user-authorized historical M1 file.

For comparison across source versions, run this script with the corresponding
repository root on sys.path, e.g. copy this script to that checkout's tools/.
Never prints raw prices, signals, entry or exit records. Reused sample, not
an independent holdout, broker-fill simulation, or portfolio.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("m1_json",type=Path);p.add_argument("--mode",choices=("generic","dappa"),default="generic")
    args=p.parse_args()
    from strong_policy import closed_minutes,complete_fives
    import strategies as SG
    raw=json.loads(args.m1_json.read_text());asof=max(x["time"] for x in raw)+60
    m=closed_minutes(raw,asof);c=complete_fives(m)
    print(json.dumps({"m1":len(m),"complete_m5":len(c),"scope":"Reused, OHLC-only; Dappa's missing-volume fallback is unit weights, not executed flow; correlated candidates, descriptive."}))
    if args.mode=="dappa":
        for name in list(SG.DAPPA_LINEUP)[:3]:
            sigs=SG.signals(name,c,"market")
            rs=[s["own_R"] for s in sigs if isinstance(s.get("own_R"),(float,int)) and not isinstance(s.get("own_R"),bool) and math.isfinite(s["own_R"])]
            print(json.dumps({"variant":name,"emitted":len(sigs),"numeric_outcomes":len(rs),"sum_R":round(sum(rs),3) if rs else None,
                              "outcome_states":dict(collections.Counter(s.get("own_exit_status","legacy_unverified") for s in sigs))}))
    else:
        import agents
        from generic_exit_shadow import Tape
        tape=Tape(c,300,asof)
        for name in ("London breakout 5m (Asia range)","S/D zone rejection 5m (1h zones)","Hazway SDP 5m (swing 5)","Liquidity sweep 5m","Donchian breakout 15m (20)"):
            if name not in SG.ALL:
                print(json.dumps({"name":name,"status":"unregistered"}));continue
            sigs=SG.signals(name,c,"market");legacy=agents.sim(c,sigs);r=tape.report(sigs)
            print(json.dumps({"name":name,"candidates":len(sigs),"legacy_numeric":len(legacy),"legacy_total_R":round(sum(x[0] for x in legacy),3),
                "shadow_resolved":r["resolved"],"shadow_unresolved":r["unresolved"],"shadow_resolved_total_R":r["resolved_total_R"],"statuses":r["statuses"]}))
if __name__=="__main__":main()
