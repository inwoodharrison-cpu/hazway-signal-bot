"""Gold candidate challenge; native M1 bid/ask execution modelling, no order path.

Frozen historical window and predeclared rules. The separate Binance XAUUSDT
events are aggregate traded-volume declarations, not COMEX footprint or OANDA
executions. They are matched to native XAUUSD confirmation and coarse basis.
Only aggregate receipts are stored or returned.
"""
import asyncio
import bisect
import collections
import datetime as dt
import json
import math
import time
import os
import base64
import gzip
import hashlib

START=int(dt.datetime(2026,12,7,tzinfo=dt.timezone.utc).timestamp())
EVAL=int(dt.datetime(2026,12,15,tzinfo=dt.timezone.utc).timestamp())
END=int(dt.datetime(2026,12,31,tzinfo=dt.timezone.utc).timestamp())
VERSION="gold-candidate-challenge-v1"
KEY=VERSION
TARGETS=(100,110,120,130)
SLIP=.05
PART=.4
RUNNER=30.
BASIS_CAP=5.
MAX_ROWS=40000
FLOW_DECLARATION_SHA="92bad3fc5741ef0a0a8dfeee9f4ab131e8cc008960d8b2060e84b3c274c93634"
FLOW_ENV="HAZWAY_FLOW_CHALLENGE_B64"

PRICE=(
 ("EMA pullback 5m (10/200)",5,"ema_pullback",{"fast":10,"slow":200}),
 ("EMA pullback 5m (10/70)",5,"ema_pullback",{"fast":10,"slow":70}),
 ("EMA pullback 5m (21/55)",5,"ema_pullback",{"fast":21,"slow":55}),
 ("Liquidity sweep 5m",5,"swing_sweep",{"tf":5}),
 ("S/D zone rejection 5m (1h zones)",5,"sd_zone",{"ztf":60,"mode":"rejection","tf":5}),
 ("London breakout 15m (midpoint stop)",15,"london_range_mid",{}),
 ("London ORB 15m (retest)",15,"london_orb",{"mode":"retest"}),
 ("Donchian breakout 15m (20)",15,"donchian",{"n":20}),
 ("Hazway SDP 5m (swing 5)",5,"sdp_sweep",{"piv":5,"sweep":30}),
 ("VWAP pullback 5m",5,"vwap_pullback",{}),
)
FLOW_LABELS={"flow_reclaim":"Order flow · sweep/reclaim","flow_momentum":"Order flow · delta breakout",
 "flow_delta_turn":"Order flow · delta rotation","flow_effort_reject":"Order flow · effort/rejection",
 "flow_trend_pullback":"Order flow · trend pullback"}

