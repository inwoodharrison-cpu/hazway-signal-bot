"""Versioned PAPER policy. Raw detector geometry is retained for control research."""
import math
import json
import datetime as dt
from decimal import Decimal, ROUND_CEILING
from strong_policy import confirmed_at, closed_minutes
from execution_plan import aggregate, swings

VERSION = "quality-v5-60-100-wick-clearance"
LOSS_REVIEW_VERSION = "loss-review-native-mid-v2"
PIP = .10
MIN_PIPS = 60
MAX_PIPS = 100
MODEL_SPREAD = .25
MIN_CLEARANCE_PIPS = 10
CLEARANCE_ATR = .25
CLEARANCE_SPREAD_MULTIPLE = 2
LIQUIDITY_WINDOWS = {5: 20, 15: 16, 60: 12}
HORIZONS = {1: 2*3600, 5: 6*3600, 15: 12*3600, 60: 24*3600}

def config():
    return dict(version=VERSION, mode="paper", pip_size=PIP, min_pips=MIN_PIPS,
                max_pips=MAX_PIPS, spread_model=MODEL_SPREAD,
                horizon_seconds=HORIZONS, entry_variants="research only",
                protective_clearance=dict(min_pips=MIN_CLEARANCE_PIPS, atr_multiple=CLEARANCE_ATR,
                                          spread_multiple=CLEARANCE_SPREAD_MULTIPLE,
                                          liquidity_search_atr_multiple=.5,
                                          nearby_liquidity_windows=LIQUIDITY_WINDOWS))

def reprice(sig, distance):
    e, sl, t1, t2 = (float(sig[k]) for k in ("entry","sl","tp1","tp2"))
    sign = 1 if sig["side"]=="BUY" else -1
    old = sign*(e-sl)
    if sig["side"] not in ("BUY","SELL") or not all(math.isfinite(x) and x>0 for x in (e,sl,t1,t2,distance)) or not old>0 or not 0<sign*(t1-e)<sign*(t2-e):
        raise ValueError("invalid original geometry")
    r1,r2 = sign*(t1-e)/old,sign*(t2-e)/old
    return dict(sig,sl=round(e-sign*distance,2),tp1=round(e+sign*r1*distance,2),
                tp2=round(e+sign*r2*distance,2),risk_pips=round(distance/PIP,2))

def boundary(sig):
    return _boundary(sig,MAX_PIPS)

def _boundary(sig,max_pips):
    try:
        e,sl,t1,t2=(float(sig[k]) for k in ("entry","sl","tp1","tp2"))
        sign=1 if sig["side"]=="BUY" else -1
        p=round(sign*(e-sl)/PIP,6)
        if sig["side"] not in ("BUY","SELL") or not all(math.isfinite(x) and x>0 for x in (e,sl,t1,t2)) or not 0<sign*(t1-e)<sign*(t2-e): return "invalid trade geometry"
        if not MIN_PIPS<=p<=max_pips: return f"stop outside universal {MIN_PIPS}–{max_pips} pip band"
        if abs(p-float(sig["risk_pips"]))>.051: return "stop distance mismatch"
    except (KeyError,TypeError,ValueError,OverflowError): return "invalid trade geometry"
    return None

