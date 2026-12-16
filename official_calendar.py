"""Free US official calendar cross-checks. Never certifies full calendar coverage."""
import asyncio
import calendar
import datetime as dt
import re
import time
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
import httpx

UTC=dt.timezone.utc
ET=ZoneInfo("America/New_York")
BLS="US Bureau of Labor Statistics"
BEA="US Bureau of Economic Analysis"
FED="Federal Reserve"
SOURCES=(BLS,BEA,FED)
URLS={BLS:"https://www.bls.gov/schedule/news_release/bls.ics",
      BEA:"https://apps.bea.gov/API/signup/release_dates.json"}
TTL=6*3600
POLL=1800
STATE={}
BLS_MAJOR={"Employment Situation","Consumer Price Index","Producer Price Index","Job Openings and Labor Turnover Survey","Employment Cost Index"}
BEA_MAJOR={"Gross Domestic Product","Personal Income and Outlays","U.S. International Trade in Goods and Services"}
UA={"User-Agent":"Mozilla/5.0 (Hazway economic calendar reader)"}

def event(source,title,stamp,impact,url):
    return {"source":source,"title":title,"time":stamp.astimezone(UTC).isoformat(timespec="minutes"),
            "country":"USD","impact":impact,"impact_basis":"Hazway selected release policy, not publisher rating",
            "url":url,"actual":"","forecast":"","previous":"","official_crosscheck":True}