def valid(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def native_rows(raw):
    out={};conflict=set()
    for x in raw:
        try:
            if x.get("complete") is not True:continue
            t=float(x["time"])
            if not math.isfinite(t) or t%60 or not START<=t<END:continue
            sides=[]
            for key in ("mid","bid","ask"):
                z=tuple(float(x[key][k]) for k in "ohlc")
                if not all(math.isfinite(v) and v>0 for v in z) or not z[2]<=min(z[0],z[3])<=max(z[0],z[3])<=z[1]:raise ValueError()
                sides.append(z)
            m,b,a=sides
            if b[0]>a[0] or b[3]>a[3] or not b[0]<=m[0]<=a[0] or not b[3]<=m[3]<=a[3]:continue
            r=(int(t),m,b,a)
            if int(t) in out and out[int(t)]!=r:conflict.add(int(t))
            out[int(t)]=r
        except (KeyError,TypeError,ValueError,OverflowError):continue
    return [out[t] for t in sorted(out) if t not in conflict]

def mid_rows(rows):
    return [dict(time=t,open=m[0],high=m[1],low=m[2],close=m[3],complete=True) for t,m,b,a in rows]

def sig_geometry(s):
    return tuple(s.get(k) for k in ("time","side","entry","sl","tp1","tp2"))

def detect(mid,five,name,tf,fn,params):
    import strategies as SG
    from strong_policy import confirmed_at,complete_fives
    def signals(m,f):
        base=m if tf==1 else SG.resample(f,tf)
        return [{**s,"tf":tf} for s in getattr(SG,fn)(base,**params) if s]
    full=signals(mid,five)
    # Recompute prefixes without future bars. Report rather than silently use a changing detector.
    for cutoff in (EVAL+4*86400,EVAL+10*86400):
        a=[s for s in full if confirmed_at(s)<=cutoff]
        m=[b for b in mid if b["time"]+60<=cutoff]
        b=[s for s in signals(m,complete_fives(m)) if confirmed_at(s)<=cutoff]
        if collections.Counter(map(sig_geometry,a))!=collections.Counter(map(sig_geometry,b)):
            return [],"prefix causal mismatch"
    return [s for s in full if EVAL<=confirmed_at(s)<END],None

def flow_geometry(event,rows,idx,mid):
    t=event.get("t");side=event.get("side");bucket=event.get("venue_close_bucket")
    if type(t) is not int or t%300 or side not in (-1,1) or not valid(bucket) or not EVAL<=t<END:return None,"malformed declaration"
    i=idx.get(t)
    if i is None or i<20 or rows[i-1][0]!=t-60:return None,"no native next open or preceding minute"
    prev=rows[i-1][1][3]
    # Bucket is rounded to one dollar; require the conservative maximum basis inside the cap.
    if abs(prev-bucket)+.5>BASIS_CAP:return None,"cross-venue basis exceeds coarse $5 guard"
    past=mid[i-15:i]
    if [x["time"] for x in past]!=list(range(t-900,t,60)):return None,"incomplete native reaction history"
    edge=min(x["low"] for x in past[-5:]) if side>0 else max(x["high"] for x in past[-5:])
    risk=max(6.,side*(prev-edge)+.5)
    return dict(time=t-300,tf=5,side="BUY" if side>0 else "SELL",entry=prev,sl=prev-side*risk,tp1=prev+side*2*risk,tp2=prev+side*3*risk,risk_pips=risk*10),None

def executable_plan(s,rows,idx,mid):
    import trade_quality as Q
    from strong_policy import confirmed_at,CHASE_PCT
    from scanner import book as B
    t=confirmed_at(s);i=idx.get(t)
    if i is None or i<1 or rows[i-1][0]!=t-60:return None,None,"missing next open"
    if B.weekend_entry_block(t,False,"XAUUSD"):return None,None,"session/weekend guard"
    sign=1 if s["side"]=="BUY" else -1
    raw_risk=sign*(s["entry"]-s["sl"])
    _,m,b,a=rows[i];spread=a[0]-b[0]
    fill=(math.ceil((a[0]+SLIP)*100-1e-8)/100 if sign>0 else math.floor((b[0]-SLIP)*100+1e-8)/100)
    orig=sign*(fill-s["sl"])
    if raw_risk<=0 or orig<=0 or sign*(m[0]-s["sl"])<=0 or abs(fill-s["entry"])>CHASE_PCT*raw_risk+spread:
        return None,None,"next open outside original chase/stop allowance"
    revised={**s,"entry":fill,"risk_pips":orig*10.,"tp1":fill+sign*2*orig,"tp2":fill+sign*3*orig}
    # Bound exact prior M1 input; never inspect a later bar for the stop.
    minutes=mid[max(0,i-max(18*int(s["tf"]),960)):i]
    plan,proof=Q.research_plan(revised,minutes,{"bid":b[0],"ask":a[0]},max_pips=100)
    wide=None
    if plan is None and "more than 100 pips" in proof.get("reason",""):
        wide,_=Q.research_plan(revised,minutes,{"bid":b[0],"ask":a[0]},max_pips=200)
    def shape(x):
        if not x:return None
        risk=sign*(fill-x["sl"])
        if not 6-1e-6<=risk<=20+1e-6:return None
        return (i,fill,sign,risk,spread,int(s["tf"]))
    return shape(plan),shape(wide),proof.get("reason","unverified structure")

def result_path(rows,model,target_pips):
    from trade_quality import HORIZONS
    from scanner import book as B
    i,e,d,risk,entry_spread,tf=model
    stop=e-d*risk;tp=e+d*target_pips*.1;runner=e+d*RUNNER
    until=min(rows[i][0]+HORIZONS.get(tf,6*3600),B.friday_flatten_at(rows[i][0]),END)
    hit=False;bank=0.;left=1.
    def finish(px,why,t,spread):
        # Approximate additional cost stress, not a second execution/fill path.
        r=bank+left*d*(px-e)/risk
        stressed=r-(entry_spread+spread+.10)/risk
        return {"hit":hit,"status":why,"r":r,"stress_R":stressed,"end":t}
    for j in range(i,len(rows)):
        t,m,b,a=rows[j]
        if j>i and t!=rows[j-1][0]+60:return {"hit":hit,"status":"missing minute path","r":None,"end":until}
        op,h,l,c=b if d>0 else a
        adverse=l if d>0 else h;fav=h if d>0 else l;spread=a[0]-b[0]
        if t>=until:return finish(op-d*SLIP,"time exit",t,spread)
        if d*(op-stop)<=0:return finish(op-d*SLIP,"gap stop after TP1" if hit else "gap stop",t,spread)
        if d*(adverse-stop)<=0:return finish(stop-d*SLIP,"BE after TP1" if hit else "stop before TP1",t,spread)
        if not hit and d*(fav-tp)>=SLIP:
            hit=True;bank=PART*target_pips*.1/risk;left=1-PART;stop=e+d*SLIP
            # If both new BE and the runner were crossed, the conservative path wins.
            if d*(adverse-stop)<=0:return finish(stop-d*SLIP,"BE after TP1",t,spread)
        if hit and d*(fav-runner)>=SLIP:return finish(runner,"runner",t,spread)
    return {"hit":hit,"status":"end of data unknown","r":None,"end":until}

def profile(rows,models,target,mode,session="ALL"):
    import strategies as SG
    results=[];busy=-1;overlap=0
    for m in models:
        now=rows[m[0]][0]
        if session!="ALL" and SG.session_of(now)!=session:continue
        if now<=busy:overlap+=1;continue
        p=result_path(rows,m,target);busy=p["end"];results.append(p)
    n=len(results);hits=sum(r["hit"] for r in results)
    known=[r for r in results if r["r"] is not None]
    net=round(sum(r["r"] for r in known),3);stress=round(sum(r["stress_R"] for r in known),3)
    conservative=hits/n if n else None
    possible=n>=12 and len(known)>=math.ceil(n*.8) and stress>0
    goal=n>=30 and len(known)>=math.ceil(n*.8) and conservative is not None and conservative>=.75 and stress>0
    return {"mode":mode,"session":session,"tp1_pips":target,"entered":n,"hit_tp1":hits,"tp1_lower_bound":round(conservative,4) if n else None,
            "known":len(known),"unknown":n-len(known),"net_R_known":net,"stressed_R_known":stress,"overlap_skipped":overlap,
            "possible_research_candidate":possible,"tp1_goal_screen":goal,"statuses":dict(collections.Counter(r["status"] for r in results))}

def compute(raw,decl):
    from strong_policy import complete_fives
    from execution_plan import aggregate
    import smc
    rows=native_rows(raw);mid=mid_rows(rows)
    if len(rows)<10000 or rows[0][0]>EVAL-86400 or rows[-1][0]<END-4*3600:
        raise ValueError("incomplete native M1 history")
    idx={r[0]:i for i,r in enumerate(rows)};five=complete_fives(mid)
    frames={tf:aggregate(mid,tf,END) for tf in (5,15,60,240)}
    closers={tf:[x["time"]+tf*60 for x in fr] for tf,fr in frames.items()}
    alignment={}
    def aligned(t,d):
        key=(t,d)
        if key in alignment:return alignment[key]
        direction="UP" if d>0 else "DOWN";ok=True
        for tf,fr in frames.items():
            k=bisect.bisect_right(closers[tf],t)
            if k<30 or t-closers[tf][k-1]>tf*120 or smc.structure_tf(fr[k-30:k]).get("trend")!=direction:
                ok=False;break
        alignment[key]=ok;return ok
    catalog=[]
    for name,tf,fn,params in PRICE:
        try:
            raw_sigs,error=detect(mid,five,name,tf,fn,params)
            catalog.append({"name":name,"source":"OANDA native price rules","rules":fn+" "+json.dumps(params,sort_keys=True),"signals":raw_sigs,"error":error})
        except Exception as e:catalog.append({"name":name,"source":"OANDA native price rules","rules":fn+" "+json.dumps(params,sort_keys=True),"signals":[],"error":type(e).__name__})
    if decl is not None:
        if decl.get("version")!="binance-xauusdt-5m-candidates-v1" or decl.get("source_rows")!=5472:raise ValueError("wrong order-flow declaration")
        for id,name in FLOW_LABELS.items():
            ev=[e for e in decl.get("events",[]) if e.get("id")==id]
            held=collections.Counter();sigs=[]
            for e in ev:
                s,reason=flow_geometry(e,rows,idx,mid)
                if reason:held[reason]+=1
                else:sigs.append(s)
            catalog.append({"name":name,"source":"Binance XAUUSDT aggregate executed volume → native OANDA XAUUSD research","rules":decl["rules"][id],
                            "signals":sigs,"raw":len(ev),"held":held,"error":None})
    output=[]
    for c in catalog:
        holds=collections.Counter(c.get("held") or {});models=[];wide=[]
        for s in sorted(c["signals"],key=lambda x:x["time"]):
            m,w,reason=executable_plan(s,rows,idx,mid)
            if m:models.append(m)
            else:holds[reason]+=1
            if w:
                if aligned(rows[w[0]][0],w[2]):wide.append(w)
                else:holds["200-pip research alternative lacks four-timeframe alignment"]+=1
        profiles=[profile(rows,models,v,"structural 60–100p") for v in TARGETS]
        if wide:
            profiles += [profile(rows,wide,v,"aligned wider structural 100–200p") for v in TARGETS]
        output.append({"name":c["name"],"source":c["source"],"rules":c["rules"],"raw_setups":c.get("raw",len(c["signals"])),
             "eligible_100":len(models),"eligible_aligned_wider":len(wide),"holds":dict(holds),"error":c["error"],"profiles":profiles})
    decl=decl or {"source":None,"events":[],"source_rows":0}
    shortlist=[]
    for c in output:
        for p in c["profiles"]:
            if p["possible_research_candidate"]:
                shortlist.append({"name":c["name"],"source":c["source"],"rules":c["rules"],**p})
    shortlist.sort(key=lambda p:(p["tp1_goal_screen"],p["stressed_R_known"]/max(1,p["entered"]),p["entered"]),reverse=True)
    return {"version":VERSION,"state":"recorded","activation":False,"native_bars":len(rows),"native_from":rows[0][0],"native_until":rows[-1][0]+60,
            "evaluation_from":EVAL,"evaluation_until":END,"flow_source":decl["source"],"flow_declared_events":len(decl["events"]),"flow_source_bars":decl["source_rows"],
            "strategies":output,"possible_strategies":len({p["name"] for p in shortlist}),"possible_profiles":len(shortlist),"goal_screen_profiles":sum(p["tp1_goal_screen"] for p in shortlist),"shortlist":shortlist[:12],
            "scope":"Predeclared later chronological diagnostic; recent candidate selection informed by prior research, not independent proof. Native XAUUSD M1 MID signals and actual bid/ask executable OHLC, conservative stop-first, 0.05 USD adverse slippage, no fabricated fills; extra spread cost haircut is not a second execution path. 40% at TP1, runner 300p and cost-adjusted BE. Wider stop only four-TF agreement. Fixed 12-trade/80% resolved/positive stressed R opportunity screen; 75% TP1 goal additionally 30+ entries. Historical evidence only; no activation, future independent validation and owner review required."}

def report(db):
    try:
        with db() as c:
            row=c.execute("SELECT v FROM settings WHERE k=?",(KEY,)).fetchone()
        return json.loads(row[0]) if row else {"state":"awaiting native history","activation":False}
    except Exception:return {"state":"unavailable","activation":False}

def save(db,value):
    with db() as c:c.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)",(KEY,json.dumps(value,allow_nan=False)))