def nearby_liquidity(minutes, cutoff, setup_tf, sign, entry, buffer):
    """Known, unbroken protective-side levels; only completed, contiguous bars."""
    kind = "swing low" if sign == 1 else "swing high"
    edge = "low" if sign == 1 else "high"
    levels = []
    windows = {**LIQUIDITY_WINDOWS, setup_tf: max(15, LIQUIDITY_WINDOWS.get(setup_tf, 0))}
    for tf, window in windows.items():
        rows = aggregate(minutes, tf, cutoff)[-window:]
        step = tf*60
        if not rows or rows[-1]["time"]+step != cutoff//step*step:
            continue
        # Never bridge missing candles when confirming pivots or equal extremes.
        start = len(rows)-1
        while start and rows[start]["time"]-rows[start-1]["time"] == step:
            start -= 1
        rows = rows[start:]
        if len(rows) < 5:
            continue
        def add(price, label, timestamp):
            if sign*(entry-price) <= 0:
                return
            if any(sign*(b["close"]-price)<0 for b in rows if b["time"]>timestamp):
                return
            levels.append(dict(price=price, kind=label, tf=tf, time=timestamp))
        for p in swings(rows, tf):
            if p["kind"] == kind:
                add(p["price"], kind, p["time"])
        # Recent wick extreme, even before a right-hand pivot is confirmed.
        recent = rows[-6:]
        extreme = min(recent, key=lambda b: sign*b[edge])
        add(extreme[edge], "recent wick "+edge, extreme["time"])
        # Equal highs/lows can fail strict pivot detection. Protect the outer
        # edge of a pair of distinct, completed candle extremes.
        tolerance = min(.25, buffer/4)
        for i, b in enumerate(rows):
            for a in rows[:max(0,i-1)]:
                if abs(a[edge]-b[edge]) <= tolerance:
                    price = min((a[edge], b[edge]), key=lambda p: sign*p)
                    add(price, "equal "+edge+" liquidity", b["time"])
    return levels

def plan(sig, minutes, quote=None, pip=PIP):
    return _plan(sig,minutes,quote,pip,MAX_PIPS,False)

def research_plan(sig, minutes, quote=None, *, max_pips=200):
    """No call path from publication; alternate cap is for historical replay only."""
    if max_pips not in (100,150,200):raise ValueError("unsupported research stop cap")
    return _plan(sig,minutes,quote,PIP,max_pips,True)

