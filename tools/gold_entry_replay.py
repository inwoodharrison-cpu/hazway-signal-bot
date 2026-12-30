"""Exploratory timing comparison on the owner's mid-only M1 file.

Includes a fixed intraday breakout-direction proxy and the SDP Levels zone component, NOT the existing H4/D1
rules (those require multi-year data and >220 daily bars). All alternatives
use the same point-in-time zone, 60–100 pip structural stop; compare 2R or 300-pip exits.
Inputs lack verified bid/ask/calendar, so results cannot clear real trading.
Run: python -m tools.gold_entry_replay /path/to/m1.json
"""
import datetime as dt
import json
import math
import sys
from zoneinfo import ZoneInfo
import numpy as np
from scanner import goldrules as R
from scanner import book as B
from scanner import sdp_entry_research as SDP

UK=ZoneInfo("Europe/London")
SPREAD=.35
SLIPPAGE=.05
HOLD=12*3600
VARIANTS=("legacy_retest",)+R.ENTRY_VARIANTS+SDP.VARIANTS
STOP_MODELS=("structural","fixed_60","fixed_80","fixed_100")
TARGETS=("2R","300_pips")


def load(path):
    d=json.load(open(path))
    a=np.array([[x[k] for k in ("time","open","high","low","close","volume")] for x in d],float)
    if len(a)<10000 or not np.isfinite(a).all() or not (np.diff(a[:,0])>0).all():
        raise ValueError("invalid ordered M1 data")
    if not ((a[:,0]%60==0)&(a[:,3]>0)&(a[:,3]<=a[:,1])&(a[:,3]<=a[:,4])&(a[:,2]>=a[:,1])&(a[:,2]>=a[:,4])).all():
        raise ValueError("bad OHLC")
    return a


def aggregate(a,minutes=15):
    sec=minutes*60
    k=a[:,0]//sec
    i=np.flatnonzero(np.r_[True,k[1:]!=k[:-1]])
    e=np.r_[i[1:],len(a)]
    rows=[]
    for x,y in zip(i,e):
        # Missing observations never get interpolated.
        if y-x!=minutes or a[x,0]%sec or a[y-1,0]!=a[x,0]+sec-60: continue
        rows.append((a[x,0],a[x,1],max(a[x:y,2]),min(a[x:y,3]),a[y-1,4],sum(a[x:y,5])))
    return np.array(rows,float)


def seeds(b):
    t,o,h,l,c=b[:,:5].T
    atr=R.atr(h,l,c); ema=R.ema(c,50)
    for i in range(60,len(b)):
        if t[i]-t[i-20]!=20*900: continue
        hi,lo=max(h[i-20:i]),min(l[i-20:i])
        side=1 if c[i]>hi+.1*atr[i] and c[i-1]<=hi and c[i]>ema[i] else -1 if c[i]<lo-.1*atr[i] and c[i-1]>=lo and c[i]<ema[i] else 0
        if not side: continue
        zone=hi if side>0 else lo
        structural=(min(l[i],zone)-max(.5,.15*atr[i])) if side>0 else (max(h[i],zone)+max(.5,.15*atr[i]))
        risk=max(6,side*(c[i]-structural))
        if risk>10: continue
        stop=c[i]-side*risk
        if B.weekend_entry_block(t[i]+900,False,"XAUUSD"): continue
        yield i,dict(side="BUY" if side>0 else "SELL",setup_at=t[i]+900,zone=zone,structural_stop=stop,risk=risk)


def legacy(g,rows):
    """The old first directional turn then break; comparison only."""
    s=1 if g["side"]=="BUY" else -1
    pulled=False
    for i,row in enumerate(rows[1:],1):
        t,o,h,l,c=row[:5]
        if t<g["setup_at"]: continue
        if t>=g["setup_at"]+R.RETEST_WAIT or (l<=g["structural_stop"] if s>0 else h>=g["structural_stop"]): return None
        pulled |= (l<=g["zone"] if s>0 else h>=g["zone"])
        if pulled and (c-o)*s>0 and (c-rows[i-1][4])*s>0: return row
    return None


