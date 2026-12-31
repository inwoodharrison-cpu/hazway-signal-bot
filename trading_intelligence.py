"""V18 advisory intelligence. No orders, alert sends, or live policy mutations.
Frozen research rules; confirmed spot bars only; probabilities never inferred from checks.
"""
import asyncio, datetime as dt, json, math, time
from collections import defaultdict
from statistics import median
from zoneinfo import ZoneInfo
from strong_policy import closed_minutes, complete_fives
from desk_forward import paper_result, metrics
VERSION="radar-v18.1"
UK=ZoneInfo("Europe/London")
LATEST={"state":"starting","version":VERSION}
FAMILIES=("Liquidity sweep","Supply/demand proxy","Trend pullback","Breakout/retest","FVG retracement","Opening range","Asia range","Mean reversion","Higher-timeframe reversal")

def aggregate(minutes,tf):
    step=tf*60; g=defaultdict(list)
    for b in minutes: g[b["time"]//step*step].append(b)
    return [{"time":t,"open":v[0]["open"],"high":max(x["high"] for x in v),"low":min(x["low"] for x in v),"close":v[-1]["close"]}
            for t,v in sorted(g.items()) if len(v)==tf and all(x["time"]==t+i*60 for i,x in enumerate(v))]

def trend(b):
    if len(b)<20: return "unavailable"
    a=sum(x["close"] for x in b[-5:])/5; z=sum(x["close"] for x in b[-20:])/20
    return "BUY" if a>z else "SELL" if a<z else "flat"

def levels(b,tf):
    if len(b)<21: return []
    prior=b[-21:-1]
    return [{"name":f"{tf}m prior range high","price":max(x["high"] for x in prior),"kind":"resistance"},
            {"name":f"{tf}m prior range low","price":min(x["low"] for x in prior),"kind":"support"}]

def session_ranges(rows,asof):
    date=dt.datetime.fromtimestamp(asof,UK).date()
    def window(label,h1,m1,h2,m2,tz=UK):
        local_date=dt.datetime.fromtimestamp(asof,tz).date()
        a=int(dt.datetime.combine(local_date,dt.time(h1,m1),tz).timestamp()); z=int(dt.datetime.combine(local_date,dt.time(h2,m2),tz).timestamp())
        if asof<z: return None
        b=[x for x in rows if a<=x["time"]<z]
        if len(b)!=(z-a)//60 or any(x["time"]!=a+i*60 for i,x in enumerate(b)): return None
        return {"name":label,"high":max(x["high"] for x in b),"low":min(x["low"] for x in b)}
    return {k:v for k,v in (("asia",window("Asia 00–07 UK",0,0,7,0)),("london",window("London 08:00–08:30 UK",8,0,8,30)),("ny",window("NY 08:20–08:50 local",8,20,8,50,ZoneInfo("America/New_York")))) if v}

def observe(rows,asof,tfs=(1,5,15)):
    bars={tf:aggregate(rows,tf) for tf in (5,15,60,240)}; bars[1]=rows
    trends={str(tf):trend(bars[tf]) for tf in (1,5,15,60,240)}
    lv=[x for tf in (5,15,60,240) for x in levels(bars[tf],tf)]
    ranges=session_ranges(rows,asof)
    for v in ranges.values():
        lv.extend([{"name":v["name"]+" high","price":v["high"],"kind":"resistance"},{"name":v["name"]+" low","price":v["low"],"kind":"support"}])
    if not rows: return {"state":"no data","opportunities":[],"levels":[],"trends":trends}
    px=rows[-1]["close"]
    lv.sort(key=lambda x:abs(x["price"]-px))
    for x in lv: x["distance"]=round(abs(px-x["price"]),2)
    opportunities=[]
    for tf in tfs:
        b=bars[tf]; step=tf*60
        if len(b)<23 or not 0<=asof-(b[-1]["time"]+step)<step or any(y["time"]-x["time"]!=step for x,y in zip(b[-23:],b[-22:])): continue
        last=b[-1]; prev=b[-2]; prior=b[-21:-1]; scale=median(x["high"]-x["low"] for x in prior)
        if scale<=0: continue
        hi=max(x["high"] for x in prior); lo=min(x["low"] for x in prior)
        short=sum(x["close"] for x in b[-6:-1])/5; long=sum(x["close"] for x in prior)/20
        for side in ("BUY","SELL"):
            buy=side=="BUY"; sign=1 if buy else -1
            edge=lo if buy else hi; extreme=last["low"] if buy else last["high"]
            body=sign*(last["close"]-last["open"])
            near=abs(last["close"]-edge)<=1.5*scale or abs(extreme-edge)<=scale
            sweep=sign*(edge-extreme)>.05*scale and sign*(last["close"]-edge)>0
            rejection=body>=.35*scale
            displacement=body>=1.2*scale
            ht=[x["price"] for x in lv if x["kind"]==("support" if buy else "resistance") and (x["name"].startswith("60m") or x["name"].startswith("240m"))]
            at_ht=any(abs(extreme-x)<=scale for x in ht)
            htf_align=trends["60"]==side
            flow=sign*(short-long)>0
            pull=last["low"]<=short<=last["close"] if buy else last["high"]>=short>=last["close"]
            breakout_edge=max(x["high"] for x in b[-23:-2]) if buy else min(x["low"] for x in b[-23:-2])
            broke=sign*(prev["close"]-breakout_edge)>0
            retest=last["low"]<=breakout_edge<=last["close"] if buy else last["high"]>=breakout_edge>=last["close"]
            gap_edge=None
            for j in range(len(b)-2,max(2,len(b)-8),-1):
                a,c=b[j-2],b[j]
                if c["time"]-a["time"]!=2*step: continue
                if buy and c["low"]>a["high"]: gap_edge=c["low"]; break
                if not buy and c["high"]<a["low"]: gap_edge=c["high"]; break
            gap_touch=gap_edge is not None and (last["low"]<=gap_edge<=last["close"] if buy else last["high"]>=gap_edge>=last["close"])
            mean=sum(x["close"] for x in prior)/20
            stretched=sign*(mean-extreme)>=2*scale
            tests=[
                ("Liquidity sweep",near,[("Prior range nearby",near),("Range swept and reclaimed",sweep),("Rejection candle",rejection)],extreme),
                ("Supply/demand proxy",at_ht,[("Higher-timeframe range boundary",at_ht),("Sweep/reclaim",sweep),("Rejection",rejection)],extreme),
                ("Trend pullback",flow and (pull or abs(last["close"]-short)<=scale),[("Local trend",flow),("1h trend alignment",htf_align),("Pullback to short mean",pull),("Rejection",rejection)],min(last["low"],prev["low"]) if buy else max(last["high"],prev["high"])),
                ("Breakout/retest",broke,[("Prior close broke range",broke),("Retest of break level",retest),("Rejection",rejection)],extreme),
                ("FVG retracement",gap_edge is not None and abs(last["close"]-gap_edge)<=2*scale,[("Recent three-candle imbalance",gap_edge is not None),("Retest",gap_touch),("Local trend",flow),("Rejection",rejection)],extreme),
                ("Mean reversion",stretched,[("Distance from mean",stretched),("Rejection",rejection),("Not against strong local flow",not (sign*(short-long)<-scale))],extreme),
                ("Higher-timeframe reversal",at_ht,[("Higher-timeframe boundary",at_ht),("Sweep/reclaim",sweep),("Displacement",displacement)],extreme)]
            for key,family in (("asia","Asia range"),("london","Opening range"),("ny","Opening range")):
                v=ranges.get(key)
                if not v: continue
                level=v["high"] if buy else v["low"]
                close_through=sign*(last["close"]-level)>0 and sign*(prev["close"]-level)<=0
                tests.append((family+" · "+key,abs(px-level)<=1.5*scale or close_through,[("Completed session range",True),("Close through boundary",close_through),("Displacement",displacement)],extreme))
            for name,watch,checks,stop_extreme in tests:
                if not watch: continue
                entry=round(last["close"],2); stop=round(stop_extreme-sign*.15*scale,2); risk=sign*(entry-stop)
                checks=checks+[("Stop within research cap",.1<=risk<=8),("At least 1R to nearest opposing proxy",not any(0<sign*(x["price"]-entry)<risk for x in lv if x["kind"]==("resistance" if buy else "support")))]
                confirmed=all(bool(v) for _,v in checks)
                r={"family":name,"side":side,"tf":tf,"confirmed_at":last["time"]+step,"stage":"research confirmed" if confirmed else "watch",
                    "checks":[{"name":k,"pass":bool(v)} for k,v in checks],"entry":entry,"sl":stop,
                    "tp1":round(entry+sign*2*risk,2),"tp2":round(entry+sign*3*risk,2),"risk":round(risk,2)}
                opportunities.append(r)
    opportunities.sort(key=lambda x:(x["stage"]!="research confirmed",-sum(y["pass"] for y in x["checks"]),x["tf"],x["family"]))
    return {"state":"observed","at":asof,"price":px,"trends":trends,"levels":lv[:20],"ranges":ranges,"opportunities":opportunities[:100],
            "scope":"Advisory range/imbalance proxies on closed bars; checks are not odds, no live approval."}

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS v18_radar_cases(
        id TEXT PRIMARY KEY, observed REAL NOT NULL, evidence TEXT NOT NULL, result TEXT)""")
    con.execute("CREATE INDEX IF NOT EXISTS v18_radar_time ON v18_radar_cases(observed)")

def persist(S,view,rows,now):
    with S.db() as con:
        schema(con)
        from opportunity_review import lifecycle, advance
        lifecycle(con,view,now)
        advance(con,rows,now)
        for x in view["opportunities"]:
            if x["stage"]!="research confirmed" or not 0<=now-x["confirmed_at"]<=150: continue
            key=json.dumps([VERSION,x["family"],x["tf"],x["side"],x["confirmed_at"]],separators=(",",":"))
            con.execute("INSERT OR IGNORE INTO v18_radar_cases VALUES(?,?,?,NULL)",(key,now,json.dumps(x,allow_nan=False)))
        for cid,observed,raw in con.execute("SELECT id,observed,evidence FROM v18_radar_cases WHERE result IS NULL AND observed>=?",(now-3*86400,)):
            x=json.loads(raw); result=paper_result(x,x,rows,observed,now)
            if result is not None: con.execute("UPDATE v18_radar_cases SET result=? WHERE id=? AND result IS NULL",(json.dumps(result),cid))
        con.execute("DELETE FROM v18_radar_cases WHERE observed<?",(now-35*86400,))

def study(S):
    groups=defaultdict(list); days=defaultdict(set); recent=[]
    with S.db() as con:
        schema(con)
        for at,raw,result in con.execute("SELECT observed,evidence,result FROM v18_radar_cases ORDER BY observed"):
            x=json.loads(raw); r=json.loads(result) if result else {"status":"pending"}
            key=x["family"]+" "+str(x["tf"])+"m"
            groups[key].append(r)
            if "R" in r: days[key].add(dt.datetime.fromtimestamp(at,UK).date().isoformat())
            recent.append({**x,"observed_at":at,"result":r})
    out={}
    for k,v in groups.items():
        m=metrics(v); n=m["resolved"]; day_count=len(days[k])
        # Eligibility is a review flag, NOT statistical significance or permission to trade.
        out[k]={**m,"days":day_count,"tp2_rate":m["statuses"].get("TP2",0)/n if n else None,
                "review_flag":"eligible for independent review" if n>=50 and day_count>=20 and m["avg_R"]>0 else "insufficient or non-positive evidence"}
    return {"version":VERSION,"groups":out,"recent":recent[-80:],"promotion":"manual only; independent non-overlapping holdout and cost stress required; no automated promotion"}

def historical(minutes,start,end):
    rows=closed_minutes(minutes,end); results=defaultdict(list); seen=set()
    # 5-minute chronological checkpoints; 1-minute research is prospective only.
    for i,b in enumerate(rows):
        t=b["time"]+60
        if t<start or t>=end or t%300: continue
        view=observe(rows[:i+1],t,(5,15))
        for x in view["opportunities"]:
            if x["stage"]!="research confirmed" or x["confirmed_at"]!=t: continue
            k=(x["family"],x["tf"],x["side"],t)
            if k in seen: continue
            seen.add(k)
            r=paper_result(x,x,rows,t,end) or {"status":"pending_at_end"}
            results[x["family"]+" "+str(x["tf"])+"m"].append(r)
    return {"version":VERSION,"scope":"Historical radar benchmark at five-minute checkpoints; correlated candidates, not a portfolio or full historical council.","groups":{k:metrics(v) for k,v in results.items()}}

def _fresh_oanda(quote,at):
    try:
        price,stamp=quote["price"],quote["timestamp"]
        return (quote.get("provider")=="oanda" and quote.get("status")=="STREAMING" and
                quote.get("streaming") is True and all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in (price,stamp))
                and price>0 and -3<=at-stamp<=15)
    except (KeyError,TypeError,ValueError,OverflowError):
        return False

def _observed_spread(quote,at):
    """Two-sided executable quote metadata, never a fill or execution guarantee."""
    try:
        stamp,bid,ask=(quote[k] for k in ("timestamp","bid","ask"))
        if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in (stamp,bid,ask)):
            raise ValueError("malformed quote")
        if not _fresh_oanda(quote,at) or not 0<bid<=ask:
            raise ValueError("not fresh two-sided OANDA")
        spread=round(ask-bid,5)
        return {"spread":f"{spread:g} USD · {round(spread/.1,3):g} Gold pips (OANDA quote)",
                "spread_state":"observed","spread_source":"OANDA XAU_USD bid/ask",
                "spread_usd":spread,"spread_age_s":round(max(0,at-stamp),2)}
    except (TypeError,KeyError,ValueError,OverflowError):
        return {"spread":"Fresh two-sided OANDA quote unavailable","spread_state":"unavailable",
                "spread_source":"OANDA XAU_USD bid/ask","spread_usd":None,"spread_age_s":None}

def status(S):
    # Read the existing quote once. Strip the private bid/ask before returning
    # even to an owner; only the derived spread is displayed in owner risk.
    raw=S.shared_quote(include_spread=True); at=time.time()
    q={k:v for k,v in raw.items() if k not in ("bid","ask")}
    spread=_observed_spread(raw,at)
    roster=S.desk_roster()
    from desk_accountability import calendar_block
    gate=calendar_block(S.agents.NEWS,at)
    with S.db() as con:
        open_rows=con.execute("SELECT side,status,entry,sl FROM signals WHERE status IN ('OPEN','TP1')").fetchall()
        from opportunity_review import report as opportunity_report
        tracks=opportunity_report(con,at)["tracks"]
    view=dict(LATEST)
    stamp=view.get("at")
    if view.get("state")=="observed":
        # Do not retain a current-looking research confirmation during a feed
        # failure, market closure or stale observation. Stored tracks and
        # prior model outcomes remain available through their separate records.
        status=q.get("status")
        problem=("market closed" if status=="MARKET CLOSED" else
                 "feed unavailable" if not _fresh_oanda(raw,at) else
                 "stale" if not isinstance(stamp,(int,float)) or isinstance(stamp,bool) or not math.isfinite(stamp) or not 0<=at-stamp<=150 else None)
        if problem:
            view={**view,"state":problem,"opportunities":[],"levels":[],"ranges":{},"trends":{},"price":None}
    return {"version":VERSION,"radar":view,"tracks":tracks,"quote":q,"calendar":gate or "clear",
            "telegram":(roster["roles"]["notifier"].get("evidence") or {}).get("state"),
            "stream_validation":S.STREAM.shadow_report(),"scanner":dict(S.agents.SCAN_TIMING),
            "regime":S.agents.INTEL.get("regime"),"risk":{"open_buy":sum(x[0]=="BUY" for x in open_rows),"open_sell":sum(x[0]=="SELL" for x in open_rows),
            **spread,"slippage":"no broker fills connected","exposure":"paper calls, not actual positions"},
            "policy":"All live signal gates unchanged; research radar cannot publish."}

async def loop(S):
    global LATEST
    last=None
    while True:
        try:
            spot=S._spot_snapshot()
            if spot and spot.get("source")=="spot" and S.agents.market_status()[0]:
                now=time.time(); rows=closed_minutes(spot["c1"],now)
                if rows and rows[-1]["time"]!=last and now-(rows[-1]["time"]+60)<=150:
                    view=await asyncio.to_thread(observe,rows,rows[-1]["time"]+60)
                    view["observed_at"]=time.time()
                    await asyncio.to_thread(persist,S,view,rows,time.time())
                    LATEST={**view,"version":VERSION}
                    last=rows[-1]["time"]
            elif not S.agents.market_status()[0]:
                LATEST={"version":VERSION,"state":"market closed","opportunities":[]}
        except Exception as e:
            print("V18_RADAR_ERROR",type(e).__name__,str(e)[:100],flush=True)
        await asyncio.sleep(5)