def parse_bls(body,now):
    if not body.startswith("BEGIN:VCALENDAR") or "END:VCALENDAR" not in body or "Bureau of Labor Statistics" not in body:
        raise ValueError("invalid BLS calendar")
    body=re.sub(r"\r?\n[ \t]","",body)
    events=[]; dates=[]; blocks=re.findall(r"BEGIN:VEVENT\r?\n(.*?)END:VEVENT",body,re.S)
    if not blocks: raise ValueError("empty BLS calendar")
    for b in blocks:
        m=re.search(r"^SUMMARY:(.+)$",b,re.M); date=re.search(r"^DTSTART([^:]*):([^\r\n]+)",b,re.M)
        if not m or not date: raise ValueError("missing BLS date or title")
        title=m.group(1).strip(); params,value=date.groups()
        if value.endswith("Z"): stamp=dt.datetime.strptime(value,"%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        elif params in (";TZID=US-Eastern",";TZID=America/New_York"):
            stamp=dt.datetime.strptime(value,"%Y%m%dT%H%M%S").replace(tzinfo=ET)
        else: raise ValueError("unknown BLS timezone or missing time")
        dates.append(stamp)
        if title in BLS_MAJOR and now-dt.timedelta(days=2)<=stamp<=now+dt.timedelta(days=14):
            events.append(event(BLS,title,stamp,"High",URLS[BLS]))
    if not any(now-dt.timedelta(days=14)<=t<=now+dt.timedelta(days=14) for t in dates) or max(dates)<now+dt.timedelta(days=7):
        raise ValueError("BLS horizon stale or incomplete")
    return events

def parse_bea(body,now):
    if not isinstance(body,dict) or not BEA_MAJOR<=body.keys(): raise ValueError("missing BEA series")
    out=[]
    for name in sorted(BEA_MAJOR):
        dates=[]
        for raw in body[name]["release_dates"]:
            t=dt.datetime.fromisoformat(raw)
            if t.tzinfo is None: raise ValueError("unknown BEA timezone")
            dates.append(t)
            if now-dt.timedelta(days=2)<=t<=now+dt.timedelta(days=14):
                out.append(event(BEA,name,t,"High",URLS[BEA]))
        if not dates or not any(abs((t-now).total_seconds())<65*86400 for t in dates) or max(dates)<now+dt.timedelta(days=7):
            raise ValueError("BEA series stale or incomplete")
    return out

class FedParser(HTMLParser):
    """Read the Fed's accessible calendar columns rather than guessing meeting times."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth=0; self.section=""; self.heading=None; self.panel=None; self.col=None; self.paragraph=None; self.rows=[]
    def handle_starttag(self,tag,attrs):
        if tag=="h4": self.heading=[]
        if tag=="div":
            self.depth+=1
            classes=set(dict(attrs).get("class","").split())
            if "panel-body" in classes:
                self.panel={"depth":self.depth,"columns":{},"section":self.section}
            elif self.panel and self.col is None:
                for k in ("col-xs-2","col-xs-7","col-xs-3"):
                    if k in classes:
                        self.col={"depth":self.depth,"name":k,"parts":[]}; break
        if tag=="p" and self.col is not None and self.paragraph is None:
            self.paragraph=[]
    def handle_data(self,data):
        if self.heading is not None: self.heading.append(data)
        if self.paragraph is not None: self.paragraph.append(data)
    def handle_endtag(self,tag):
        if tag=="h4" and self.heading is not None:
            self.section=" ".join(" ".join(self.heading).split()); self.heading=None
        if tag=="p" and self.paragraph is not None:
            self.col["parts"].append(" ".join(" ".join(self.paragraph).split())); self.paragraph=None
        if tag=="div":
            if self.col is not None and self.col["depth"]==self.depth:
                self.panel["columns"][self.col["name"]]=self.col["parts"]
                self.col=None; self.paragraph=None
            if self.panel is not None and self.panel["depth"]==self.depth:
                self.rows.append(self.panel); self.panel=None
            self.depth-=1

def parse_fed(body,year,month,now,url):
    expected=f"{calendar.month_name[month]} {year}"
    if expected not in body or "Release Date(s):" not in body or "Federal Reserve" not in body:
        raise ValueError("invalid Federal Reserve month")
    p=FedParser(); p.feed(body)
    if not p.rows: raise ValueError("Federal Reserve calendar layout not recognized")
    out=[]
    for row in p.rows:
        col=row["columns"]; titles=col.get("col-xs-7",[])
        if not titles: continue
        title=titles[0]; section=row["section"]
        high=section=="FOMC Meetings" and title in ("FOMC Meeting","FOMC Minutes","FOMC Press Conference")
        advisory=section in ("Speeches","Testimony")
        if not (high or advisory): continue
        times=col.get("col-xs-2",[]); days=col.get("col-xs-3",[])
        if not times or not days:
            if high: raise ValueError("FOMC release missing time/date")
            continue
        try:
            clock=dt.datetime.strptime(times[0].replace(".","").upper(),"%I:%M %p").time()
            values=[int(x.strip()) for x in days[0].split(",")]
            for d in values:
                t=dt.datetime.combine(dt.date(year,month,d),clock,ET)
                if now-dt.timedelta(days=2)<=t<=now+dt.timedelta(days=14):
                    out.append(event(FED,title,t,"High" if high else "Medium",url))
        except (ValueError,TypeError):
            if high: raise ValueError("FOMC release time/date malformed")
    return out

def dedup(events):
    return sorted({(e["source"],e["title"],e["time"]):e for e in events}.values(),key=lambda e:(e["time"],e["source"],e["title"]))

async def refresh(client,source,now):
    if source==BLS:
        r=await client.get(URLS[BLS],headers=UA,timeout=12); r.raise_for_status()
        return parse_bls(r.text,now)
    if source==BEA:
        r=await client.get(URLS[BEA],headers=UA,timeout=12); r.raise_for_status()
        return parse_bea(r.json(),now)
    dates={(x.year,x.month) for x in (now-dt.timedelta(days=2),now,now+dt.timedelta(days=14))}
    events=[]
    for year,month in sorted(dates):
        url=f"https://www.federalreserve.gov/newsevents/{year}-{calendar.month_name[month].lower()}.htm"
        r=await client.get(url,headers=UA,timeout=12); r.raise_for_status()
        events.extend(parse_fed(r.text,year,month,now,url))
    return events

def snapshot(now=None):
    now=time.time() if now is None else now
    by={}; events=[]
    for source in SOURCES:
        d=STATE.get(source,{})
        at=d.get("verified_at")
        fresh=isinstance(at,(float,int)) and 0<=now-at<=TTL
        by[source]={"state":"verified" if fresh else "unavailable or stale",
                    "verified_at":at,"last_attempt":d.get("last_attempt"),"last_error":d.get("last_error"),
                    "selected_events":len(d.get("events",[])) if fresh else None}
        if fresh:
            events.extend({**e,"verified_at":at} for e in d.get("events",[]))
    return {"sources":by,"events":dedup(events),"scope":"Selected official US schedules only; cannot certify full economic calendar clearance. Local impact labels."}

def attach(news,now=None):
    now=time.time() if now is None else now
    s=snapshot(now); base=[x for x in news.get("city_calendar",[]) if not x.get("official_crosscheck")]
    # Preserve original source records, expose official cross-checks as separate provenance.
    upcoming=[e for e in s["events"] if dt.datetime.fromisoformat(e["time"]).timestamp()>=now]
    return {**news,"official_calendar":s,"city_calendar":sorted(base+upcoming,key=lambda x:x.get("time",""))}

def official_block(news,now):
    s=news.get("official_calendar") or {}
    for e in s.get("events",[]):
        try:
            at=e["verified_at"]; stamp=dt.datetime.fromisoformat(e["time"])
            if e.get("source") not in SOURCES or not isinstance(at,(int,float)) or not 0<=now-at<=TTL or stamp.tzinfo is None: continue
            if e.get("country")=="USD" and e.get("impact")=="High" and -1800<=now-stamp.timestamp()<=900:
                return "official USD release window: "+e["source"]+" · "+e["title"][:80]
        except (KeyError,TypeError,ValueError,OverflowError): continue
    return None

async def poll(S):
    async with httpx.AsyncClient(follow_redirects=False) as client:
        while True:
            now=dt.datetime.now(UTC)
            async def one(source):
                d=STATE.setdefault(source,{})
                if now.timestamp()<d.get("retry_at",0): return
                d["last_attempt"]=now.timestamp()
                try:
                    events=dedup(await refresh(client,source,now))
                    d.update(verified_at=now.timestamp(),events=events,last_error=None)
                except httpx.HTTPStatusError as e:
                    d["last_error"]="HTTP "+str(e.response.status_code)
                    if e.response.status_code==429:
                        from calendar_reliability import retry_delay
                        d["retry_at"]=now.timestamp()+retry_delay(e.response.headers.get("Retry-After"),now)
                except Exception as e:
                    d["last_error"]=type(e).__name__
            await asyncio.gather(*(one(s) for s in SOURCES))
            # No feed or DB access on scanner path. Preserve primary news state.
            S.agents.NEWS.update(attach(S.agents.NEWS))
            print("HAZWAY_OFFICIAL_CALENDAR",snapshot()["sources"],flush=True)
            await asyncio.sleep(POLL)

def install(S):
    from fastapi.responses import JSONResponse
    @S.app.on_event("startup")
    async def start():
        if S.SIGNAL_MODE=="paper":
            S.app.state.official_calendar_task=asyncio.create_task(poll(S))
    @S.app.get("/api/desk/official-calendar")
    def report():
        return JSONResponse(snapshot(),headers={"Cache-Control":"no-store"})