def executable(a,g,row):
    at=row[0]+900
    i=np.searchsorted(a[:,0],at)
    if i>=len(a) or a[i,0]!=at: return None
    s=1 if g["side"]=="BUY" else -1
    origin=a[i,1]
    bid,ask=origin-SPREAD/2,origin+SPREAD/2
    if not R.executable_entry(g,row,(bid,ask),at): return None
    if B.weekend_entry_block(at,False,"XAUUSD"): return None
    e=(ask if s>0 else bid)+s*SLIPPAGE; risk=s*(e-g["structural_stop"])
    if not 0<risk<=10: return None
    return i,e,risk


def exit_trade(a,g,i,e,risk,target_model):
    s=1 if g["side"]=="BUY" else -1
    stop=e-s*risk; target=e+s*(2*risk if target_model=="2R" else 30)
    until=min(a[i,0]+HOLD,B.friday_flatten_at(a[i,0]))
    mae=mfe=0
    for j in range(i,len(a)):
        t,o,h,l,_=a[j][:5]
        # A stop or target could have traded during a missing minute. Never
        # jump over that interval and assign a later convenient outcome.
        if j>i and t!=a[j-1,0]+60:
            return {"status":"data_gap","blocked_until":until}
        o-=s*SPREAD/2
        worst=(l if s>0 else h)-s*SPREAD/2
        best=(h if s>0 else l)-s*SPREAD/2
        if t>=until: px=o
        elif s*(worst-stop)<=0: px=min(o,stop) if s>0 else max(o,stop)
        elif s*(best-target)>=0: px=target
        else:
            mae=min(mae,s*(worst-e)/risk);mfe=max(mfe,s*(best-e)/risk);continue
        r=s*(px-s*SLIPPAGE-e)/risk
        return {"status":"resolved","closed":t,"r":r,"mae":min(mae,r),"mfe":max(mfe,r)}
    return {"status":"data_end","blocked_until":until}


def collect_choices(a,b):
    directions=list(seeds(b)); choices={v:[] for v in VARIANTS}
    for i,g in directions:
        rows=b[i:min(len(b),i+49)]
        # A retest must be observable from setup to confirmation; a missing
        # M15 interval may conceal invalidation or the real first entry.
        gaps=np.flatnonzero(np.diff(rows[:,0])!=900)
        if len(gaps): rows=rows[:gaps[0]+1]
        row=legacy(g,rows)
        if row is not None:
            result=executable(a,g,row)
            if result: choices["legacy_retest"].append((result,g))
        seen=set()
        # As of each closed M15 candle independently; no future candles.
        for j in range(1,len(rows)):
            at=rows[j,0]+900
            candidates=R.retest_candidates(g,rows[:j+1],at)
            if candidates is None: break
            for v,c in candidates.items():
                if v in seen or c is None or c[0]!=rows[j,0]: continue
                result=executable(a,g,c)
                if result:
                    choices[v].append((result,g));seen.add(v)
    for g in SDP.signals(aggregate(a,5),b,float(a[-1,0]+60)):
        at=g["confirmation_at"]
        i=np.searchsorted(a[:,0],at)
        if i>=len(a) or a[i,0]!=at or B.weekend_entry_block(at,False,"XAUUSD"):continue
        s=1 if g["side"]=="BUY" else -1
        mid=a[i,1]
        e=mid+s*(SPREAD/2+SLIPPAGE)
        risk=s*(e-g["structural_stop"])
        if 0<risk<=10 and abs(e-g["confirmation_price"])<=R.ENTRY_DRIFT_R*g["risk"]:
            choices[g["variant"]].append(((i,e,risk),g))
    return directions,choices

