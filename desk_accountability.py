"""Operational contracts for reported Hazway roles and their shared workers.
Heartbeat is not proof of data freshness or trading performance.
"""
import datetime as dt
import math
import time

# Max operational heartbeat age, in seconds, not market data age.
ROLES = {
    "head":("Executive","Candidate arbitration","run",240),
    "coach":("Executive","Weekly performance review","coach_loop",420),
    "listener":("Trading","Confirmed setup detection","run",180),
    "structure":("Trading","Multi-timeframe structure","technical_loop",900),
    "liquidity":("Trading","Sweeps and liquidity levels","technical_loop",900),
    "smc":("Trading","Order blocks and imbalances","technical_loop",900),
    "atlas":("Trading","Key levels and target barriers","technical_loop",900),
    "manager":("Trading","Position supervision","manager_loop",180),
    "analyst":("Signals","Quant quality score","run",240),
    "dappa":("Signals","Dappzway context checks (shared scan worker)","run",240),
    "copy":("Signals","External signal research only","copy_loop",900),
    "crowd":("Signals","Retail positioning","intel_loop",2400),
    "tide":("Signals","CFTC positioning","intel_loop",25200),
    "researcher":("Research","Strategy testing","alpha_loop",5400),
    "optimizer":("Research","Parameter experiments","alpha_loop",5400),
    "vault":("Research","Long-horizon validation","vault_loop",1800),
    "risk":("Risk","Entry and capital protection","run",240),
    "regime":("Risk","Market regime","run",240),
    "health":("Operations","Service checks and backup","health_loop",420),
    "doctor":("Operations","Recovery monitoring","doctor_loop",420),
    "notifier":("Operations","Signal delivery","telegram_loop",420),
    "archive":("Treasury","Trade review and accounting","run",240),
    "news":("News and Macro","Economic calendar and headlines","herald_loop",900),
    "macro":("News and Macro","Dollar and yield context","intel_loop",900),
    "etf":("News and Macro","Gold fund flow context","intel_loop",5400),
}

TTL={"structure":300,"liquidity":300,"smc":300,"atlas":900,"regime":300,
     "macro":900,"etf":5400,"tide":25200,"crowd":2400,
     "real_yields":5400,"gold_vol":5400,"gld":5400}
SPOT_ONLY={"structure","liquidity","smc","atlas","regime"}

def age_of(stamp, now):
    try:
        if isinstance(stamp,bool):return None
        if isinstance(stamp,str):
            stamp=dt.datetime.fromisoformat(stamp.replace("Z","+00:00")).timestamp()
        age=now-float(stamp)
        return age if math.isfinite(age) and age>=-5 else None
    except (TypeError,ValueError,OverflowError): return None

def evidence_state(key, stamps, now):
    row=stamps.get(key) or {}
    age=age_of(row.get("at"),now)
    bar_age=age_of(row.get("bar_close"),now) if key in SPOT_ONLY else None
    valid=age is not None and age<=TTL[key] and (key not in SPOT_ONLY or
        (row.get("source")=="spot" and bar_age is not None and 0<=bar_age<=375))
    return {"state":"fresh" if valid else "unavailable" if age is None else "stale or non-spot",
            "age_s":round(max(0,age),1) if age is not None else None,
            "source":row.get("source"),"bar_age_s":round(bar_age,1) if bar_age is not None else None}

def usable_intel(intel, stamps, now):
    return {k:v for k,v in intel.items() if k in TTL and evidence_state(k,stamps,now)["state"]=="fresh"}

def calendar_block(news, now):
    source=news.get("calendar_source") if "calendar_source" in news else "Forex Factory"
    age=age_of(news.get("calendar_at") if "calendar_at" in news else news.get("at"),now)
    if age is None or age>900 or source not in ("Forex Factory","Trading Economics") or source not in (news.get("sources") or []) or news.get("calendar_valid") is not True:
        return "economic calendar unavailable or stale"
    for event in news.get("risk_calendar",[]):
        if event.get("impact")!="High" or event.get("country")!="USD": continue
        delta=age_of(event.get("time"),now)
        # age_of rejects future times, so parse the event separately.
        try:
            stamp=dt.datetime.fromisoformat(event["time"]).timestamp()
        except (KeyError,TypeError,ValueError,OverflowError): continue
        if -1800<=now-stamp<=900:
            return "high-impact USD release window: "+str(event.get("title","release"))[:80]
    from official_calendar import official_block
    return official_block(news,now)

def roster(agents, stamps, tasks, news, quote, market_open, now, telegram_ok=None):
    rows={}
    for key,(dept,job,loop,ttl) in ROLES.items():
        a=agents.get(key) or {}
        age=age_of(a.get("last"),now)
        worker=tasks.get(loop,"unreported")
        state="unreported" if age is None else "stale heartbeat" if age>ttl else "reported"
        if a.get("status")=="off": state="offline"
        if worker=="stopped": state="worker stopped"
        if not market_open and key in ("head","listener","analyst","dappa","risk","regime","manager","archive") and worker!="stopped":
            state="off-session"
        ev=evidence_state(key,stamps,now) if key in TTL else None
        if key=="news":
            source=news.get("calendar_source") if "calendar_source" in news else "Forex Factory"
            reported=source if source in ("Forex Factory","Trading Economics") and source in (news.get("sources") or []) else None
            ev={"state":"unavailable" if calendar_block(news,now)=="economic calendar unavailable or stale" else "fresh calendar",
                "age_s":age_of(news.get("calendar_at") if "calendar_at" in news else news.get("at"),now),"source":reported}
        if key=="listener":
            ev={"state":quote.get("status","UNAVAILABLE"),"age_s":quote.get("age_s"),"source":quote.get("source")}
        if key=="notifier":
            ev={"state":"connection verified" if telegram_ok else "not verified"}
        rows[key]={"department":dept,"job":job,"worker":loop,"worker_state":worker,
                   "heartbeat":state,"heartbeat_age_s":round(max(0,age),1) if age is not None else None,
                   "evidence":ev,"reported_status":a.get("status"),"note":a.get("note")}
    return {"total":len(rows),"registered_worker_loops":len({x["worker"] for x in rows.values()}),"roles":rows,"scope":"reported roles share worker loops; operational state, not proof of independent AI reasoning or profitable trading"}
