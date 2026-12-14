"""Read-only SDP V4 bridge. No order, signal ledger or Telegram side effects."""
import math, time, re

TFS={1,5,15,30,60,240}

def parse_snapshot(p, now=None):
    now=time.time() if now is None else now
    if not isinstance(p,dict) or p.get("version") not in ("SDP_V4","SDP_V4_FLUX") or p.get("symbol")!="XAUUSD":
        raise ValueError("expected SDP_V4 XAUUSD")
    flux=p["version"]=="SDP_V4_FLUX"
    tf=p.get("tf")
    if type(tf) is not int or tf not in TFS: raise ValueError("unsupported timeframe")
    t, close_t=p.get("bar_time"),p.get("bar_close")
    if type(t) is not int or type(close_t) is not int or close_t-t!=tf*60000:
        raise ValueError("invalid bar interval")
    if close_t/1000>now+5 or now-close_t/1000>180:
        raise ValueError("stale or unconfirmed snapshot")
    feed=p.get("feed")
    if not isinstance(feed,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}",feed):
        raise ValueError("invalid feed")
    def price(v, optional=True):
        if v is None and optional:return None
        if type(v) not in (int,float) or not math.isfinite(v) or not 0<v<100000:
            raise ValueError("invalid price")
        return float(v)
    def flag(k):
        if type(p.get(k)) is not bool: raise ValueError("invalid flag")
        return p[k]
    def enum(k, values):
        if p.get(k) not in values:raise ValueError("invalid direction")
        return p[k]
    def score(k):
        v=p.get(k)
        if type(v) is not int or not 0<=v<=(9 if flux else 7):raise ValueError("invalid score")
        return v
    def boxes(k,kinds):
        a=p.get(k)
        if not isinstance(a,list) or len(a)>(12 if flux else 5):raise ValueError("invalid boxes")
        out=[]
        for b in a:
            if not isinstance(b,dict) or b.get("kind") not in kinds:raise ValueError("invalid box")
            top=price(b.get("top"),False);bottom=price(b.get("bottom"),False)
            ago=b.get("bars_ago")
            if top<bottom or type(ago) is not int or not 0<=ago<=500:raise ValueError("invalid box geometry")
            out.append(dict(kind=b["kind"],top=top,bottom=bottom,bars_ago=ago))
        return out
    f=p.get("fib")
    if not isinstance(f,list) or len(f)>(10 if flux else 9):raise ValueError("invalid fibonacci")
    fib=[]
    for row in f:
        if not isinstance(row,dict) or type(row.get("ratio")) not in (float,int) or row["ratio"] not in ((0,.236,.382,.5,.618,.65,.705,.786,.886,1) if flux else (0,.382,.5,.618,.66,.71,.786,.882,1)):
            raise ValueError("invalid fibonacci ratio")
        fib.append(dict(ratio=row["ratio"],price=price(row.get("price"),False)))
    if flux:
        p=dict(p,armed=False,touched=False,active=p.get("signal") in ("BUY","SELL"),trade_side=p.get("signal"))
    out=dict(version=p["version"],symbol="XAUUSD",feed=feed,tf=tf,bar_time=t//1000,bar_close=close_t//1000,
             close=price(p.get("close"),False),zones=boxes("zones",{"DEMAND","SUPPLY"}),
             fvgs=boxes("fvgs",{"BULL FVG","BEAR FVG"}),fib=fib,armed=flag("armed"),touched=flag("touched"),
             bias=enum("bias",{"BUY","SELL","NEUTRAL"}),signal=enum("signal",{"BUY","SELL","NONE"}),
             trade_side=enum("trade_side",{"BUY","SELL","NONE"}),active=flag("active"),
             long_score=score("long_score"),short_score=score("short_score"))
    for k in ("support","resistance","selected","entry","sl","tp1","tp2"):
        out[k]=price(p.get(k))
    if out["active"]:
        e,sl,t1,t2=(out[k] for k in ("entry","sl","tp1","tp2"))
        if None in (e,sl,t1,t2) or not ((out["trade_side"]=="BUY" and sl<e<t1<t2) or (out["trade_side"]=="SELL" and t2<t1<e<sl)):
            raise ValueError("invalid active trade")
    if out["signal"]!="NONE" and (not out["active"] or out["signal"]!=out["trade_side"]):
        raise ValueError("inconsistent signal")
    if flux:
        out["ifvgs"]=boxes("ifvgs",{"BULL IFVG","BEAR IFVG"})
        impulses=p.get("impulse_zones")
        if not isinstance(impulses,list) or len(impulses)>30:
            raise ValueError("invalid impulse zones")
        out["impulse_zones"]=[]
        for b in impulses:
            if not isinstance(b,dict) or b.get("kind") not in ("BULL IZ","BEAR IZ"):
                raise ValueError("invalid impulse zone")
            top,bottom=price(b.get("top"),False),price(b.get("bottom"),False)
            start=b.get("start_time")
            if top<bottom or type(start) is not int or not 0<start<=t:
                raise ValueError("invalid impulse geometry")
            out["impulse_zones"].append(dict(kind=b["kind"],top=top,bottom=bottom,bars_ago=min(500,(t-start)//(tf*60000))))
        out["vwap"]=price(p.get("vwap"))
        out["bull_div"]=flag("bull_div")
        out["bear_div"]=flag("bear_div")
        if out["signal"]!="NONE" and out["long_score" if out["signal"]=="BUY" else "short_score"]<7:
            raise ValueError("FLUX signal below seven confirmations")
    return out

def assessment(snapshots,side,tf,now=None):
    """Advisory only. Does not vote, authorise or substitute for setup confirmation."""
    now=time.time() if now is None else now
    x=(snapshots or {}).get(str(tf))
    if not x or x.get("version")=="SDP_V4_FLUX" or not x.get("fresh") or now-x["bar_close"]>int(tf)*60+90:
        return {"state":"unavailable","reason":"no fresh matching-timeframe SDP snapshot"}
    direction=x["signal"] if x["signal"]!="NONE" else x["bias"] if x["armed"] and x["touched"] else "NEUTRAL"
    return {"state":"context","direction":direction,"agreement":direction==side if direction!="NEUTRAL" else None,
            "signal":x["signal"],"armed":x["armed"],"touched":x["touched"],"selected":x["selected"],
            "long_score":x["long_score"],"short_score":x["short_score"],"bar_close":x["bar_close"],
            "reason":"SDP V4 evidence only; independent entry confirmation required"}