def evaluate(a,b):
    directions,choices=collect_choices(a,b)
    out={}
    for variant,options in choices.items():
        options.sort(key=lambda x:x[0][0])
        for model in STOP_MODELS+("zone_atr_spread",) if variant.startswith("sdp_") else STOP_MODELS:
            for target in TARGETS:
                taken=[];busy=0;eligible=0;unknown={"data_gap":0,"data_end":0};overlap=0
                for (i,e,required),g in options:
                    # Never tighten inside the known structure, and never exceed
                    # the allowed 100 pips. Fixed variants may only widen.
                    risk=candidate_risk(g,e,required,model)
                    if risk<required or risk>10:continue
                    eligible+=1
                    if a[i,0]<=busy:
                        overlap+=1;continue
                    f=exit_trade(a,g,i,e,risk,target)
                    if f["status"]!="resolved":
                        unknown[f["status"]]+=1
                        # Keep the slot occupied for the maximum model holding
                        # period; do not grant extra trades because data vanished.
                        busy=f["blocked_until"]
                        continue
                    busy=f["closed"];taken.append((f["r"],f["mae"],f["mfe"]))
                rs=np.array([x[0] for x in taken]);eq=np.r_[0,np.cumsum(rs)]
                out[f"{variant}|{model}|{target}"]={"eligible":eligible,"trades":len(taken),"unresolved":sum(unknown.values()),
                  "unresolved_reasons":unknown,"blocked_overlap":overlap,
                  "complete_outcomes":not any(unknown.values()),
                  "net_r":round(float(rs.sum()),3),
                  "mean_r":round(float(rs.mean()),3) if len(rs) else None,"win_rate":round(float((rs>0).mean()),3) if len(rs) else None,
                  "max_drawdown_r":round(float((np.maximum.accumulate(eq)-eq).max()),3),
                  "mean_mae_r":round(float(np.mean([x[1] for x in taken])),3) if taken else None}
    return {"data":"owner-provided mid OHLC; assumed spread/slippage, no verified calendar",
            "period":[dt.datetime.fromtimestamp(a[0,0],dt.timezone.utc).isoformat(),dt.datetime.fromtimestamp(a[-1,0],dt.timezone.utc).isoformat()],
            "m1_rows":len(a),"full_m15":len(b),"direction_setups":len(directions),
            "variants":out,"qualification":"exploratory only; metrics cover resolved trades only; unresolved outcomes make returns and drawdown incomplete; not multi-year core-rule validation or evidence to promote"}

def candidate_risk(g,e,required,model):
    if model=="zone_atr_spread":
        sign=1 if g["side"]=="BUY" else -1
        return max(6.,required,sign*(e-g["invalidation"])+max(.5,.15*g["atr10"],1.5*SPREAD))
    return max(6.,required) if model=="structural" else int(model.split("_")[1])/10

EXIT_POLICIES={
    "fixed_2R":((2,1),),
    "fixed_3R":((3,1),),
    "partials_40_40_20":((1,.4),(2,.4),(3,.2)),
    "scanner_25x4":((1,.25),(2,.25),(3,.25),(4,.25)),
    "scanner_25x4_trail100":((1,.25),(2,.25),(3,.25),(4,.25)),
    "partials_40_30_20_runner10":((1,.4),(2,.3),(3,.2)),
}
def paired_exit_trade(a,g,i,e,risk,policy):
    s=1 if g["side"]=="BUY" else -1
    stop=e-s*risk; until=min(a[i,0]+HOLD,B.friday_flatten_at(a[i,0]))
    left=1.; bank=0.; tier=0; parts=EXIT_POLICIES[policy]
    partial=len(parts)>1; runner=policy.endswith("runner10"); trail100=policy=="scanner_25x4_trail100"; best=e
    def result(px):
        return bank+left*s*(px-s*SLIPPAGE-e)/risk
    for j in range(i,len(a)):
        t,o,h,l,_=a[j][:5]
        if j>i and t!=a[j-1,0]+60:return None
        o-=s*SPREAD/2
        worst=(l if s>0 else h)-s*SPREAD/2
        high=(h if s>0 else l)-s*SPREAD/2
        if t>=until:return result(o)
        if s*(worst-stop)<=0:return result(min(o,stop) if s>0 else max(o,stop))
        while tier<len(parts) and s*(high-e)>=parts[tier][0]*risk:
            r,f=parts[tier];bank+=f*(r-SLIPPAGE/risk);left-=f;tier+=1
            if left<1e-9:return bank
            if partial and tier==1:
                stop=e
                # If entry and TP1 were both seen after the previous stop
                # survived, assume the adverse post-partial ordering.
                if s*(worst-stop)<=0:return result(stop)
        if trail100 or runner and tier==len(parts):
            if s*(high-best)>0:best=high
            # Update only after checking this completed bar: no same-bar
            # assumption that the favourable extreme preceded the adverse one.
            new_stop=best-s*(10. if trail100 else risk)
            if s*(new_stop-stop)>0:stop=new_stop
    return None

