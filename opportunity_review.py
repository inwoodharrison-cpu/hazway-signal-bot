"""Persistent research feedback loop for the existing Hazway radar and scan audit.
No production signal decisions are made here.
"""
import json, time, math
from collections import Counter, defaultdict
from strong_policy import confirmed_at
from desk_forward import paper_result, metrics, BAR_INTEGRITY_VERSION

VERSION="opportunity-review-v2"

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS opportunity_tracks(
        id INTEGER PRIMARY KEY, family TEXT NOT NULL, tf INTEGER NOT NULL, side TEXT NOT NULL,
        first_seen REAL NOT NULL, last_seen REAL NOT NULL, state TEXT NOT NULL,
        last_evidence TEXT NOT NULL, first_confirmed REAL)""")
    con.execute("CREATE INDEX IF NOT EXISTS opportunity_track_lookup ON opportunity_tracks(family,tf,side,state)")
    con.execute("""CREATE TABLE IF NOT EXISTS opportunity_rejections(
        id TEXT PRIMARY KEY, first_seen REAL NOT NULL, last_seen REAL NOT NULL,
        evidence TEXT NOT NULL, first_reason TEXT NOT NULL, last_reason TEXT NOT NULL,
        observations INTEGER NOT NULL, result TEXT)""")
    con.execute("CREATE INDEX IF NOT EXISTS opportunity_reject_time ON opportunity_rejections(first_seen)")

def lifecycle(con,view,now):
    schema(con)
    # A track describes an observed sequence, not an inferred market position.
    if view.get("state")!="observed": return
    active={}
    for row in con.execute("SELECT id,family,tf,side,last_seen,state,first_confirmed FROM opportunity_tracks WHERE state IN ('watch','research confirmed')"):
        active[(row[1],row[2],row[3])]=row
    present=set()
    for x in view.get("opportunities",[]):
        k=(x["family"],int(x["tf"]),x["side"])
        if k in present: continue
        present.add(k); old=active.get(k); state=x["stage"]; raw=json.dumps(x,allow_nan=False)
        if old and now-old[4]<=max(180,2*int(x["tf"])*60):
            # A repeat snapshot cannot extend a track's life beyond the actual observed scan.
            con.execute("UPDATE opportunity_tracks SET last_seen=?,state=?,last_evidence=?,first_confirmed=COALESCE(first_confirmed,?) WHERE id=?",
                        (now,state,raw,now if state=="research confirmed" else None,old[0]))
        else:
            if old: con.execute("UPDATE opportunity_tracks SET state='observation gap' WHERE id=?",(old[0],))
            con.execute("INSERT INTO opportunity_tracks(family,tf,side,first_seen,last_seen,state,last_evidence,first_confirmed) VALUES(?,?,?,?,?,?,?,?)",
                        (*k,now,now,state,raw,now if state=="research confirmed" else None))
    for k,row in active.items():
        if k not in present: con.execute("UPDATE opportunity_tracks SET state='no longer observed' WHERE id=?",(row[0],))
    con.execute("DELETE FROM opportunity_tracks WHERE last_seen<?",(now-35*86400,))

def capture_scan(con,at,audit):
    schema(con)
    reasons={(x.get("strategy"),x.get("time"),x.get("side")):x.get("reason","unknown") for x in audit.get("rejected",[])}
    for x in audit.get("detected",[]):
        key=(x.get("strat"),x.get("time"),x.get("side"))
        reason=reasons.get(key)
        if not reason and audit.get("conflict"): reason="conflicting fresh directions"
        if not reason: continue
        try:
            cid=json.dumps([*key[:1],confirmed_at(x),key[2]],separators=(",",":"))
            evidence=json.dumps(x,allow_nan=False)
        except (ValueError,TypeError,KeyError): continue
        con.execute("""INSERT INTO opportunity_rejections VALUES(?,?,?,?,?,?,1,NULL)
             ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen,last_reason=excluded.last_reason,
             observations=opportunity_rejections.observations+1""",(cid,at,at,evidence,reason,reason))
    con.execute("DELETE FROM opportunity_rejections WHERE first_seen<?",(at-180*86400,))

def advance(con,minutes,now):
    schema(con)
    # Paper entry starts strictly after the actual initial rejection. Never credit earlier moves.
    for cid,at,raw in con.execute("SELECT id,first_seen,evidence FROM opportunity_rejections WHERE result IS NULL AND first_seen>=?",(now-3*86400,)):
        sig=json.loads(raw)
        # A candidate rejected before its confirmation closed is not an
        # observable executable opportunity. Never grant it an earlier fill.
        try:
            confirmed=confirmed_at(sig)<=at
        except (KeyError,ValueError,TypeError,OverflowError):
            confirmed=False
        r=paper_result(sig,sig,minutes,at,now) if confirmed else {"status":"unconfirmed_at_observation"}
        if r is not None:
            r["integrity_version"]=BAR_INTEGRITY_VERSION
            con.execute("UPDATE opportunity_rejections SET result=? WHERE id=? AND result IS NULL",(json.dumps(r),cid))
    con.execute("UPDATE opportunity_rejections SET result=? WHERE result IS NULL AND first_seen<?",(json.dumps({"status":"not evaluated before retention window","integrity_version":BAR_INTEGRITY_VERSION}),now-3*86400))

def rejection_disposition(con,cid,has_cases,has_direct):
    """One mutually exclusive denominator; publication outranks council review."""
    if has_direct and con.execute("SELECT 1 FROM strategy_direct_cases WHERE case_id=? AND signal_id IS NOT NULL",(cid,)).fetchone():
        return "later_published"
    if has_cases and con.execute("SELECT 1 FROM desk_cases WHERE case_id=?",(cid,)).fetchone():
        return "later_reviewed"
    return "rejected_only"

def rejection_grade(raw):
    """Return current-model evidence only; preserve but never re-label legacy R."""
    if raw is None:return {"status":"pending"}
    try:
        r=json.loads(raw)
    except (ValueError,TypeError):return {"status":"invalid_result"}
    if not isinstance(r,dict):return {"status":"invalid_result"}
    if r.get("integrity_version")!=BAR_INTEGRITY_VERSION:return {"status":"legacy_unverified"}
    if "R" in r and (not isinstance(r["R"],(int,float)) or isinstance(r["R"],bool) or not math.isfinite(r["R"]) or r.get("status") not in ("SL","BE","TP2")):
        return {"status":"invalid_result","integrity_version":BAR_INTEGRITY_VERSION}
    if not isinstance(r.get("status"),str):return {"status":"invalid_result","integrity_version":BAR_INTEGRITY_VERSION}
    return r

def rejection_metrics(results):
    return {**metrics(results),"candidates":len(results),
            "positive_modelled_R":sum(r.get("R",0)>0 for r in results),
            "negative_modelled_R":sum(r.get("R",0)<0 for r in results),
            "flat_modelled_R":sum("R" in r and r["R"]==0 for r in results),
            "pending":sum(r["status"]=="pending" for r in results),
            "legacy_unverified":sum(r["status"]=="legacy_unverified" for r in results),
            "unresolved_or_unfilled":sum("R" not in r and r["status"] not in ("pending","legacy_unverified") for r in results)}

def report(con,now=None):
    now=time.time() if now is None else now
    schema(con)
    has_cases=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
    has_direct=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_direct_cases'").fetchone()
    groups=defaultdict(list); examples=[]; counts=Counter(); rejected=[]
    for cid,at,last,raw,first_reason,last_reason,n,outcome in con.execute("SELECT * FROM opportunity_rejections ORDER BY first_seen"):
        sig=json.loads(raw); result=rejection_grade(outcome)
        disposition=rejection_disposition(con,cid,has_cases,has_direct)
        counts[disposition]+=1
        if disposition=="rejected_only":
            groups[first_reason].append(result); rejected.append(result)
        later=con.execute("SELECT selection FROM desk_cases WHERE case_id=?",(cid,)).fetchone() if has_cases else None
        examples.append({"id":cid,"first_seen":at,"last_seen":last,"strategy":sig.get("strat"),"side":sig.get("side"),"tf":sig.get("tf"),
                         "reason":first_reason,"last_reason":last_reason,"observations":n,"later_council":later[0] if later else None,
                         "disposition":disposition,"result":result})
    tracks=[]
    for row in con.execute("SELECT family,tf,side,first_seen,last_seen,state,last_evidence,first_confirmed FROM opportunity_tracks ORDER BY last_seen DESC LIMIT 80"):
        family,tf,side,first,last,state,raw,confirmed=row
        if state in ("watch","research confirmed") and now-last>max(180,2*tf*60): state="stale observation"
        tracks.append({"family":family,"tf":tf,"side":side,"first_seen":first,"last_seen":last,"state":state,
                       "first_confirmed":confirmed,"lead_s":round(confirmed-first,1) if confirmed is not None else None,"evidence":json.loads(raw)})
    return {"version":VERSION,"scope":"Recorded pre-council rejections only. Positive current-model paper outcomes are possible missed opportunities, not proof of executable fills. Later Strategy Direct publications and council reviews excluded; legacy outcomes retained but not counted as verified returns.",
            "integrity_version":BAR_INTEGRITY_VERSION,"assessed":sum(counts.values()),"later_reviewed":counts["later_reviewed"],
            "later_published":counts["later_published"],"rejected_only":counts["rejected_only"],
            "coverage":rejection_metrics(rejected),"groups":{k:rejection_metrics(v) for k,v in groups.items()},"recent":examples[-80:],"tracks":tracks}

def self_test():
    import sqlite3
    con=sqlite3.connect(":memory:")
    x={"family":"test","tf":5,"side":"BUY","stage":"watch"}
    lifecycle(con,{"state":"observed","opportunities":[x]},100)
    lifecycle(con,{"state":"observed","opportunities":[{**x,"stage":"research confirmed"}]},160)
    r=report(con,161); assert r["tracks"][0]["lead_s"]==60
    lifecycle(con,{"state":"observed","opportunities":[]},220)
    assert report(con,221)["tracks"][0]["state"]=="no longer observed"
    lifecycle(con,{"state":"observed","opportunities":[x]},280)
    assert len(report(con,281)["tracks"])==2
    sig={"strat":"test","tf":"1","side":"BUY","time":240,"entry":100,"sl":98,"tp1":104,"tp2":106}
    audit={"detected":[sig],"rejected":[{"strategy":"test","time":240,"side":"BUY","reason":"stale quote"}]}
    capture_scan(con,301,audit); capture_scan(con,311,audit)
    assert report(con,312)["recent"][0]["observations"]==2
    advance(con,[{"time":360,"open":100,"high":101,"low":99,"close":100},{"time":420,"open":100,"high":107,"low":100,"close":106}],480)
    r=report(con,480); assert r["groups"]["stale quote"]["statuses"]["TP2"]==1
    con.execute("CREATE TABLE desk_cases(case_id TEXT,selection TEXT)")
    con.execute("INSERT INTO desk_cases VALUES(?,?)",(r["recent"][0]["id"],"later assessed"))
    assert report(con,480)["later_reviewed"]==1 and not report(con,480)["groups"]
    con.close()
    return 6