async def run_once(db):
    previous=await asyncio.to_thread(report,db)
    if previous.get("state")=="recorded":return
    if previous.get("at",0) and time.time()-previous["at"]<1800:return
    await asyncio.sleep(45)
    await asyncio.to_thread(save,db,{"state":"running","at":time.time(),"activation":False})
    try:
        import oanda_data as OD
        from concurrent.futures import ProcessPoolExecutor
        import multiprocessing as mp
        raw=await asyncio.to_thread(OD.raw,"XAU_USD","M1",START,END,"MBA")
        if not isinstance(raw,list) or len(raw)>MAX_ROWS:raise ValueError("unexpected native history length")
        encoded=os.getenv(FLOW_ENV,"")
        if not encoded or len(encoded)>20000:raise ValueError("private flow declaration unavailable")
        declaration=gzip.decompress(base64.b64decode(encoded,validate=True))
        if len(declaration)>100000 or hashlib.sha256(declaration).hexdigest()!=FLOW_DECLARATION_SHA:raise ValueError("flow declaration fingerprint mismatch")
        decl=json.loads(declaration)
        with ProcessPoolExecutor(max_workers=1,mp_context=mp.get_context("spawn")) as pool:
            receipt=await asyncio.get_running_loop().run_in_executor(pool,compute,raw,decl)
        receipt["at"]=time.time();await asyncio.to_thread(save,db,receipt)
    except Exception as exc:
        await asyncio.to_thread(save,db,{"state":"unavailable","at":time.time(),"reason":type(exc).__name__,"activation":False})