def _plan(sig, minutes, quote, pip, max_pips, research):
    proof={"version":VERSION,"confirmed_at":confirmed_at(sig),"state":"rejected",
           "original":{k:sig.get(k) for k in ("entry","sl","tp1","tp2","risk_pips")}}
    if research:proof.update(research_only=True,research_max_pips=max_pips)
    def fail(reason):
        proof["reason"]=reason
        return None,proof
    if not math.isclose(pip,PIP,abs_tol=1e-9): return fail("XAUUSD pip configuration mismatch")
    try:
        tf=int(sig["tf"]); cutoff=proof["confirmed_at"]; sign=1 if sig["side"]=="BUY" else -1
        e=float(sig["entry"]); original=sign*(e-float(sig["sl"]))
        reprice(sig,original)
        m=closed_minutes(minutes,cutoff); bars=aggregate(m,tf,cutoff)
        if len(bars)<15 or [b["time"] for b in bars[-15:]]!=list(range(cutoff-15*tf*60,cutoff,tf*60)):
            return fail("insufficient consecutive completed structural candles")
        recent=bars[-15:]
        tr=[max(b["high"]-b["low"],abs(b["high"]-a["close"]),abs(b["low"]-a["close"])) for a,b in zip(recent,recent[1:])]
        atr=sum(tr)/len(tr)
        if atr<=0: return fail("invalid ATR")
        reaction=min(b["low"] for b in recent[-3:]) if sign==1 else max(b["high"] for b in recent[-3:])
        pivots=[p for p in swings(recent,tf) if p["kind"]==("swing low" if sign==1 else "swing high") and sign*(e-p["price"])>0]
        if pivots:
            last=pivots[-1]["price"]
            reaction=min(reaction,last) if sign==1 else max(reaction,last)
        q=quote or {}; spread=MODEL_SPREAD; source="fixed conservative research assumption, not observed spread"
        if isinstance(q.get("bid"),(int,float)) and isinstance(q.get("ask"),(int,float)) and math.isfinite(q["bid"]) and math.isfinite(q["ask"]) and 0<q["bid"]<=q["ask"]:
            spread=max(spread,q["ask"]-q["bid"]); source="observed bid/ask with model floor"
        # Keep the target-room buffer separate from the larger protective buffer.
        buffer=max(spread,.15*atr)
        clearance=max(MIN_CLEARANCE_PIPS*PIP,CLEARANCE_ATR*atr,CLEARANCE_SPREAD_MULTIPLE*spread)
        components={"detector stop":original,"reaction plus clearance":sign*(e-reaction)+clearance,
                    "ATR floor":1.2*atr,"minimum stop":MIN_PIPS*PIP}
        required=max(components.values())
        # Diagnostic only: record which unchanged protection constraint binds.
        binding=sorted(k for k,v in components.items() if abs(v-required)<=1e-8)
        local_reaction=reaction
        first_required=required
        protected=[]
        levels=nearby_liquidity(m,cutoff,tf,sign,e,clearance)
        # Check adjacent liquidity on either side of the proposed stop, with
        # an ATR-scaled search limited to its vicinity. Never clamp an unsafe
        # stop to the cap. Recheck if extending exposes another nearby level.
        search=max(clearance,.5*atr)
        while required <= max_pips*PIP:
            near=[p for p in levels
                  if required-clearance+1e-8 < sign*(e-p["price"]) <= required+search+1e-8]
            if not near:
                break
            p=max(near,key=lambda p:(sign*(e-p["price"]),p["tf"],p["time"]))
            extended=sign*(e-p["price"])+clearance
            if extended <= required+1e-8:
                break
            required=extended
            reaction=p["price"]
            protected.append(p)
        dist=float(Decimal(str(round(required,8))).quantize(Decimal(".01"),rounding=ROUND_CEILING))
        proof.update(atr=round(atr,4),local_reaction=local_reaction,
                     structural_invalidation=reaction,buffer=round(buffer,4),
                     protective_buffer=round(clearance,6),liquidity_search_distance=round(search,6),spread=spread,spread_source=source,
                     initial_required_pips=round(first_required/PIP,3),
                     nearby_liquidity_protected=protected,required_pips=round(required/PIP,3),
                     stop_binding=("nearby liquidity extension" if protected else " + ".join(binding)),
                     stop_component_pips={k:round(v/PIP,3) for k,v in components.items()})
        if dist>max_pips*PIP: return fail(f"buffered structural/liquidity stop requires more than {max_pips} pips")
        revised=reprice(sig,dist)
        actual_clearance=sign*(reaction-revised["sl"])
        proof["actual_clearance_pips"]=round(actual_clearance/PIP,4)
        if actual_clearance+1e-8 < clearance:
            return fail("rounded stop has insufficient protective clearance")
        reason=_boundary(revised,max_pips)
        if reason: return fail(reason)
        risk_pct=float(sig.get("risk_pct") or 1)
        if not math.isfinite(risk_pct) or not 0<risk_pct<=1: return fail("invalid paper monetary risk")
        revised["risk_pct"]=risk_pct
        proof.update(state="passed",reason=f"{actual_clearance/PIP:.1f}p beyond protective {'low' if sign==1 else 'high'} {reaction:.3f}; wick/liquidity clearance verified; 60–{max_pips} pip band",
                     risk_pips=revised["risk_pips"],rr1=round(sign*(revised["tp1"]-e)/dist,4),
                     rr2=round(sign*(revised["tp2"]-e)/dist,4),risk_pct=risk_pct,
                     ounces_per_usd_risk=1/dist, lots_per_usd_risk=1/(dist*100))
        revised["quality_policy"]=proof
        return revised,proof
    except (KeyError,TypeError,ValueError,OverflowError,ZeroDivisionError) as exc:
        return fail("invalid structural evidence: "+str(exc))

