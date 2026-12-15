"""Versioned PAPER policy. Raw detector geometry is retained for control research."""
import math
import json
import datetime as dt
from decimal import Decimal, ROUND_CEILING
from strong_policy import confirmed_at, closed_minutes
from execution_plan import aggregate, swings

VERSION = "quality-v4-60-100"
PIP = .10
MIN_PIPS = 60
MAX_PIPS = 100
MODEL_SPREAD = .25
HORIZONS = {1: 2*3600, 5: 6*3600, 15: 12*3600, 60: 24*3600}

def config():
    return dict(version=VERSION, mode="paper", pip_size=PIP, min_pips=MIN_PIPS,
                max_pips=MAX_PIPS, spread_model=MODEL_SPREAD,
                horizon_seconds=HORIZONS, entry_variants="research only")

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
    try:
        e,sl,t1,t2=(float(sig[k]) for k in ("entry","sl","tp1","tp2"))
        sign=1 if sig["side"]=="BUY" else -1
        p=round(sign*(e-sl)/PIP,6)
        if sig["side"] not in ("BUY","SELL") or not all(math.isfinite(x) and x>0 for x in (e,sl,t1,t2)) or not 0<sign*(t1-e)<sign*(t2-e): return "invalid trade geometry"
        if not MIN_PIPS<=p<=MAX_PIPS: return f"stop outside universal {MIN_PIPS}–{MAX_PIPS} pip band"
        if abs(p-float(sig["risk_pips"]))>.051: return "stop distance mismatch"
    except (KeyError,TypeError,ValueError,OverflowError): return "invalid trade geometry"
    return None

def plan(sig, minutes, quote=None, pip=PIP):
    proof={"version":VERSION,"confirmed_at":confirmed_at(sig),"state":"rejected",
           "original":{k:sig.get(k) for k in ("entry","sl","tp1","tp2","risk_pips")}}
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
        if isinstance(q.get("bid"),(int,float)) and isinstance(q.get("ask"),(int,float)) and 0<q["bid"]<=q["ask"]:
            spread=max(spread,q["ask"]-q["bid"]); source="observed bid/ask with model floor"
        buffer=max(spread,.15*atr)
        required=max(original,sign*(e-reaction)+buffer,1.2*atr,MIN_PIPS*PIP)
        dist=float(Decimal(str(round(required,8))).quantize(Decimal(".01"),rounding=ROUND_CEILING))
        proof.update(atr=round(atr,4),structural_invalidation=round(reaction,2),buffer=round(buffer,4),spread=spread,spread_source=source,required_pips=round(required/PIP,3))
        if dist>MAX_PIPS*PIP: return fail(f"structural/ATR stop requires more than {MAX_PIPS} pips")
        revised=reprice(sig,dist)
        reason=boundary(revised)
        if reason: return fail(reason)
        risk_pct=float(sig.get("risk_pct") or 1)
        if not math.isfinite(risk_pct) or not 0<risk_pct<=1: return fail("invalid paper monetary risk")
        revised["risk_pct"]=risk_pct
        proof.update(state="passed",reason="Beyond recent reaction and confirmed swing; original stop preserved or widened; ATR/spread buffer and 60-pip floor",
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
    out=dict(version=VERSION,signal_id=row["id"],official_status=row["status"],start=start,end=end,
             original={k:row[k] for k in ("entry","sl","tp1","tp2","risk_pips","tf","side","setup")})
    if row["status"]!="SL" or row.get("tracking_version")!=TRACKING or row.get("upd_bar") is None:
        return dict(out,state="unverified_official_stop")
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
    out["alternatives"]={}
    for p in (40,60,70,80,90,100):
        a=reprice(row,p*PIP); stop=a["sl"]; partial=False; status="horizon_open" if upto==end else "pending"
        for b in seq:
            if (b["low"]<=stop if sign==1 else b["high"]>=stop):
                status="BE" if partial else "SL"; break
            if favorable(b)>=sign*(a["tp2"]-e): status="TP2"; partial=True; break
            if favorable(b)>=sign*(a["tp1"]-e): partial=True; stop=e
        out["alternatives"][str(p)]={"status":status,"tp1":partial,"stop_survived_observed_horizon":all(adverse(b)<p*PIP for b in seq),"model":"assumed original entry; stop-first OHLC; not broker fills"}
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
        if prev and json.loads(prev[0]).get("state") in ("complete","unverified_official_stop","data_gap_expired"): continue
        result=review_loss(row,minutes,now)
        con.execute("INSERT OR REPLACE INTO quality_loss_research VALUES(?,?)",(row["id"],json.dumps(result)))

def report(con,limit=30):
    schema(con)
    return {"policy":config(),"loss_reviews":[json.loads(r[0]) for r in con.execute("SELECT evidence FROM quality_loss_research ORDER BY signal_id DESC LIMIT ?",(limit,))]}
