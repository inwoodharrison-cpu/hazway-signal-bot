"""Read-only HayZ-inspired trade room, reusing native Hazway feeds and tools.
No publication, execution, strategy promotion or writes to trade data.
"""
import asyncio
import datetime as dt
import math
import time
import threading
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo
from scanner import trade_room_intel as TI
from scanner.shared_trade_plan import compose
from scanner.elder_context import _price_window

VERSION="trade-room-v1"
FED={}
UTC=dt.timezone.utc
TF=(1,5,15,30,60,120,240,1440)
_SHARED_LOCK=threading.Lock()
_SHARED_CACHE=None

def finite(v):
    return type(v) in (int,float) and math.isfinite(v)

def iso_time(v):
    try:
        t=dt.datetime.fromisoformat(v.replace("Z","+00:00"))
        return t.timestamp() if t.tzinfo is not None else None
    except (ValueError,TypeError,AttributeError,OverflowError):
        return None

def daily_date(v,now):
    try:
        age=(dt.datetime.fromtimestamp(now,UTC).date()-dt.date.fromisoformat(v)).days
        return 0<=age<=7
    except (ValueError,TypeError,OverflowError):
        return False

def bias(change,threshold,sign):
    return 0 if abs(change)<threshold else sign*(1 if change>0 else -1)

def sessions(now):
    out=[]
    for name,zone,start,end in (("Tokyo","Asia/Tokyo",9,18),("London","Europe/London",8,17),("New York","America/New_York",8,17)):
        tz=ZoneInfo(zone);local=dt.datetime.fromtimestamp(now,tz)
        def window(day,h):return dt.datetime.combine(day,dt.time(h),tz)
        day=local.date();a,b=window(day,start),window(day,end)
        active=local.weekday()<5 and a<=local<b
        if active: nxt=b
        else:
            while day.weekday()>=5 or window(day,start)<=local: day+=dt.timedelta(days=1)
            nxt=window(day,start)
        out.append({"name":name,"timezone":zone,"active":active,"next":nxt.timestamp(),
                    "countdown_seconds":max(0,int(nxt.timestamp()-now))})
    return out

