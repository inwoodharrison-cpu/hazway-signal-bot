"""Calendar-only fail-closed recovery. No changes to signal timing windows."""
import datetime as dt
import email.utils
import logging
import os
import json
import httpx
from zoneinfo import ZoneInfo

UTC=dt.timezone.utc
NEW_YORK=ZoneInfo("America/New_York")
FF="Forex Factory"
TE="Trading Economics"
KEY="calendar_reliability_v1"
TTL=900
URL="https://api.tradingeconomics.com/calendar/country/united%20states"
log=logging.getLogger(__name__)

def parse_time(value, documented_utc=False):
    t=dt.datetime.fromisoformat(str(value).replace("Z","+00:00"))
    if t.tzinfo is None:
        if not documented_utc: raise ValueError("calendar timestamp lacks offset")
        t=t.replace(tzinfo=UTC)
    return t.astimezone(UTC)

def week_covers(events, now):
    """True while a Forex Factory week (Sunday to Saturday, New York) still says everything that matters.

    The feed is one week at a time and is replaced on Sunday. Markets are shut until Sunday 17:00 New York, so the finished
    week stays good until 15:00 (the scanner may lean on a verified calendar for two more hours). After that only the new
    week will do. Counting recent US events instead wrongly rejected a healthy feed over Christmas."""
    starts={}
    for e in events:
        day=parse_time(e["time"]).astimezone(NEW_YORK).date()
        sunday=day-dt.timedelta(days=(day.weekday()+1)%7)
        starts[sunday]=starts.get(sunday,0)+1
    if not starts: return False
    sunday=max(starts,key=starts.get)
    begin=dt.datetime.combine(sunday,dt.time(0),NEW_YORK)
    end=dt.datetime.combine(sunday+dt.timedelta(days=7),dt.time(15),NEW_YORK)
    week=[e for e in events if begin<=parse_time(e["time"])<end]
    usd=[e for e in week if e["country"]=="USD"]
    # A cut-off file must not pass: a real week has events on several days and more than US ones.
    days={parse_time(e["time"]).astimezone(NEW_YORK).date() for e in week}
    whole=len(week)>=20 and len(days)>=4 and len({e["country"] for e in week})>=4 and len(usd)>=3 and any(e["impact"]=="High" for e in usd)
    return whole and begin<=now<end

def normalize(rows, source, now):
    if not isinstance(rows,list) or not rows or len(rows)>2000:
        raise ValueError("empty or invalid calendar payload")
    out=[]; seen=set()
    for e in rows:
        if not isinstance(e,dict): raise ValueError("invalid event")
        if source==FF:
            title=e.get("title"); country=e.get("country"); impact=e.get("impact")
            if not title or not country or impact not in ("High","Medium","Low","Holiday"): raise ValueError("invalid event fields")
            t=parse_time(e["date"])
            f,p,a=e.get("forecast",""),e.get("previous",""),e.get("actual","")
        else:
            if e.get("Country")!="United States": raise ValueError("unexpected country")
            title=e.get("Event"); country="USD"; impact={1:"Low",2:"Medium",3:"High"}.get(e.get("Importance"))
            if not title or not impact or not e.get("CalendarId"): raise ValueError("invalid backup event fields")
            if impact=="High" and str(e.get("DateSpan"))!="0": raise ValueError("uncertain high impact event time")
            t=parse_time(e["Date"],True)
            f,p,a=e.get("Forecast",""),e.get("Previous",""),e.get("Actual","")
        k=(title,country,t.isoformat())
        if k in seen: continue
        seen.add(k)
        out.append(dict(title=title,country=country,impact=impact,time=t.isoformat(timespec="minutes"),forecast=f or "",previous=p or "",actual=a or ""))
    if source==FF and week_covers(out,now): return sorted(out,key=lambda e:e["time"])
    # Nonempty, current calendar, with USD event coverage; no empty-success or stale week.
    recent=[e for e in out if e["country"]=="USD" and now-dt.timedelta(days=3)<=parse_time(e["time"])<=now+dt.timedelta(days=7)]
    if len(recent)<3 or not any(e["impact"]=="High" for e in recent): raise ValueError("insufficient current USD coverage")
    if not any(abs((parse_time(e["time"])-now).total_seconds())<=36*3600 for e in recent): raise ValueError("calendar not current")
    return sorted(out,key=lambda e:e["time"])

