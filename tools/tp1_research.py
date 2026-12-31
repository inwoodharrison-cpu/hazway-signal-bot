"""Independent TP1 audit: registered Hazway raw strategy rules on supplied M1 MID data.
Run python -m tools.tp1_research owner.json. No order, settings or selection writes.
The held-out period is chronological; all data previously supplied for research.
"""
import argparse,datetime as dt,json,math
from collections import Counter
import numpy as np
from tools.gold_entry_replay import load,aggregate,SPREAD,SLIPPAGE
from tools.strategy_causal_audit import universe,geometry,compare
from scanner import book as B
import strategies as SG, trade_quality as Q, smc
from strong_policy import CHASE_PCT

TP1=20.;TP2=30.;PART=.4
def rows(a):
    return [dict(time=int(t),open=float(o),high=float(h),low=float(l),close=float(c),vol=float(v)) for t,o,h,l,c,v in a]

def outcome(a,i,entry,side,risk,horizon,end,first_target=TP1,second_target=TP2):
    """TP1 net favorable distance before stop; stop-first ambiguous candles.
    Missing M1 never assigned a convenient later fill. Count TP1 evidence even
    if a later runner gap makes total P&L unknown. Cost-adjusted BE for remainder.
    """
    stop=entry-side*risk;target=entry+side*first_target;target2=entry+side*second_target
    until=min(a[i,0]+horizon,B.friday_flatten_at(a[i,0]),end)
    hit=False;bank=0.;left=1.
    def finish(px,why,t):
        return {"hit":hit,"status":why,"r":bank+left*side*(px-side*SLIPPAGE-entry)/risk,"end":t}
    for j in range(i,len(a)):
        t,o,h,l,c=a[j,:5]
        if t>=end:return {"hit":hit,"status":"split_end_unknown","r":None,"end":until}
        if j>i and t!=a[j-1,0]+60:return {"hit":hit,"status":"data_gap_unknown","r":None,"end":until}
        o-=side*SPREAD/2
        adverse=(l if side>0 else h)-side*SPREAD/2
        favorable=(h if side>0 else l)-side*SPREAD/2
        if t>=until:return finish(o,"expired_after_tp1" if hit else "expired_before_tp1",t)
        if side*(o-stop)<=0:return finish(o,"be_after_tp1" if hit else "stop_before_tp1",t)
        if side*(adverse-stop)<=0:return finish(stop,"be_after_tp1" if hit else "stop_before_tp1",t)
        if not hit and side*(favorable-target)>=SLIPPAGE:
            hit=True;bank=PART*first_target/risk;left=1-PART
            stop=entry+side*SLIPPAGE
            # Conservative intrabar sequencing: if both new BE and TP2 are
            # observed, do not assume TP2 happened first.
            if side*(adverse-stop)<=0:return finish(stop,"be_after_tp1",t)
        if hit and side*(favorable-target2)>=SLIPPAGE:
            return finish(target2+side*SLIPPAGE,"tp2",t)
    return {"hit":hit,"status":"data_end_unknown","r":None,"end":until}

def wilson(h,n):
    if not n:return None
    p=h/n;z=1.95996398454
    return (p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)

def summarize(results,eligible,held,overlap):
    n=len(results);h=sum(x["hit"] for x in results)
    rs=[x["r"] for x in results if x["r"] is not None]
    return {"entered":n,"tp1_hits":h,"tp1_lower_bound_pct":round(100*h/n,2) if n else None,
            "wilson_lower_95_pct":round(100*wilson(h,n),2) if n else None,
            "known_outcomes":len(rs),"unknown_runner_or_entry_outcomes":n-len(rs),
            "net_R_known":round(sum(rs),3),"eligible":eligible,"held":dict(held),"overlap_skipped":overlap,
            "outcomes":dict(Counter(x["status"] for x in results))}