def paired_exit_evaluate(a,b):
    """Compare exit models on identical, fully classifiable candidate entries.
    Overlapping candidates are not an independent portfolio; no ranking or promotion.
    """
    _,choices=collect_choices(a,b)
    out={}
    split=float(a[0,0]+.75*(a[-1,0]-a[0,0]))
    def stats(rows):
        return {p:{"n":len(rows),"mean_R":round(float(np.mean([r[p] for _,r in rows])),4) if rows else None,
                   "net_R":round(sum(r[p] for _,r in rows),4),
                   "win_pct":round(100*float(np.mean([r[p]>0 for _,r in rows])),2) if rows else None} for p in EXIT_POLICIES}
    for variant,opts in choices.items():
        for model in STOP_MODELS+("fixed_150",)+(("zone_atr_spread",) if variant.startswith("sdp_") else ()):
            cohort=[];eligible=0;unknown=0
            for (i,e,required),g in opts:
                risk=candidate_risk(g,e,required,model)
                if risk<required or risk>(15 if model=="fixed_150" else 10):continue
                eligible+=1
                results={p:paired_exit_trade(a,g,i,e,risk,p) for p in EXIT_POLICIES}
                if any(x is None for x in results.values()):unknown+=1;continue
                cohort.append((float(a[i,0]),results))
            out[variant+"|"+model]={"eligible":eligible,"paired":len(cohort),"unclassified":unknown,
                "all":stats(cohort),"last_quarter":stats([(t,r) for t,r in cohort if t>=split])}
    # For stop-width comparisons the per-policy cohort must also match
    # across widths; separate cohort totals cannot be compared directly.
    stop_width={}
    widths=("structural","fixed_100","fixed_150")
    compare_policies=("partials_40_40_20","scanner_25x4_trail100")
    for variant,opts in choices.items():
        matched=[];eligible=0
        for (i,e,required),g in opts:
            risks={m:candidate_risk(g,e,required,m) for m in widths}
            if not 0<required<=risks["structural"]<=10:continue
            eligible+=1
            result={m+"|"+p:paired_exit_trade(a,g,i,e,risks[m],p) for m in widths for p in compare_policies}
            if all(v is not None for v in result.values()):matched.append(result)
        stop_width[variant]={"eligible":eligible,"paired":len(matched),"unclassified":eligible-len(matched),
            "results":{m+"|"+p:{"n":len(matched),"net_R":round(sum(r[m+"|"+p] for r in matched),4),
                "mean_R":round(float(np.mean([r[m+"|"+p] for r in matched])),4) if matched else None}
                for m in widths for p in compare_policies}}
    return {"cohorts":out,"stop_width_matched":stop_width,"policies":EXIT_POLICIES,
        "note":"Same independently sampled entries, correlated/overlapping; mid-only assumed spread & slippage; 100-pip trail uses prior-bar extreme, not actual ticks; fixed_150 widens the same <=100-pip entry cohort (not a test of newly allowed structural stops); last quarter already seen in earlier research; no promotion evidence or portfolio P&L."}


if __name__=="__main__":
    a=load(sys.argv[1])
    result=paired_exit_evaluate(a,aggregate(a)) if "--paired-exits" in sys.argv[2:] else evaluate(a,aggregate(a))
    print(json.dumps(result,indent=2))