def review_loss(row, minutes, now):
    """Full closed minutes after publication; never changes official outcome."""
    from signal_tracking import VERSION as TRACKING
    received=dt.datetime.fromisoformat(row["received"])
    if received.tzinfo is None: received=received.replace(tzinfo=dt.timezone.utc)
    start=(int(received.timestamp())//60+1)*60
    end=start+HORIZONS.get(int(row["tf"]),6*3600)
    out=dict(version=VERSION,review_version=LOSS_REVIEW_VERSION,official_tracking_version=row.get("tracking_version"),signal_id=row["id"],official_status=row["status"],start=start,end=end,
             original={k:row[k] for k in ("entry","sl","tp1","tp2","risk_pips","tf","side","setup")})
    if row["status"]!="SL" or row.get("tracking_version")!=TRACKING or row.get("upd_bar") is None:
        return dict(out,state="unverified_official_stop")
    out["price_basis"]="OANDA native MID price-level model"
    bars={b["time"]:b for b in closed_minutes(minutes,now)}
    upto=min(end,int(now)//60*60)
    if upto<=start: return dict(out,state="pending")
    if any(t not in bars for t in range(start,upto,60)): return dict(out,state="data_gap_expired" if now>=end else "data_gap")
    seq=[bars[t] for t in range(start,upto,60)]
    e=row["entry"]; sign=1 if row["side"]=="BUY" else -1
    def favorable(b): return sign*((b["high"] if sign==1 else b["low"])-e)
    def adverse(b): return -sign*((b["low"] if sign==1 else b["high"])-e)
    post=[b for b in seq if b["time"]>row["upd_bar"]]
    def hit(level):
        ts=next((b["time"]+60 for b in post if favorable(b)>=sign*(level-e)),None)
        return None if ts is None else {"closed_at":ts,"seconds_after_stop":ts-(row["upd_bar"]+60)}
    out.update(state="complete" if upto==end else "pending",mae_pips=round(max(0,max(map(adverse,seq)))/PIP,2),
               mfe_pips=round(max(0,max(map(favorable,seq)))/PIP,2),original_tp1_after_stop=hit(row["tp1"]),original_tp2_after_stop=hit(row["tp2"]))
    out["observed_max_stop_overshoot_pips"]=round(max(0,out["mae_pips"]-float(row["risk_pips"])),2)
    out["alternatives"]={}
    out["fixed_target_alternatives"]={}
    def replay(a,p,label):
        stop=a["sl"]; partial=False; status="horizon_open" if upto==end else "pending"
        for b in seq:
            if (b["low"]<=stop if sign==1 else b["high"]>=stop):
                status="BE" if partial else "SL"; break
            if favorable(b)>=sign*(a["tp2"]-e): status="TP2"; partial=True; break
            if favorable(b)>=sign*(a["tp1"]-e): partial=True; stop=e
        return {"status":status,"tp1":partial,"stop_survived_observed_horizon":all(round(adverse(b),8)<p*PIP for b in seq),
                "rr1":round(sign*(a["tp1"]-e)/(p*PIP),3),
                "model":label+"; assumed original entry; stop-first OHLC; not broker fills"}
    for p in (40,60,70,80,90,100):
        a=reprice(row,p*PIP)
        out["alternatives"][str(p)]=replay(a,p,"original R multiples")
        fixed=dict(a,tp1=row["tp1"],tp2=row["tp2"])
        out["fixed_target_alternatives"][str(p)]=replay(fixed,p,"original price targets; altered reward/risk; research only")
    out["finding"]="Target later reached; possible premature entry or tight stop, not proven" if out["original_tp1_after_stop"] else "Cause undetermined; no later original TP1 observed yet"
    return out

def schema(con):
    con.execute("CREATE TABLE IF NOT EXISTS quality_loss_research(signal_id INTEGER PRIMARY KEY, evidence TEXT NOT NULL)")

def advance(con,minutes,now):
    schema(con)
    if not minutes: return
    rows=con.execute("SELECT * FROM signals WHERE status='SL' ORDER BY id").fetchall()
    for raw in rows:
        row=dict(raw)
        prev=con.execute("SELECT evidence FROM quality_loss_research WHERE signal_id=?",(row["id"],)).fetchone()
        from signal_tracking import VERSION as CURRENT_TRACKING
        # Preserve previously recorded historical/legacy loss reviews, even
        # incomplete ones. A new MID proof contract cannot recertify old rows.
        if prev and row.get("tracking_version")!=CURRENT_TRACKING:continue
        if prev and json.loads(prev[0]).get("state") in ("complete","unverified_official_stop","data_gap_expired"): continue
        try: result=review_loss(row,minutes,now)
        except ValueError: continue      # one old record with impossible levels must not stop the others
        con.execute("INSERT OR REPLACE INTO quality_loss_research VALUES(?,?)",(row["id"],json.dumps(result)))

def report(con,limit=30):
    schema(con)
    return {"policy":config(),"loss_reviews":[json.loads(r[0]) for r in con.execute("SELECT evidence FROM quality_loss_research ORDER BY signal_id DESC LIMIT ?",(limit,))]}
