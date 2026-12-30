"""Report-only point-in-time signal and warm-up audit on an authorized closed M1 file.

Public concept reference: Freqtrade lookahead-analysis / recursive-analysis.
No third-party code, no book writes, no promotion. Tests geometry, not returns.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from tools.gold_entry_replay import load, aggregate
import paper_lineup as PL
import strategies as SG

FIELDS = ("time", "side", "entry", "sl", "tp1", "tp2", "risk_pips")
def signature(s):
    return tuple(s[k] for k in FIELDS)

def geometry(sigs, start, end):
    return Counter(signature(s) for s in sigs if start <= s["time"] <= end)

def compare(before, after):
    return {"missing": sum((before-after).values()), "extra_or_changed":sum((after-before).values())}

def inspect_strategy(name, bars, signal_fn=SG.signals, cuts=(.55,.75,.9), short=1000, long=3000, tail=200, entry="market"):
    """Compare unchanged timestamp/levels, retaining distinct duplicate counts."""
    n=len(bars)
    out={"name":name,"entry":entry,"prefix_checks":[], "warmup_checks":[]}
    if n < long+tail:
        return {**out,"status":"insufficient_history"}
    try:
        full=signal_fn(name,bars,entry)
        for frac in cuts:
            i=int(n*frac)
            if i<long or i>=n: continue
            prefix=bars[:i]
            end=prefix[-1]["time"]
            # Ordinary market signals carry close-of-confirmation bar start.
            # A fib limit that is stopped on the fill candle must not backdate
            # to an earlier bar; this comparison deliberately catches that.
            expected=geometry(full,prefix[0]["time"],end)
            actual=geometry(signal_fn(name,prefix,entry),prefix[0]["time"],end)
            out["prefix_checks"].append({"cutoff":int(end)+300,"expected":sum(expected.values()),"actual":sum(actual.values()),**compare(expected,actual)})
            a,b=prefix[-long:],prefix[-short:]
            start=prefix[-tail]["time"]
            left=geometry(signal_fn(name,a,entry),start,end)
            right=geometry(signal_fn(name,b,entry),start,end)
            out["warmup_checks"].append({"cutoff":int(end)+300,"long_bars":len(a),"short_bars":len(b),"long_count":sum(left.values()),"short_count":sum(right.values()),**compare(left,right)})
        out["status"]="checked" if out["prefix_checks"] else "insufficient_history"
        out["signals_total"]=len(full)
    except (Exception,) as e:
        # Do not mask computation failures as an absence of signals.
        out["status"]="error"
        out["error_type"]=type(e).__name__
    return out

def universe():
    roster=list(dict.fromkeys(PL.FOCUS+list(PL.CORE)+PL.COMMON+PL.LONDON_ORB+[n for ns in PL.PRIORITY.values() for n in ns]))
    return roster

def run(path):
    a=load(path)
    arr=aggregate(a,5)
    bars=[dict(time=int(t),open=float(o),high=float(h),low=float(l),close=float(c),vol=float(v)) for t,o,h,l,c,v in arr]
    # Use a bounded recent slice and declared cutoffs. No claim of all market regimes.
    bars=bars[-7200:]
    out=[]
    for name in universe():
        if name not in SG.ALL:
            out.append({"name":name,"entry":"market","status":"not_registered_in_static_lineup"})
            continue
        out.append(inspect_strategy(name,bars))
    # Legacy Fib paths are exploratory and not eligible for Strategy Direct.
    for name in ("Donchian breakout 15m (20)","EMA pullback 15m (21/55)"):
        if name in SG.ALL:
            out.append(inspect_strategy(name,bars,entry="fib618"))
    return {"schema":"signal-causal-warmup-v1","scope":"Report-only reused M1 dataset; closed complete five-minute aggregation, no P&L, no promotion. Same timestamp and geometry compared on prefixes; recent tail compared with 1000 vs 3000 bar warm-ups. A finite sample is not proof of no lookahead.","source_rows":len(a),"sample_bars":len(bars),"sample_start":bars[0]["time"],"sample_end":bars[-1]["time"]+300,"results":out}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    args=p.parse_args()
    print(json.dumps(run(Path(args.source)),indent=2,allow_nan=False))
if __name__=="__main__":
    main()
