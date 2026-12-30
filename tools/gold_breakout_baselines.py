"""Exploratory generic gold breakout comparison, NOT a commercial EA reproduction.

Run python -m tools.gold_breakout_baselines /path/to/owner_m1.json.
Reuses existing gold_entry_replay data validation, complete-bar aggregation,
entry direction reference, realistic M1 stop-first exit, costs, weekend rules,
and prior 75% elapsed-time split. No strategy selection or deployment.
"""
import datetime as dt
import json
import sys
import numpy as np
from tools import gold_entry_replay as E
from scanner import book as B, goldrules as R

LOOKBACK=20
PIVOT=2
MIN_RISK=6.
RISK_WIDTHS=(10.,15.)
TIMEFRAMES=(15,60)
KINDS=("rolling_high_low","confirmed_swing")
# Exactly the same fixed exit and risk rule for both signal types.
TARGET_MODEL="2R"


def confirmed_levels(h,l,i):
    """Most recent strict 2-left/2-right pivot within preceding 20 bars.
    Right confirmation bars MUST finish strictly before signal candle i.
    """
    hi=lo=None
    for p in range(i-PIVOT-1,i-LOOKBACK+PIVOT-1,-1):
        hs=h[p-PIVOT:p+PIVOT+1]; ls=l[p-PIVOT:p+PIVOT+1]
        if hi is None and h[p]==max(hs) and np.count_nonzero(hs==h[p])==1:hi=h[p]
        if lo is None and l[p]==min(ls) and np.count_nonzero(ls==l[p])==1:lo=l[p]
        if hi is not None and lo is not None:break
    return hi,lo


def seeds(b,tf,kind,max_risk=10.):
    """Signal at close, never from an incomplete range or a future swing."""
    if len(b)<61:return
    t,o,h,l,c=b[:,:5].T
    atr=R.atr(h,l,c);ema=R.ema(c,50)
    sec=tf*60
    for i in range(60,len(b)):
        if t[i]-t[i-LOOKBACK]!=LOOKBACK*sec:continue
        if kind=="confirmed_swing":
            hi,lo=confirmed_levels(h,l,i)
        elif kind=="rolling_high_low":
            hi,lo=max(h[i-LOOKBACK:i]),min(l[i-LOOKBACK:i])
        else:raise ValueError("unknown kind")
        side=1 if hi is not None and c[i]>hi+.1*atr[i] and c[i-1]<=hi and c[i]>ema[i] else -1 if lo is not None and c[i]<lo-.1*atr[i] and c[i-1]>=lo and c[i]<ema[i] else 0
        if not side:continue
        zone=hi if side>0 else lo
        structural=(min(l[i],zone)-max(.5,.15*atr[i])) if side>0 else (max(h[i],zone)+max(.5,.15*atr[i]))
        risk=max(MIN_RISK,side*(c[i]-structural))
        if risk>max_risk or B.weekend_entry_block(t[i]+sec,False,"XAUUSD"):continue
        yield i,dict(side="BUY" if side>0 else "SELL",setup_at=t[i]+sec,zone=zone,structural_stop=c[i]-side*risk,risk=risk)


def candidates(a,b,tf,kind,fixed_risk=10.):
    out=[]
    for i,g in seeds(b,tf,kind,fixed_risk):
        at=g["setup_at"];j=np.searchsorted(a[:,0],at)
        if j>=len(a) or a[j,0]!=at:continue
        s=1 if g["side"]=="BUY" else -1
        mid=a[j,1]
        entry=mid+s*(E.SPREAD/2+E.SLIPPAGE)
        # Same no-chase rule as the existing entry research. Fixed risk may
        # widen the structural stop but is never allowed to tighten it.
        required=s*(entry-g["structural_stop"])
        if abs(entry-b[i,4])>R.ENTRY_DRIFT_R*g["risk"] or not 0<required<=fixed_risk:continue
        out.append((int(j),float(entry),g))
    return out


def stats(a,options,start,end,fixed_risk=10.):
    """Nonoverlapping trades, conservative gap handling; no cross-split fills.
    At each split the cohort starts flat. Counts across splits are not total.
    """
    stop_index=int(np.searchsorted(a[:,0],end))
    bars=a[:stop_index]
    out=[]; unknown={"data_gap":0,"data_end":0}; busy=-1; skipped=0; eligible=0
    for i,e,g in options:
        if not start<=a[i,0]<end:continue
        eligible+=1
        if a[i,0]<=busy:skipped+=1;continue
        f=E.exit_trade(bars,g,i,e,fixed_risk,TARGET_MODEL)
        if f["status"]!="resolved":
            unknown[f["status"]]+=1;busy=f["blocked_until"];continue
        busy=f["closed"]
        out.append((f["r"],g["side"]))
    rs=np.array([x[0] for x in out]);eq=np.r_[0,np.cumsum(rs)]
    longs=sum(x[1]=="BUY" for x in out)
    return {"eligible":eligible,"resolved":len(out),"unresolved":sum(unknown.values()),"unresolved_reasons":unknown,"overlap_skips":skipped,
            "net_R_resolved":round(float(rs.sum()),3),"mean_R_resolved":round(float(rs.mean()),3) if len(rs) else None,
            "win_pct_resolved":round(float(100*(rs>0).mean()),1) if len(rs) else None,
            "max_drawdown_R_resolved":round(float((np.maximum.accumulate(eq)-eq).max()),3),
            "longs_resolved":longs,"shorts_resolved":len(out)-longs,
            "complete_outcomes":not any(unknown.values())}


def compare(a):
    start,end=float(a[0,0]),float(a[-1,0]+60)
    split=float(start+.75*(a[-1,0]-start))
    iso=lambda x:dt.datetime.fromtimestamp(x,dt.timezone.utc).isoformat()
    result={"qualification":"Exploratory reused owner mid OHLC; no tick fills, news calendar, verified historical spread/swap or unseen holdout; not a commercial EA reproduction.",
            "m1_rows":len(a),"period_utc":[iso(start),iso(end)],"split_utc":iso(split),
            "risk_fixed_price_options":RISK_WIDTHS,"target":TARGET_MODEL,"spread":E.SPREAD,"slippage_per_fill":E.SLIPPAGE,"max_hold_hours":E.HOLD/3600,
            "cohorts":{}}
    for tf in TIMEFRAMES:
        b=E.aggregate(a,tf)
        for width in RISK_WIDTHS:
            for kind in KINDS:
                options=candidates(a,b,tf,kind,width)
                result["cohorts"][f"{tf}m_{kind}_{int(width*10)}pip"]={"complete_bars":len(b),
                    "all":stats(a,options,start,end,width),"first_75pct":stats(a,options,start,split,width),"last_25pct":stats(a,options,split,end,width)}
    return result


if __name__=="__main__":
    print(json.dumps(compare(E.load(sys.argv[1])),indent=2,allow_nan=False))