def retry_delay(value,now):
    try:
        try: seconds=float(value)
        except (ValueError,TypeError): seconds=(email.utils.parsedate_to_datetime(value)-now).total_seconds()
        if not 0<=seconds<7*86400: raise ValueError()
        return max(300,seconds)
    except (ValueError,TypeError,OverflowError): return 900

def cache_fresh(row, now):
    try:
        return row.get("source") in (FF,TE) and 0<=(now-parse_time(row["at"])).total_seconds()<=TTL and bool(row.get("events"))
    except (KeyError,TypeError,ValueError): return False

def load(S):
    try: return S._settings_get(KEY) or {}
    except Exception: return {}

def save(S,state):
    try:
        with S.db() as con:
            con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)",(KEY,json.dumps(state,allow_nan=False)))
    except Exception: log.warning("HAZWAY_CALENDAR_STATE_SAVE_FAILED")

async def fetch(S,client,ff_url,headers,now):
    state=load(S); at=now.timestamp(); statuses={}
    for name,url,key in ((FF,ff_url,None),(TE,URL,os.getenv("TRADING_ECONOMICS_API_KEY","").strip())):
        if name==TE and not key:
            statuses[name]="not configured"; continue
        if at<float((state.get("retry") or {}).get(name,0)):
            statuses[name]="rate limited; waiting"; continue
        try:
            if name==FF: r=await client.get(url,headers=headers,timeout=10,follow_redirects=True)
            else: r=await client.get(url,params={"f":"json"},headers={"Authorization":key},timeout=12,follow_redirects=False)
            if r.status_code==429:
                state.setdefault("retry",{})[name]=at+retry_delay(r.headers.get("Retry-After"),now)
                statuses[name]="HTTP 429; retry deferred"
                log.warning("HAZWAY_CALENDAR_RATE_LIMIT provider=%s",name)
                save(S,state); continue
            r.raise_for_status()
            cal=normalize(r.json(),name,now)
            state["snapshot"]={"source":name,"at":now.isoformat(),"events":cal}
            state.setdefault("retry",{}).pop(name,None)
            statuses[name]="validated"; save(S,state)
            return cal,name,now.isoformat(),statuses
        except (httpx.HTTPError,ValueError,TypeError,KeyError) as exc:
            statuses[name]="request or validation failed: "+type(exc).__name__
            log.warning("HAZWAY_CALENDAR_UNAVAILABLE provider=%s error=%s",name,type(exc).__name__)
    row=state.get("snapshot") or {}
    if cache_fresh(row,now):
        statuses[row["source"]]="last verified snapshot; original timestamp retained"
        return row["events"],row["source"],row["at"],statuses
    return [],None,None,statuses

def previous_news(S,now):
    """Reuse previously validated desk snapshot only until original 15-minute TTL.
    This also protects a short restart without treating cached data as freshly fetched.
    """
    try:
        n=S._settings_get("news") or {}
        source=n.get("calendar_source") if "calendar_source" in n else FF
        at=n.get("calendar_at") if "calendar_at" in n else n.get("at")
        if n.get("calendar_valid") is not True or source not in (FF,TE) or source not in n.get("sources",[]): return None
        if not isinstance(n.get("risk_calendar"),list): return None
        if not 0<=(now-parse_time(at)).total_seconds()<=TTL: return None
        for e in n["risk_calendar"]:
            if e.get("country")!="USD" or e.get("impact")!="High" or not e.get("title"): return None
            parse_time(e["time"])
        upcoming=[e for e in n.get("upcoming",[]) if parse_time(e["time"])>now-dt.timedelta(minutes=5)]
        nxt=next((e for e in upcoming if e.get("impact")=="High"),None)
        mins=(parse_time(nxt["time"])-now).total_seconds()/60 if nxt else None
        recent=[(now-parse_time(e["time"])).total_seconds()/60 for e in n["risk_calendar"] if parse_time(e["time"])<=now]
        in_window=(mins is not None and 0<=mins<=30) or bool(recent and min(recent)<=15)
        return {**n,"calendar_source":source,"calendar_at":at,
                "upcoming":upcoming,"next_high":nxt,"mins_to_next":round(mins) if mins is not None else None,
                "blackout":in_window,"blackout_why":"High-impact calendar window (cached verified schedule)" if in_window else "",
                "calendar_health":{source:"last verified snapshot; original timestamp retained"}}
    except (AttributeError,TypeError,KeyError,ValueError): return None