def run(path,selected=None,adaptive=False,walkforward=False):
    SG.register_tuned([("donchian",(50,),15)])  # exact focus variant, same as paper lineup
    a=load(path);c1=rows(a);c5=rows(aggregate(a,5));ts=a[:,0];split=ts[int(len(ts)*.7)]
    frames={tf:rows(aggregate(a,tf)) for tf in (15,60,240)}
    frame_closes={tf:np.array([r["time"]+tf*60 for r in rr]) for tf,rr in frames.items()}
    alignment_cache={}
    def aligned(at,side):
        key=(int(at),side)
        if key in alignment_cache:return alignment_cache[key]
        want="UP" if side>0 else "DOWN"
        ok=True
        for tf,rr in frames.items():
            k=int(np.searchsorted(frame_closes[tf],at,side="right"))
            if k<30 or at-frame_closes[tf][k-1]>tf*120 or smc.structure_tf(rr[k-30:k])["trend"]!=want:ok=False;break
        alignment_cache[key]=ok;return ok
    names=list(dict.fromkeys(universe()+[n for n in SG.LINEUP if n.startswith("FVG retest") or "Reaction zone" in n or "reaction zone" in n or n.startswith("SDP V4 retest") or n.startswith("Asia sweep")]))
    report={}
    if selected:names=[n for n in names if n==selected]
    for name in names:
        if name not in SG.ALL:report[name]={"state":"not_in_static_registry"};continue
        fn,kw,tf=SG.ALL[name];base=c1 if tf==1 else c5
        def raw(data):return [x for x in fn(data if tf==1 else SG.resample(data,tf),**kw) if x and x["risk_pips"]<=200]
        try:
            sigs=raw(base)
            # Causality screening of returned geometry at fixed cutoffs.
            # This is not a proof covering every timestamp; failing rows are excluded.
            fails=[]
            for q in (.55,.7,.85,.95):
                k=int(len(base)*q);before=base[:k];endtime=before[-1]["time"]
                diff=compare(geometry(sigs,before[0]["time"],endtime),geometry(raw(before),before[0]["time"],endtime))
                if any(diff.values()):fails.append({"cutoff":endtime,**diff})
            if fails:
                report[name]={"state":"causality_screen_failed","mismatches":fails,"raw_setups":len(sigs)};continue
        except Exception as e:
            report[name]={"state":"detector_error","error":type(e).__name__};continue
        choices=[];reject=Counter()
        for sig in sorted(sigs,key=lambda x:x["time"]):
            at=sig["time"]+(60 if tf==1 else 300)
            i=int(np.searchsorted(ts,at))
            if i>=len(a) or ts[i]!=at:reject["missing_next_open"]+=1;continue
            if B.weekend_entry_block(at,False,"XAUUSD"):reject["session_blocked"]+=1;continue
            side=1 if sig["side"]=="BUY" else -1;entry=a[i,1]+side*(SPREAD/2+SLIPPAGE)
            rawrisk=side*(sig["entry"]-sig["sl"]);actual=side*(entry-sig["sl"])
            if rawrisk<=0 or side*(a[i,1]-side*SPREAD/2-sig["sl"])<=0 or abs(entry-sig["entry"])>CHASE_PCT*rawrisk+SPREAD:
                reject["no_chase_or_stop_invalid"]+=1;continue
            revised={**sig,"entry":entry,"tf":tf,"tp1":entry+side*2*actual,"tp2":entry+side*3*actual,"risk_pips":actual/.1}
            minutes=c1[max(0,i-max(18*tf,960)):i]
            # Same structural planner; different cap only on research path.
            plan,proof=Q.research_plan(revised,minutes,{"bid":a[i,1]-SPREAD/2,"ask":a[i,1]+SPREAD/2},max_pips=200)
            if plan is None:reject[proof["reason"]]+=1;continue
            risk=side*(entry-plan["sl"])
            if not 6-1e-6<=risk<=20+1e-6:reject["invalid_final_risk"]+=1;continue
            choices.append((i,entry,side,risk))
        cohort={}
        for period,start,end in (("development",ts[0],split),("later",split,ts[-1]+60)):
            cohort[period]={}
            for label,cap,align in (("structural_100",10,False),("structural_200",20,False),("aligned_200",20,True)):
                rec=[];busy=-1;held=Counter();eligible=overlap=0
                for i,e,s,r in choices:
                    if not start<=ts[i]<end:continue
                    if r>cap+1e-6:held["stop_cap"]+=1;continue
                    if align and not aligned(ts[i],s):held["mtf_not_aligned"]+=1;continue
                    eligible+=1
                    if ts[i]<=busy:overlap+=1;continue
                    got=outcome(a,i,e,s,r,Q.HORIZONS.get(tf,6*3600),end)
                    busy=got["end"];rec.append(got)
                cohort[period][label]=summarize(rec,eligible,held,overlap)
        report[name]={"state":"exploratory","raw_setups":len(sigs),"eligible_geometry":len(choices),"detector_holds":dict(reject),"cohorts":cohort}
        if adaptive or walkforward:
            cached={}
            def profile(start,end,cap,align,target,session):
                rec=[];busy=-1;held=Counter();eligible=overlap=0
                for i,e,side,r in choices:
                    if not start<=ts[i]<end:continue
                    if session!="ALL" and SG.session_of(ts[i])!=session:continue
                    if r>cap+1e-6:held["stop_cap"]+=1;continue
                    if align and not aligned(ts[i],side):held["mtf_not_aligned"]+=1;continue
                    eligible+=1
                    if ts[i]<=busy:overlap+=1;continue
                    key=(i,e,side,r,end,target)
                    if key not in cached:cached[key]=outcome(a,i,e,side,r,Q.HORIZONS.get(tf,6*3600),end,target/10,30.)
                    got=cached[key];busy=got["end"];rec.append(got)
                return summarize(rec,eligible,held,overlap)
            if adaptive:
                trials=[]
                for cap,align in ((10,False),(20,True)):
                    for target in (100,110,120,130):
                        for session in ("ALL","ASIA","LONDON","OVERLAP","NEW YORK"):
                            stat=profile(ts[0],split,cap,align,target,session)
                            if stat["entered"]<30:continue
                            trials.append({"cap_pips":int(cap*10),"aligned":align,"tp1_pips":target,"session":session,"development":stat})
                qualified=[x for x in trials if (x["development"]["tp1_lower_bound_pct"] or 0)>=75 and x["development"]["net_R_known"]>0 and x["development"]["unknown_runner_or_entry_outcomes"]<=x["development"]["entered"]*.2]
                qualified.sort(key=lambda x:(x["development"]["net_R_known"]/x["development"]["entered"],x["development"]["wilson_lower_95_pct"],x["development"]["entered"]),reverse=True)
                best=qualified[0] if qualified else None
                if best:
                    best["later"]=profile(split,ts[-1]+60,best["cap_pips"]/10,best["aligned"],best["tp1_pips"],best["session"])
                fallback=max(trials,key=lambda x:(x["development"]["tp1_lower_bound_pct"] or 0,x["development"]["entered"]),default=None)
                report[name]["adaptive"]={"screened_profiles":len(trials),"development_qualified_profiles":len(qualified),"selected":best,"best_development_rate":fallback}
            if walkforward:
                # Fixed weekly test boundaries. A profile is selected only by
                # the immediately preceding four weeks, not its test results.
                first=dt.datetime.fromtimestamp(ts[0],dt.timezone.utc)
                monday=first.replace(hour=0,minute=0,second=0,microsecond=0)-dt.timedelta(days=first.weekday())
                cut=monday.timestamp()+35*86400
                folds=[]
                while cut+7*86400<=ts[-1]+60:
                    train_start=cut-28*86400;end=cut+7*86400
                    if train_start<ts[0]:cut=end;continue
                    options=[]
                    for cap,align in ((10,False),(20,True)):
                        for target in (100,110,120,130):
                            train=profile(train_start,cut,cap,align,target,"ALL")
                            if train["entered"]>=30 and (train["tp1_lower_bound_pct"] or 0)>=75 and train["net_R_known"]>0 and train["unknown_runner_or_entry_outcomes"]<=train["entered"]*.2:
                                options.append((train["net_R_known"]/train["entered"],train["entered"],cap,align,target,train))
                    options.sort(key=lambda x:(x[0],x[1],-x[2],x[4]),reverse=True)
                    selected=None
                    if options:
                        _,_,cap,align,target,train=options[0]
                        selected={"cap_pips":int(cap*10),"aligned":align,"tp1_pips":target,"train":train,
                                  "test":profile(cut,end,cap,align,target,"ALL")}
                    baseline=profile(cut,end,10,False,120,"ALL")
                    folds.append({"week":dt.datetime.fromtimestamp(cut,dt.timezone.utc).date().isoformat(),
                                  "train_start":dt.datetime.fromtimestamp(train_start,dt.timezone.utc).date().isoformat(),
                                  "input_minutes":int(np.searchsorted(ts,end)-np.searchsorted(ts,cut)),
                                  "selected":selected,"predeclared_120p_100cap":baseline})
                    cut=end
                report[name]["walkforward"]={"folds":folds,"selected_weeks":sum(x["selected"] is not None for x in folds),
                    "scope":"28-day rolling development, non-overlapping 7-day test. Candidate geometry fixed and causal-screened; weekly positions restart flat, gaps/expiry visible. No live approval."}

        print(name, len(sigs),len(choices), file=__import__('sys').stderr,flush=True)
    return {"scope":"Static registered strategies and selected zone research; MID only, synthetic spread/slippage, no verified calendar, no live entries. Per strategy one position at a time; overlapping strategies not a portfolio. Full 75–80% claim requires independent forward validation and sufficient sample, not optimization on the later sample.",
            "bars":len(a),"data_from_utc":dt.datetime.fromtimestamp(ts[0],dt.timezone.utc).isoformat(),"data_to_utc":dt.datetime.fromtimestamp(ts[-1],dt.timezone.utc).isoformat(),"weekly_walkforward":walkforward,"split_utc":dt.datetime.fromtimestamp(split,dt.timezone.utc).isoformat(),"target_pips":200,"adaptive_target_band":[100,110,120,130] if adaptive else None,"adaptive_selection":"Development only: 30+ entries, 75%+ TP1 lower-bound, positive known R, <=20% unknown; prioritize known R per entered; one locked later check per strategy. Wider cap only MTF aligned. Exploratory, never automatic promotion.","runner_target_pips":300,"first_partial":PART,"spread":SPREAD,"slippage":SLIPPAGE,"results":report}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("source");parser.add_argument("--strategy");parser.add_argument("--adaptive",action="store_true");parser.add_argument("--walkforward",action="store_true");args=parser.parse_args();print(json.dumps(run(args.source,args.strategy,args.adaptive,args.walkforward),indent=2,allow_nan=False))