def native_snapshot(broker,now):
    """Use completed native MID bars only; never mark a stale cache as live."""
    quote=broker.snapshot(now)
    if not quote.get("fresh") or not str(quote.get("source","")).startswith("OANDA "):
        return None,{"state":"unavailable","reason":"OANDA stream not fresh"}
    q=quote.get("quote") or {};px=q.get("price");stamp=q.get("timestamp")
    if not finite(px) or px<=0 or not finite(stamp) or not 0<=now-stamp<=15:
        return None,{"state":"unavailable","reason":"native quote missing or stale"}
    bars={}
    for tf in (1,5,15,60,240,1440):
        at=broker.history_at.get(tf)
        if not finite(at) or not 0<=now-at<=(120 if tf in (1,5) else 600):continue
        bars[tf]=[dict(b) for b in broker.history.get(tf,[])[-(1800 if tf==1 else 600):] if isinstance(b,dict)]
    for derived,base in ((30,15),(120,60)):
        end=int(now)//(derived*60)*(derived*60)
        grouped={}
        for r in bars.get(base,[]):
            t=r.get("time")
            if type(t) is not int or not r.get("complete") or t+base*60>end:continue
            grouped.setdefault(t//(derived*60)*(derived*60),[]).append(r)
        bars[derived]=[]
        for t,pair in sorted(grouped.items()):
            if len(pair)!=2 or sorted(r["time"] for r in pair)!=[t,t+base*60]:continue
            pair.sort(key=lambda r:r["time"])
            if not all(all(finite(r.get(k)) for k in ("open","high","low","close")) and 0<r["low"]<=min(r["open"],r["close"])<=max(r["open"],r["close"])<=r["high"] for r in pair):continue
            bars[derived].append({"time":t,"open":pair[0]["open"],"high":max(r["high"] for r in pair),"low":min(r["low"] for r in pair),"close":pair[-1]["close"],"complete":True})
    return {"source":"oanda","sym":"XAUUSD","price_basis":"mid","observed_at":now,"bars":bars},{"state":"streaming","price":px,"at":stamp,"source":quote["source"]+" midpoint"}

def macro(intel,now):
    rows=[]
    def add(key,label,value,change,score,source,at,unit="",change_unit=""):
        observed=finite(value) and finite(change) and score in (-1,0,1)
        rows.append({"key":key,"label":label,"value":value if observed else None,"change":change if observed else None,
                     "score":score if observed else None,"at":at if observed else None,"source":source,
                     "unit":unit,"change_unit":change_unit,"state":"observed" if observed else "unavailable"})
    market={m.get("key"):m for m in (intel.get("macro") or {}).get("markets",[]) if isinstance(m,dict)}
    for key,label,source,sign,threshold,unit in (("dxy","Dollar index","OANDA six-pair DXY synthetic",-1,.08,""),
            ("silver","Silver","OANDA XAG/USD",1,.15,"USD"),
            ("us10y","US nominal 10Y","Yahoo Finance ^TNX",-1,.4,"%")):
        m=market.get(key,{})
        stamp=m.get("closed_at");ch=m.get("chg_4h_pct")
        valid=finite(stamp) and 0<=now-stamp<=2700 and finite(ch)
        add(key,label,m.get("last") if valid else None,ch if valid else None,bias(ch,threshold,sign) if valid else None,source,stamp,unit,"% / 4h")
    r=intel.get("real_yields") or {};ch=r.get("chg_5d_bp");valid=daily_date(r.get("date"),now) and finite(ch)
    add("real_yield","10Y real yield",r.get("real_10y") if valid else None,ch if valid else None,bias(ch,5,-1) if valid else None,"FRED DFII10",r.get("date"),"%","bp / 5 observations")
    ch=FED.get("change_bp");valid=daily_date(FED.get("date"),now) and finite(ch)
    add("fed","Effective Fed funds rate",FED.get("rate") if valid else None,ch if valid else None,bias(ch,5,-1) if valid else None,"FRED DFF",FED.get("date"),"%","bp / 5 observations")
    g=intel.get("gld") or {};ch=g.get("chg_5d_t");date=str(g.get("date",""))[:10];valid=daily_date(date,now) and finite(ch)
    add("gld","GLD holdings",g.get("tonnes") if valid else None,ch if valid else None,bias(ch,3,1) if valid else None,"SPDR Gold Trust",date,"t","t / 5 observations")
    scores=[r["score"] for r in rows if r["score"] is not None]
    total=sum(scores)
    return {"factors":rows,"score":total if len(scores)>=4 else None,"available":len(scores),"possible":len(rows),
            "bias":("bullish lean" if total>0 else "bearish lean" if total<0 else "mixed") if len(scores)>=4 else "insufficient data",
            "scope":"Illustrative equal-weight context, not a calibrated forecast. Correlated factors; no trade signals."}

def calendar(news,now):
    import official_calendar as O
    import news as N
    snapshot=O.snapshot(now);primary=iso_time(news.get("calendar_at"))
    valid=primary is not None and 0<=now-primary<=1800 and news.get("calendar_valid") is True
    raw=[dict(e) for e in news.get("city_calendar",[]) if isinstance(e,dict) and not e.get("official_crosscheck")] if valid else []
    rows=[];seen=set()
    for e in raw+snapshot.get("events",[]):
        at=iso_time(e.get("time"))
        if at is None or not now-86400<=at<=now+7*86400:continue
        title=str(e.get("title",""))[:160];key=(at,title.lower(),e.get("country"))
        if not title or key in seen:continue
        seen.add(key)
        info=N.city_calendar_events([e],dt.datetime.fromtimestamp(now-86400,UTC))
        n=info[0] if info else e
        rows.append({"time":at,"title":title,"country":str(e.get("country",""))[:8],"impact":str(e.get("impact",""))[:16],
                     "actual":str(e.get("actual") or "")[:48],"forecast":str(e.get("forecast") or "")[:48],
                     "previous":str(e.get("previous") or "")[:48],"source":str(e.get("source") or news.get("calendar_source") or "calendar")[:80],
                     "above_forecast":n.get("above_forecast"),"below_forecast":n.get("below_forecast"),
                     "expect":n.get("expect") or "No directional model for this event"})
    return {"events":sorted(rows,key=lambda e:e["time"])[:100],"primary_fresh":valid,"official_sources":snapshot.get("sources",{}),
            "scope":"Selected releases only; actual, forecast and previous are shown only when present. Directions are conditional heuristics, not predictions."}

def zones_from_watch(watch,price,now):
    if not finite(price) or not isinstance(watch,dict) or not finite(watch.get("checked_at")) or not 0<=now-watch["checked_at"]<=120:
        return {"state":"unavailable","zones":[],"next":"Wait for fresh scanner zones."}
    zones=[]
    for z in watch.get("zones",[]):
        if not isinstance(z,dict):continue
        top,bottom,born=z.get("top"),z.get("bottom"),z.get("born")
        if not all(finite(v) for v in (top,bottom,born)) or not 0<bottom<=top or not 0<=born<=now or z.get("color") not in ("orange","blue","purple") or z.get("side") not in (1,-1):continue
        distance=max(0,price-top,bottom-price)
        zones.append({"color":z["color"],"side":"demand" if z["side"]==1 else "supply","top":top,"bottom":bottom,
                      "born":born,"zone_key":str(z.get("key") or "")[:128],"distance":distance,"at_zone":distance==0, "kind":{"orange":"M5 supply/demand","blue":"M15 fair value gap","purple":"Previous-week profile level"}[z["color"]]})
    zones.sort(key=lambda z:z["distance"])
    return {"state":"observed","as_of":watch["checked_at"],"zones":zones[:12],
            "next":"At a scanner zone. Watch a completed M1 reclaim and structure confirmation; do not chase." if any(z["at_zone"] for z in zones) else "Monitor nearest active zone; do not assume a reaction." if zones else "No active strong zone available."}

def technical_window(snap,tf,now):
    """Allow an entirely scheduled closure, never an unexplained trading-time hole."""
    from agent_market_data import scheduled_closed
    end=int(now)//(tf*60)*(tf*60);step=tf*60
    rows={}
    for r in snap["bars"].get(tf,[]):
        t=r.get("time")
        if type(t) is not int or t%step or t+step>end or r.get("complete") is not True:continue
        if not all(finite(r.get(k)) for k in ("open","high","low","close")) or not 0<r["low"]<=min(r["open"],r["close"])<=max(r["open"],r["close"])<=r["high"]:continue
        if t in rows and rows[t]!=r:return []
        rows[t]=r
    picked=[]
    for t in range(end-step,end-step*90,-step):
        if t in rows:
            picked.append(rows[t])
            if len(picked)==30:return list(reversed(picked))
        elif not all(scheduled_closed(x,"OANDA") for x in range(t,t+step,60)):
            return []
    return []

def previous_levels(snap,now):
    if not snap:return []
    daily=[r for r in snap["bars"].get(1440,[]) if r.get("complete") is True and type(r.get("time")) is int and r["time"]+86400<=now and all(finite(r.get(k)) for k in ("open","high","low","close")) and 0<r["low"]<=min(r["open"],r["close"])<=max(r["open"],r["close"])<=r["high"]]
    if not daily:return []
    latest=max(daily,key=lambda b:b["time"]);out=[{"name":"Latest completed daily high","price":latest["high"],"time":latest["time"],"tf_minutes":1440},{"name":"Latest completed daily low","price":latest["low"],"time":latest["time"],"tf_minutes":1440}]
    today=dt.datetime.fromtimestamp(now,UTC).date()
    start=dt.datetime.combine(today-dt.timedelta(days=today.weekday()+7),dt.time(),UTC).timestamp()
    week=[r for r in daily if start<=r["time"]<start+7*86400]
    # A previous week may be shortened by holiday closes: report observed native bars, not unsampled levels.
    if len(week)>=4:
        out.extend([{"name":"Previous UTC week observed high","price":max(r["high"] for r in week),"time":start,"tf_minutes":10080},{"name":"Previous UTC week observed low","price":min(r["low"] for r in week),"time":start,"tf_minutes":10080}])
    first=today.replace(day=1);last=first-dt.timedelta(days=1)
    month_start=dt.datetime.combine(last.replace(day=1),dt.time(),UTC).timestamp()
    month_end=dt.datetime.combine(first,dt.time(),UTC).timestamp()
    month=[r for r in daily if month_start<=r["time"]<month_end]
    if len({r["time"] for r in month})>=15:
        out.extend([{"name":"Previous UTC month observed high","price":max(r["high"] for r in month),"time":month_start,"tf_minutes":43200},
                    {"name":"Previous UTC month observed low","price":min(r["low"] for r in month),"time":month_start,"tf_minutes":43200}])
    # Current or most recent local weekday session, only with complete native M1 coverage.
    for label,zone,start_hour,end_hour in (("Tokyo","Asia/Tokyo",9,18),("London","Europe/London",8,17),("New York","America/New_York",8,17)):
        tz=ZoneInfo(zone);local=dt.datetime.fromtimestamp(now,tz);day=local.date()
        while day.weekday()>=5 or dt.datetime.combine(day,dt.time(start_hour),tz)>local:day-=dt.timedelta(days=1)
        start=int(dt.datetime.combine(day,dt.time(start_hour),tz).timestamp())
        end=min(int(now)//60*60,int(dt.datetime.combine(day,dt.time(end_hour),tz).timestamp()))
        count=(end-start)//60
        if count<=0 or count>600:continue
        cov,rows=_price_window(snap,1,end,count)
        if cov["state"]=="complete":
            out.extend([{"name":label+" observed session high","price":max(r["high"] for r in rows),"time":end,"tf_minutes":1},
                        {"name":label+" observed session low","price":min(r["low"] for r in rows),"time":end,"tf_minutes":1}])
    return out

def scanner_context(S,now):
    """Read only current scanner evidence. Do not poll providers, query private credentials,
    recalculate a trade decision, or alter any scanner flags."""
    from scanner.signal_coverage import current as coverage
    signal_coverage=coverage(S,now)
    sc=getattr(S,"SCANNER",None)
    if sc is None:return {"status":"unavailable","candidates":[],"signal_coverage":signal_coverage}
    state=getattr(sc,"state",None)
    if not isinstance(state,dict):return {"status":"unavailable","candidates":[],"signal_coverage":signal_coverage}
    stamp=state.get("now")
    if not finite(stamp) or not 0<=now-stamp<=200:return {"status":"stale" if finite(stamp) else "unavailable","scan_at":stamp if finite(stamp) else None,"candidates":[],"signal_coverage":signal_coverage}
    out=[]
    seen=set()
    for key in ("cards","rest"):
        rows=state.get(key) or []
        if not isinstance(rows,list):continue
        for row in rows:
            if not isinstance(row,dict) or row.get("sym")!="XAUUSD" or row.get("side") not in ("BUY","SELL"):continue
            v=row.get("verdict") or {};p=row.get("plan") or {}
            if not isinstance(v,dict) or not isinstance(p,dict):continue
            setup=str(p.get("tag") or "")[:80];origin=str(row.get("origin") or "")[:60];side=row["side"]
            identity=(side,setup,origin)
            if identity in seen:continue
            seen.add(identity);out.append({"side":side,"setup":setup,"origin":origin,"pass":v.get("pass") if type(v.get("pass")) is bool else None,"reason":str(v.get("why") or "")[:240]})
            if len(out)>=12:break
        if len(out)>=12:break
    news=getattr(getattr(sc,"news",None),"ok",None)
    return {"status":"fresh","scan_at":stamp,"auto":bool(getattr(sc,"auto",False)),"paused":bool(getattr(sc,"paused",False)),"gold_mode":bool(getattr(sc,"gold_mode",False)),"news_ok":news if type(news) is bool else None,"candidates":out,"signal_coverage":signal_coverage}

def zone_reaction(S,plan,now):
    """Read the existing live watch, not a second or retrospective signal detector."""
    z=plan.get("poi") or {};key=z.get("zone_key")
    if not key or plan.get("state")!="observed" or not callable(getattr(S,"db",None)):
        return {"state":"unavailable","scope":"No matching forward watch verified"}
    try:
        from contextlib import closing
        with closing(S.db()) as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("PRAGMA busy_timeout=150")
            row=con.execute("SELECT zone_key,side,top,bottom,born,opened,quote_at,status,m1_at,m5_at,reason FROM gold_zone_watch WHERE zone_key=? AND opened>=? AND opened<=? ORDER BY opened DESC LIMIT 1",(key,now-600,now)).fetchone()
        if row is None:return {"state":"waiting","scope":"No live stream touch recorded in the last ten minutes"}
        r=dict(row)
        if r["side"]!=("BUY" if z["side"]=="demand" else "SELL") or r["top"]!=z["top"] or r["bottom"]!=z["bottom"] or r["born"]!=z["born"] or not finite(r["opened"]) or not finite(r["quote_at"]) or not 0<=r["opened"]-r["quote_at"]<=25:
            return {"state":"unavailable","scope":"Watch provenance mismatch"}
        closes={tf:r[col] for tf,col in (("M1","m1_at"),("M5","m5_at")) if finite(r[col]) and r["opened"]<=r[col]<=now}
        state="confirmed_research" if r["status"]=="CONFIRMED" and closes else "watching" if r["status"]=="WATCH" else "invalidated" if r["status"]=="INVALIDATED" else "expired"
        return {"state":state,"touch_at":r["opened"],"confirmed":closes if state=="confirmed_research" else {},
                "reason":str(r.get("reason") or "")[:200],"scope":"Recorded forward OANDA zone watch; confirmation is separate research, not a trade call."}
    except Exception:
        return {"state":"unavailable","scope":"Recorded zone watch unavailable"}

def build(S,now):
    snap,quote=native_snapshot(S.BROKER,now)
    tech=[];charts={}
    for tf in TF:
        rows=(snap or {}).get("bars",{}).get(tf,[])
        closed=[{k:r[k] for k in ("time","open","high","low","close")} for r in rows if r.get("complete") is True and all(finite(r.get(k)) for k in ("time","open","high","low","close")) and r["time"]+tf*60<=now and 0<r["low"]<=min(r["open"],r["close"])<=max(r["open"],r["close"])<=r["high"]]
        charts[str(tf)]=closed[-100:]
        if snap:
            b=technical_window(snap,tf,now)
            if b:
                import smc
                st=smc.structure_tf(b,tf)
                tech.append({"tf":tf,"state":"observed" if st.get("trend")!="?" else "unavailable",
                             "trend":st.get("trend") if st.get("trend")!="?" else None,"as_of":b[-1]["time"]+tf*60,
                             "evidence_version":smc.TECHNICAL_VERSION})
                continue
        tech.append({"tf":tf,"state":"unavailable","trend":None})
    watch=getattr(getattr(getattr(S,"SCANNER",None),"zone_watch",None),"zone_snapshot",{})
    poi=zones_from_watch(watch,quote.get("price"),now)
    levels=[]
    if snap:
        cov,b=_price_window(snap,15,int(now)//900*900,26)
        if cov["state"]=="complete":
            lo=min(r["low"] for r in b);hi=max(r["high"] for r in b)
            if hi>lo:
                levels=[{"ratio":r,"from_low":lo+(hi-lo)*r,"from_high":hi-(hi-lo)*r} for r in (.5,.618,.705,.786,.882)]
    directions=[t["trend"] for t in tech if t["tf"] in (15,60,240) and t["state"]=="observed"]
    verdict=("bullish structure" if len(directions)==3 and all(x=="UP" for x in directions) else "bearish structure" if len(directions)==3 and all(x=="DOWN" for x in directions) else "mixed or ranging" if len(directions)==3 else "insufficient confirmed context")
    analysis=TI.observe(snap,now);fundamentals=macro(S.agents.INTEL or {},now)
    scanner=scanner_context(S,now);previous=previous_levels(snap,now)
    plan=compose(quote=quote,poi=poi,analysis=analysis,verdict=verdict,fundamentals=fundamentals,
                 scanner=scanner,charts=charts,previous_levels=previous,snapshot=snap,now=now)
    reaction=zone_reaction(S,plan,now);plan["reaction"]=reaction
    if reaction["state"]=="confirmed_research":plan["coach"]="Forward "+"/".join(reaction["confirmed"])+" reclaim recorded as research. Check the actual Scanner decision; no entry inferred."
    elif reaction["state"]=="watching":plan["coach"]="Live zone touch recorded; waiting for a confirmed reclaim. "+reaction.get("reason","")
    elif reaction["state"]=="invalidated":plan["coach"]="The forward watch was invalidated; do not treat the touch as an entry."
    plan["snapshot_id"]=hashlib.sha256(json.dumps(plan,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()[:12]
    return {"version":VERSION,"as_of":now,"mode":"paper research only","quote":quote,"sessions":sessions(now),
            "market_open":bool(S.agents.market_status()[0]),"scanner_context":scanner,"analysis":analysis,"poi":poi,"fib":levels,"previous_levels":previous,"verdict":verdict,
            "technicals":tech,"charts":charts,"fundamentals":fundamentals,"news":calendar(S.agents.NEWS or {},now),"shared_plan":plan}

def shared_snapshot(S,now=None):
    """One bounded immutable-by-convention snapshot across owner views and Jarvis."""
    global _SHARED_CACHE
    now=time.time() if now is None else now
    with _SHARED_LOCK:
        if _SHARED_CACHE and _SHARED_CACHE[0] is S and 0<=now-_SHARED_CACHE[1]<=2:
            cached=_SHARED_CACHE[2];q=cached["quote"]
            if q.get("state")!="streaming" or finite(q.get("at")) and 0<=now-q["at"]<=15:
                return cached
        data=build(S,now)
        _SHARED_CACHE=(S,now,data)
        return data

def fed_fetch():
    import feeds
    rows=feeds.fred("DFF",keep=10)
    if len(rows)<6:return {}
    date,value=rows[-1];change=round((value-rows[-6][1])*100,2)
    if not finite(value) or not finite(change):return {}
    return {"date":date,"rate":value,"change_bp":change}

async def fed_loop():
    while True:
        try:
            row=await asyncio.to_thread(fed_fetch)
            if row:FED.update(row)
        except Exception:pass
        await asyncio.sleep(3600)

def install(S):
    from fastapi import Request
    from fastapi.responses import HTMLResponse,JSONResponse
    import hazway_brand
    @S.app.get("/trade-room",response_class=HTMLResponse)
    def room():
        # Both assets are served immutable; fingerprint them exactly as Scanner
        # does so a phone cannot pin the earlier Jarvis implementation.
        from scanner.service import page_file
        import re
        here=Path(__file__).parent
        html=Path(__file__).with_name("trade_room.html").read_text()
        html=re.sub(r"/scanner-file/([a-z.0-9]+)",lambda m:f"{m[0]}?v={page_file(here,m[1])[1]}",html)
        return HTMLResponse(html.replace("</head>",hazway_brand.tags("desk",False)+"</head>",1),headers={"Cache-Control":"no-store","X-Frame-Options":"SAMEORIGIN","Content-Security-Policy":"frame-ancestors 'self'","X-Content-Type-Options":"nosniff"})
    @S.app.get("/api/desk/trade-room")
    def data(request:Request):
        hdr={"Cache-Control":"private, no-store","Vary":"Cookie","X-Content-Type-Options":"nosniff"}
        if not (S.broker_display_enabled() and S.broker_authorized(request)):
            return JSONResponse({"detail":"Owner sign-in required"},status_code=401,headers=hdr)
        return JSONResponse(shared_snapshot(S),headers=hdr)
    @S.app.get("/api/desk/shared-plan")
    def shared_plan(request:Request):
        hdr={"Cache-Control":"private, no-store","Vary":"Cookie","X-Content-Type-Options":"nosniff"}
        if not (S.broker_display_enabled() and S.broker_authorized(request)):
            return JSONResponse({"detail":"Owner sign-in required"},status_code=401,headers=hdr)
        return JSONResponse(shared_snapshot(S)["shared_plan"],headers=hdr)
    @S.app.on_event("startup")
    async def _fed():
        from scanner.worker_supervisor import start as continuous_start
        continuous_start(S,"trade_room_fed_task",fed_loop)
