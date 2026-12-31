"""Paired live-captured paper entry timing; no publication, provider or broker calls.

Compare the same frozen candidate's next-open path against a bounded retest
and directional M1 confirmation, with an identical 100-pip first target,
cost model, stop geometry, and 300-pip runner. Start only from new captures.
"""
import hashlib
import json
import re
from collections import Counter, defaultdict
from copy import deepcopy
from . import target_study as T
from strong_policy import CHASE_PCT, closed_minutes

VERSION="paired-entry-timing-v1"
WINDOW=5*60
TARGET="100"
LIMIT=100
ORDER=("next_open","confirmed_retest")
ALIAS=re.compile(r"^Gold candidate [0-9a-f]{20} · ")

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS prospective_entry_timing(
        id TEXT PRIMARY KEY, observed REAL NOT NULL, state TEXT NOT NULL,
        done INTEGER NOT NULL, updated REAL NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS prospective_entry_timing_active ON prospective_entry_timing(done,updated)")

def identity(s):
    # Identical registry/generic copies are one opportunity; preserve differing
    # timeframe, direction or geometry. Never deduplicate distinct candidates
    # just because their outcomes happened to agree.
    return hashlib.sha256(json.dumps([VERSION, ALIAS.sub("",s["strategy"]),
        s["confirmed_at"],s["side"],s["tf"],s["raw_entry"],s["raw_risk"],s["stop"]],
        separators=(",",":"),allow_nan=False).encode()).hexdigest()

def save(con,prepared,now):
    schema(con)
    for _,source in prepared:
        # Same actual, fresh, risk-approved prepared observation; wider-stop
        # exploratory cohorts and already held candidates are not this study.
        if source.get("phase")!="awaiting_entry" or source.get("cap_pips")!=100:
            continue
        key=identity(source)
        s={"version":VERSION,"observed":source["observed"],"session":source["session"],
           "strategy":ALIAS.sub("",source["strategy"]),"side":source["side"],"first":source["first"],
           "baseline":deepcopy(source),"retest":{"phase":"waiting","cursor":source["first"],
             "deadline":source["first"]+WINDOW,"plan":deepcopy(source)}}
        con.execute("INSERT OR IGNORE INTO prospective_entry_timing VALUES(?,?,?,?,?)",
                    (key,source["observed"],json.dumps(s,allow_nan=False),0,now))

def _single(plan,bars,now):
    if plan.get("phase")=="finished":return plan
    out=T.advance_state(plan,bars,now)
    if "variants" in out:
        v=out["variants"].get(TARGET)
        if v is None:
            return {**out,"phase":"finished","reason":"missing target variant","entered":False}
        out["variants"]={TARGET:v}
        if v["status"]!="open":out["phase"]="finished"
    return out

def _finish_retest(r,reason,known=False):
    r.update(phase="finished",reason=reason,known_no_entry=known)

def advance_state(s,bars,now):
    s["baseline"]=_single(s["baseline"],bars,now)
    r=s["retest"];p=r["plan"]
    if r["phase"]=="waiting":
        sign=1 if s["side"]=="BUY" else -1
        limit=CHASE_PCT*p["raw_risk"]
        latest=max(bars,default=-1)
        for t in range(r["cursor"],r["deadline"],60):
            if latest<t or now<t+60:break
            b=bars.get(t)
            if b is None:
                _finish_retest(r,"missing confirmation minute");break
            if sign*((b["low"] if sign>0 else b["high"])-p["stop"])<=0:
                _finish_retest(r,"protective level touched before entry",True);break
            # Fixed first eligible close: candle touches the original entry
            # level then closes inside both frozen chase bounds in trade direction.
            low=max(p["raw_entry"]-limit,p["reference"]-limit)
            high=min(p["raw_entry"]+limit,p["reference"]+limit)
            touched=b["low"]<=p["raw_entry"]<=b["high"]
            directional=sign*(b["close"]-b["open"])>0
            if touched and directional and low<=b["close"]<=high:
                p["first"]=t+60
                r.update(phase="selected",confirmation_at=t+60)
                break
            r["cursor"]=t+60
        if r["phase"]=="waiting" and r["cursor"]>=r["deadline"]:
            _finish_retest(r,"no confirmation within five minutes",True)
    if r["phase"]=="selected":
        r["plan"]=_single(p,bars,now)
        if r["plan"]["phase"]=="finished":r["phase"]="finished"
    return s

def _path(plan):
    if plan.get("phase")!="finished":return "pending",None,False,False
    if plan.get("entered") is not True:
        reason=plan.get("reason","")
        known=reason in {"next open outside original chase allowance","next open risk outside selected research cap"}
        return ("no_entry" if known else "unknown"),(0. if known else None),False,False
    v=plan.get("variants",{}).get(TARGET,{})
    r=v.get("net_R")
    if not T.number(r):return "unknown",None,True,v.get("tp1_hit") is True
    return "resolved",r,True,v.get("tp1_hit") is True

def paths(s):
    base=_path(s["baseline"])
    r=s["retest"]
    if r["phase"]!="finished":other="pending",None,r["plan"].get("entered") is True,False
    elif "known_no_entry" in r:
        known=r["known_no_entry"]
        other=("no_entry" if known else "unknown"),(0. if known else None),False,False
    else:other=_path(r["plan"])
    return base,other

def advance(con,minutes,now):
    schema(con)
    bars={b["time"]:b for b in closed_minutes(minutes,now)}
    for key,raw in con.execute("SELECT id,state FROM prospective_entry_timing WHERE done=0 ORDER BY updated,id LIMIT ?",(LIMIT,)).fetchall():
        try:
            s=advance_state(json.loads(raw),bars,now)
            done=all(x[0]!="pending" for x in paths(s))
            con.execute("UPDATE prospective_entry_timing SET state=?,done=?,updated=? WHERE id=?",
                        (json.dumps(s,allow_nan=False),int(done),now,key))
        except (ValueError,TypeError,KeyError,OverflowError):
            # Corruption remains unknown, never a win or an avoided trade.
            con.execute("UPDATE prospective_entry_timing SET done=1,updated=? WHERE id=?",(now,key))
    con.execute("DELETE FROM prospective_entry_timing WHERE observed<? AND done=1",(now-T.RETENTION,))

def _aggregate(rows):
    paths_by_name={name:Counter() for name in ORDER}
    gains={name:[] for name in ORDER}
    paired=[];stressed=[];paired_days=set();rescued=avoided=0
    attribution={k:{"delta":[],"stress":[]} for k in ("both_entered","retest_only","next_open_only","neither_entered")}
    for s in rows:
        base,retest=paths(s)
        for name,(state,r,entered,hit),plan in zip(ORDER,(base,retest),(s["baseline"],s["retest"]["plan"])):
            c=paths_by_name[name]
            c[state]+=1;c["entered"]+=int(entered or plan.get("entered") is True)
            c["tp1_hits"]+=int(hit)
            if state=="resolved":gains[name].append(r)
        if base[1] is not None and retest[1] is not None:
            paired.append(retest[1]-base[1]);paired_days.add(int(s["observed"])//86400)
            def haircut(path,plan):
                if path[0]=="no_entry":return 0.
                risk,spread=plan.get("risk"),plan.get("spread")
                if T.number(risk) and risk>0 and T.number(spread) and spread>=0:return path[1]-(.1+.5*spread)/risk
                return None
            a=haircut(base,s["baseline"]);b=haircut(retest,s["retest"]["plan"])
            key=("both_entered" if base[0]==retest[0]=="resolved" else
                 "retest_only" if retest[0]=="resolved" else
                 "next_open_only" if base[0]=="resolved" else "neither_entered")
            bucket=attribution[key]
            bucket["delta"].append(retest[1]-base[1])
            if a is not None and b is not None:
                stressed.append(b-a);bucket["stress"].append(b-a)
            rescued+=int(base[0]=="no_entry" and retest[0]=="resolved")
            avoided+=int(base[0]=="resolved" and retest[0]=="no_entry")
    return {"opportunities":len(rows),"paths":{name:{**{k:paths_by_name[name][k] for k in ("pending","no_entry","unknown","resolved","entered","tp1_hits")},
             "resolved_R":round(sum(gains[name]),4) if gains[name] else None} for name in ORDER},
            "paired_known":len(paired),"paired_observed_utc_days":len(paired_days),"paired_delta_R":round(sum(paired),4) if paired else None,
            "paired_stressed_delta_R":round(sum(stressed),4) if paired and len(stressed)==len(paired) else None,
            "paired_delta_attribution":{k:{"known_pairs":len(v["delta"]),
                "delta_R":round(sum(v["delta"]),4) if v["delta"] else None,
                "stressed_delta_R":round(sum(v["stress"]),4) if v["delta"] and len(v["stress"])==len(v["delta"]) else None}
                for k,v in attribution.items()},
            "retest_resolved_when_next_open_no_entry":rescued,"retest_no_entry_when_next_open_resolved":avoided}

def report(con,now):
    out={"version":VERSION,"state":"not_initialized","activation":False,"target_pips":100,"retest_window_minutes":5,
         "scope":"Unique newly captured opportunities; same frozen stop and decision spread, modeled adverse slippage and 100p TP1/300p runner. Next-open versus first directional M1 candle touching original entry and closing in both frozen entry bands, followed by next open. No entry=0 only when known; gaps unknown. TP1 counts on completed paths; paired R only for both known paths; additional cost haircut uses 0.10 + half decision spread per resolved entry. Attribution separates both entered, retest only, next open only, and neither entered; positive delta from avoiding losses is not evidence of better fills. Not account returns, independent proof or broker fills."}
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospective_entry_timing'").fetchone():return out
    rows=[];bad=0;groups=defaultdict(list)
    for raw, in con.execute("SELECT state FROM prospective_entry_timing WHERE observed>=? AND observed<=?",(now-T.RETENTION,now)):
        try:
            s=json.loads(raw);paths(s)
            if s["version"]!=VERSION:raise ValueError("incorrect version")
            key=(s["session"],s["strategy"]);groups[key].append(s);rows.append(s)
        except (TypeError,ValueError,KeyError,OverflowError):bad+=1
    out.update(state="recorded",**_aggregate(rows),unknown_records=bad,
               groups=[{"session":session,"strategy":strategy,**_aggregate(rs)} for (session,strategy),rs in sorted(groups.items())])
    return out
