"""Paper research of the Hazway SDP Levels indicator's strong blue/orange
zones. Default M5 supply/demand, M15 FVG, M10 candle flips. No broker calls.
Zone geometry/strength comes from quant/lib/sdp-levels.txt. This is the
zone component, not a claim to reproduce all indicator settings or Silver.
"""
import math
import datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
from collections import defaultdict
from . import goldrules as R

VARIANTS=("sdp_zone_flip","sdp_zone_next_close","sdp_zone_sweep_structure",
          "sdp_purple_flip","sdp_purple_next_close","sdp_purple_sweep_structure",
          "sdp_nested_m5_reclaim","sdp_nested_m5_next_close")
LIVE_VARIANTS=tuple(f"sdp_live_{color}_m{tf}_{kind}" for color in ("orange","blue","purple") for tf in (1,5) for kind in ("reclaim","sweep"))
VARIANTS+=LIVE_VARIANTS
RULE="hazway-sdp-levels-zones"
TF=600

def ten_minute(rows,now):
    groups=defaultdict(list)
    for row in R._closed(list(rows),5,now):
        groups[row[0]//TF*TF].append(row)
    return [(t,x[0][1],max(r[2] for r in x),min(r[3] for r in x),x[-1][4],sum(r[5] for r in x) if all(len(r)>5 for r in x) else 0.)
            for t,x in sorted(groups.items()) if len(x)==2 and x[0][0]==t and x[1][0]==t+300 and t+TF<=now]

def zone_events(rows,minutes,kind,now):
    rows=R._closed(list(rows),minutes,now)
    if len(rows)<16: return []
    t,o,h,l,c=R._cols(rows)
    atr=R.atr(h,l,c)
    events=[]
    for i in range(15,len(rows)):
        if not atr[i-1]>0 or t[i]-t[i-2]!=2*minutes*60: continue
        found=[]
        if kind=="orange":
            for k in (1,2):
                a=i-k
                if k==2 and (c[a]-o[a])*(c[a+1]-o[a+1])>0: continue
                if not atr[a]>0: continue
                if c[a]>o[a] and c[i]<l[a] and (h[a]-c[i])/atr[a]>1.5:
                    found.append((-1,h[a],l[a],(h[a]-c[i])/atr[a]>=3));break
                if c[a]<o[a] and c[i]>h[a] and (c[i]-l[a])/atr[a]>1.5:
                    found.append((1,h[a],l[a],(c[i]-l[a])/atr[a]>=3));break
        else:
            if l[i]-h[i-2]>.5:
                found.append((1,l[i],h[i-2],(l[i]-h[i-2])/atr[i-1]>=1))
            if l[i-2]-h[i]>.5:
                found.append((-1,l[i-2],h[i],(l[i-2]-h[i])/atr[i-1]>=1))
        events.extend((t[i]+minutes*60,kind,s,top,bot,strong) for s,top,bot,strong in found)
    return events

NY=ZoneInfo("America/New_York")

def week_key(t):
    date=dt.datetime.fromtimestamp(float(t),NY).date()
    if date.weekday()==6: date+=dt.timedelta(days=1)
    return date-dt.timedelta(days=date.weekday())

def profile(rows):
    """Pine f_profile: HLC3-allocated tick volume, 81 bins, 70% value area."""
    if len(rows)<=10 or any(len(r)<6 or not math.isfinite(r[5]) or r[5]<=0 for r in rows):
        return ()
    p=np.array([(r[2]+r[3]+r[4])/3 for r in rows])
    v=np.array([r[5] for r in rows])
    lo=p.min();step=max((p.max()-lo)/80,.01)
    bins=np.bincount(np.minimum(80,((p-lo)/step).astype(int)),weights=v,minlength=81)
    top=int(bins.argmax());a=b=top;got=bins[top]
    while got<bins.sum()*.7 and (a>0 or b<80):
        up=bins[b+1] if b<80 else -1;dn=bins[a-1] if a>0 else -1
        if up>=dn:b+=1;got+=up
        else:a-=1;got+=dn
    return (float(lo+(top+.5)*step),float(lo+(b+1)*step),float(lo+a*step))

# Published OANDA UK holiday hours: 25 Dec 2026 and 1 Jan 2027 closed;
# prior Thursdays traded (Christmas Eve early close). Do not treat any
# other arbitrary missing Friday as a complete week.
# https://www.oanda.com/uk-en/trading/holiday-trading-hours/
CLOSED_FRIDAYS={dt.date(2026,12,25),dt.date(2027,1,1)}

def completed_profile(rows,week,next_week):
    if not rows or (next_week-week).days!=7:return ()
    first=dt.datetime.fromtimestamp(float(rows[0][0]),NY)
    last=dt.datetime.fromtimestamp(float(rows[-1][0]),NY)
    friday=week+dt.timedelta(days=4)
    shortened=friday in CLOSED_FRIDAYS
    expected=friday-dt.timedelta(days=1) if shortened else friday
    if last.date()!=expected or last.hour<12 or not (first.weekday()==6 or first.weekday()==0 and first.hour<3):
        return ()
    return profile(rows) if len(rows)>=(400 if shortened else 500) else ()

def purple_levels(bars):
    """Previous trading week's profile only, never the unfinished week.
    Require both week boundaries and sufficient actual tick-volume candles;
    partial history (or missing volume) cannot create a purple line."""
    current=None;rows=[];levels=()
    for r in bars:
        w=week_key(r[0])
        if w!=current:
            if rows:
                levels=completed_profile(rows,current,w)
            current=w;rows=[]
        yield levels
        rows.append(r)

def signals(b5,b15,now):
    """Return confirmed historical candidates; no zone is visible before birth.
    Flip and two follow-up methods run independently; stop sits 0.5 beyond the
    touched/swept extreme, with the owner's 60–100 pip structural limits."""
    bars=ten_minute(b5,now)
    events=sorted(zone_events(b5,5,"orange",now)+zone_events(b15,15,"blue",now))
    active=defaultdict(list); flips={}; sweeps={}; out=[]; ptr=0
    purple=list(purple_levels(bars))
    atr10=R.atr(np.array([r[2] for r in bars]),np.array([r[3] for r in bars]),np.array([r[4] for r in bars])) if bars else []
    def emit(i,s,zone,distal,extreme,variant,setup_at):
        t,o,h,l,c=bars[i][:5]
        anchor=min(extreme,distal) if s>0 else max(extreme,distal)
        stop=anchor-s*.5
        risk=s*(c-stop)
        if not risk>0: return
        risk=max(6.,risk); stop=c-s*risk
        # A wider zone stays a watched candidate; only an actual executable
        # entry within the risk cap can be recorded. Never squeeze its stop.
        out.append(dict(rule=RULE,bar=int(setup_at),side="BUY" if s>0 else "SELL",
                        variant=variant,setup_at=setup_at,confirmation_at=t+TF,
                        confirmation_price=c,zone=zone,zone_far=distal,invalidation=anchor,atr10=float(atr10[i]),structural_stop=stop,
                        risk=risk,rr=2.,trail=0.,hold=12*3600))
    for i,bar in enumerate(bars):
        t,o,h,l,c=bar[:5]
        while ptr<len(events) and events[ptr][0]<=t:
            born,kind,s,top,bot,strong=events[ptr];ptr+=1
            active[(kind,s)].append((born,top,bot,strong));active[(kind,s)]=active[(kind,s)][-8:]
        for key,zs in active.items():
            s=key[1];active[key]=[z for z in zs if (c>=z[2] if s>0 else c<=z[1])]
        if i<4 or t-bars[i-3][0]!=3*TF: continue
        prev=bars[i-1]
        for s in (1,-1):
            ext=min(l,prev[3]) if s>0 else max(h,prev[2])
            turn=(c-o)*s>0 and (prev[4]-prev[1])*s<0
            for source in ("zone","purple"):
                key=(source,s)
                prefix="sdp_"+source
                if key in flips:
                    f=flips[key];age=i-f[0]
                    if age==1 and s*(c-f[3])>0:
                        emit(i,s,f[2],f[5],f[1],prefix+"_next_close",f[4])
                    if age>8: flips.pop(key,None)
                    elif age>0 and (l<f[1] if s>0 else h>f[1]):
                        sweeps[key]=(i,l if s>0 else h,f[2],f[4],f[5]);flips.pop(key,None)
                if key in sweeps:
                    j,extreme,zone,setup_at,distal=sweeps[key]
                    extreme=min(extreme,l) if s>0 else max(extreme,h)
                    if i-j>3: sweeps.pop(key,None)
                    elif (c-o)*s>0 and (c-prev[4])*s>0 and (c-zone)*s>0:
                        emit(i,s,zone,distal,extreme,prefix+"_sweep_structure",setup_at);sweeps.pop(key,None)
                    else: sweeps[key]=(j,extreme,zone,setup_at,distal)
                if not turn: continue
                candidates=[]
                if source=="zone":
                    for kind in ("orange","blue"):
                        for born,top,bot,strong in active[(kind,s)]:
                            if not strong:continue
                            edge=top if s>0 else bot
                            if bot-.5<=ext<=top+.5 and (c-edge)*s>0 and (bars[i-3][4]-edge)*s>0:
                                candidates.append((abs(edge-ext),edge,bot if s>0 else top))
                else:
                    for edge in purple[i]:
                        if -.5<=s*(edge-ext)<=10 and (c-edge)*s>0 and (bars[i-3][4]-edge)*s>0:
                            candidates.append((abs(edge-ext),edge,edge))
                if candidates:
                    _,zone,distal=min(candidates)
                    emit(i,s,zone,distal,ext,prefix+"_flip",t+TF)
                    flips[key]=(i,ext,zone,h if s>0 else l,t+TF,distal)
    return out+nested_signals(b5,b15,now)

def nested_signals(b5,b15,now):
    """Refine a larger confirmed blue zone with a genuine M5 child zone.
    Child orange/FVG geometry is independently created, completely inside
    the parent, and the entry candle must touch and reclaim it. We are not
    shrinking the parent stop by fiat. Rejected child setups stay research."""
    rows=R._closed(list(b5),5,now)
    if len(rows)<20:return []
    t,o,h,l,c=R._cols(rows);atr=R.atr(h,l,c)
    parents=zone_events(b15,15,"blue",now)
    children=sorted(zone_events(b5,5,"orange",now)+zone_events(b5,5,"blue",now))
    a=b=0;pa=defaultdict(list);ch=defaultdict(list);pending={};out=[]
    def entry(i,s,parent,child,extreme,variant,first):
        _,_,_,top,bot,_=child
        distal=bot if s>0 else top
        anchor=min(extreme,distal) if s>0 else max(extreme,distal)
        stop=anchor-s*.5;risk=max(6.,s*(c[i]-stop));stop=c[i]-s*risk
        if not risk>0:return
        out.append(dict(rule=RULE,bar=int(first),side="BUY" if s>0 else "SELL",variant=variant,
            setup_at=first,confirmation_at=t[i]+300,confirmation_price=c[i],zone=top if s>0 else bot,
            zone_far=distal,invalidation=anchor,atr10=float(atr[i]),structural_stop=stop,
            risk=risk,rr=2.,trail=0.,hold=12*3600,frame_seconds=300))
    for i in range(len(t)):
        while a<len(parents) and parents[a][0]<=t[i]:
            z=parents[a];a+=1;pa[z[2]].append(z);pa[z[2]]=pa[z[2]][-8:]
        while b<len(children) and children[b][0]<=t[i]:
            z=children[b];b+=1;ch[z[2]].append(z);ch[z[2]]=ch[z[2]][-8:]
        if i<15 or t[i]-t[i-1]!=300:continue
        for s in (1,-1):
            pa[s]=[z for z in pa[s] if (c[i]>=z[4] if s>0 else c[i]<=z[3])]
            ch[s]=[z for z in ch[s] if (c[i]>=z[4] if s>0 else c[i]<=z[3])]
            prior=pending.pop(s,None)
            if prior:
                j,p,z,ext=prior
                if i==j+1 and t[i]==t[j]+300 and (c[i]-(h[j] if s>0 else l[j]))*s>0 and p in pa[s] and z in ch[s]:
                    if not (l[i]<z[4] if s>0 else h[i]>z[3]):
                        entry(i,s,p,z,min(ext,l[i]) if s>0 else max(ext,h[i]),"sdp_nested_m5_next_close",t[j]+300)
            ext=l[i] if s>0 else h[i]
            candidates=[]
            for p in pa[s]:
                if not p[5]:continue
                for z in ch[s]:
                    if not z[5] or z[0]<p[0] or not (p[4]<=z[4]<z[3]<=p[3]):continue
                    edge=z[3] if s>0 else z[4]
                    if z[4]-.5<=ext<=z[3]+.5 and (c[i]-edge)*s>0 and (c[i]-o[i])*s>0 and (c[i]-c[i-1])*s>0:
                        candidates.append((abs(edge-ext),p,z))
            if candidates:
                _,p,z=min(candidates)
                entry(i,s,p,z,ext,"sdp_nested_m5_reclaim",t[i]+300)
                pending[s]=(i,p,z,ext)
    return out

def live_candidates(bars,now,price,max_lag=25):
    for g in signals(bars.get(5,[]),bars.get(15,[]),now):
        if not 0<=now-g["confirmation_at"]<=max_lag:continue
        bid,ask=price;s=1 if g["side"]=="BUY" else -1
        if any((r[3]<=g["structural_stop"] if s>0 else r[2]>=g["structural_stop"]) for r in R._closed(bars.get(5),5,now) if r[0]>=g["confirmation_at"]):continue
        entry,exit_quote=(ask,bid) if s>0 else (bid,ask)
        risk=s*(entry-g["structural_stop"])
        if 6<=risk<=10 and s*(exit_quote-g["structural_stop"])>0 and abs(entry-g["confirmation_price"])<=R.ENTRY_DRIFT_R*g["risk"]:
            yield g
