"""Prospective stopped-model diagnosis. Read-only with respect to all trading.

Only a newly instrumented 100p, standard-cap paper model with an exact
recorded stop minute is eligible. Look at the following 60 complete minutes,
strictly AFTER the stop minute, never credit same-minute ambiguous extremes.
Retry only previously recorded exact stop evidence; no inferred legacy stop
minute or hypothetical widened stop/fill claim.
"""
import json,hashlib,re
from collections import Counter,defaultdict

VERSION="paper-stop-path-v1"
HORIZON=3600
LIMIT=100
RETENTION=35*86400

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS prospective_stop_paths(
        id TEXT PRIMARY KEY, observed REAL NOT NULL, state TEXT NOT NULL,
        done INTEGER NOT NULL, updated REAL NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS prospective_stop_active ON prospective_stop_paths(done,updated)")
    con.execute("""CREATE TABLE IF NOT EXISTS prospective_stop_handoffs(
        target_id TEXT PRIMARY KEY, observed REAL NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS prospective_stop_handoff_time ON prospective_stop_handoffs(observed)")

# CASE protects json_extract from malformed legacy rows. Receipts are per
# source case; the evidence key remains alias-deduplicated in capture().
_PENDING = """FROM prospective_target_cases c
    LEFT JOIN prospective_stop_handoffs h ON h.target_id=c.id
    WHERE h.target_id IS NULL AND c.version=? AND c.observed BETWEEN ? AND ?
    AND CASE WHEN json_valid(c.state) THEN
        json_extract(c.state,'$.stop_diagnostic_version')=?
        AND json_extract(c.state,'$.cap_pips')=100
        AND json_extract(c.state,'$.variants."100".status') IN ('SL','SL_or_gap')
        AND json_type(c.state,'$.variants."100".stop_evidence')='object'
    ELSE 0 END"""

def reconcile(con,now,limit):
    """Retry exact captured evidence even when the main target case is done."""
    from .target_study import VERSION as TARGET_VERSION
    schema(con)
    for ident,observed,raw in con.execute(
        "SELECT c.id,c.observed,c.state "+_PENDING+" ORDER BY c.observed,c.id LIMIT ?",
        (TARGET_VERSION,now-RETENTION,now,VERSION,limit)).fetchall():
        capture(con,ident,json.loads(raw),now)
        con.execute("INSERT OR IGNORE INTO prospective_stop_handoffs VALUES(?,?)",(ident,observed))
    con.execute("DELETE FROM prospective_stop_handoffs WHERE observed<?",(now-RETENTION,))


def capture(con,ident,s,now):
    if s.get("stop_diagnostic_version")!=VERSION or s.get("cap_pips")!=100:return
    v=s.get("variants",{}).get("100",{})
    if v.get("status") not in ("SL","SL_or_gap") or not isinstance(v.get("stop_evidence"),dict):return
    ev=v["stop_evidence"];t=ev["minute"]
    # Registry and generic detector aliases with exactly the same geometry
    # and confirmed setup are one diagnosis, not two stopped trades.
    name=re.sub(r"^Gold candidate [0-9a-f]{20} · ","",s["strategy"])
    key=hashlib.sha256(json.dumps([VERSION,name,s["confirmed_at"],s["side"],s["tf"],s["entry"],s["stop"],t],separators=(",",":"),allow_nan=False).encode()).hexdigest()
    # Actual executed transfer is not here: cost model and frozen M1 mid only.
    state={"version":VERSION,"strategy":name,"session":s["session"],"side":s["side"],
           "observed":s["observed"],"entry":s["entry"],"tp1":v["tp1"],"cost":s["spread"]/2+.05,
           "stop":s["stop"],"at":t,"cursor":t+60,"end":t+60+HORIZON,
           "phase":"pending","target_later":False,"pre_stop_mfe_pips":ev.get("pre_stop_mfe_pips"),
           "same_minute_target_contact":bool(ev.get("same_minute_target_contact")),
           "stop_overshoot_pips":ev.get("overshoot_pips"),"stop_kind":v["status"],
           "post_stop_mfe_pips":0.,"post_stop_mae_pips":0.}
    con.execute("INSERT OR IGNORE INTO prospective_stop_paths VALUES(?,?,?,?,?)",
                (key,s["observed"],json.dumps(state,allow_nan=False),0,now))

def advance_state(s,bars,now):
    if s["phase"]!="pending":return s
    sign=1 if s["side"]=="BUY" else -1
    latest=max(bars,default=-1)
    for t in range(s["cursor"],min(s["end"],latest+60,int(now)//60*60),60):
        b=bars.get(t)
        if b is None:
            s["phase"]="unknown_gap";return s
        fav=b["high"] if sign>0 else b["low"]
        adverse=b["low"] if sign>0 else b["high"]
        net=sign*(fav-s["entry"])-s["cost"]
        s["post_stop_mfe_pips"]=max(s["post_stop_mfe_pips"],round(max(0.,net)/.1,3))
        s["post_stop_mae_pips"]=max(s["post_stop_mae_pips"],round(max(0.,sign*(s["entry"]-adverse)+s["cost"])/.1,3))
        if not s["target_later"] and sign*(fav-s["tp1"])-s["cost"]>=0:
            s["target_later"]=True;s["target_later_minute"]=t+60
        s["cursor"]=t+60
    if s["cursor"]>=s["end"]:s["phase"]="complete"
    return s

def advance(con,bars,now):
    schema(con)
    for ident,raw in con.execute("SELECT id,state FROM prospective_stop_paths WHERE done=0 ORDER BY updated,id LIMIT ?",(LIMIT,)).fetchall():
        try:
            s=advance_state(json.loads(raw),bars,now)
            con.execute("UPDATE prospective_stop_paths SET state=?,done=?,updated=? WHERE id=?",
                        (json.dumps(s,allow_nan=False),int(s["phase"]!="pending"),now,ident))
        except (TypeError,KeyError,ValueError,OverflowError):
            con.execute("UPDATE prospective_stop_paths SET done=1,updated=? WHERE id=?",(now,ident))
    con.execute("DELETE FROM prospective_stop_paths WHERE observed<? AND done=1",(now-RETENTION,))

def _summary(rows):
    c=Counter(s["phase"] for s in rows)
    complete=[s for s in rows if s["phase"]=="complete"]
    # Known post-stop TP1 can be counted even if horizon later gaps, but
    # no-target requires the entire contiguous 60-minute path.
    later=sum(s.get("target_later") is True for s in rows)
    no_target=sum(s.get("target_later") is False for s in complete)
    return {"stops":len(rows),"complete_60m":len(complete),"later_tp1_observed":later,
            "no_later_tp1_complete_path":no_target,"indeterminate":len(rows)-later-no_target,
            "pending":c["pending"],"gap_unknown":c["unknown_gap"],
            "same_minute_target_contact":sum(s.get("same_minute_target_contact") is True for s in rows),
            "gap_stops":sum(s.get("stop_kind")=="SL_or_gap" for s in rows),
            "small_overshoot_10p_or_less":sum(isinstance(s.get("stop_overshoot_pips"),(int,float)) and s["stop_overshoot_pips"]<=10 for s in rows),
            "pre_stop_mfe_50p_or_more":sum(isinstance(s.get("pre_stop_mfe_pips"),(int,float)) and s["pre_stop_mfe_pips"]>=50 for s in rows)}

def report(con,now):
    out={"version":VERSION,"state":"not_initialized","activation":False,"horizon_minutes":60,
         "scope":"New prospective standard-cap 100p modeled stop events only. Subsequent complete M1 bars strictly after stop candle; target contact does not prove safe wider stop or a trade outcome. Same-minute target contact excluded (OHLC stop ordering can be unknown), gaps indeterminate. Exact recorded stop evidence can be retried; no inferred legacy stop or raw prices. Modeled cost, not actual broker fill."}
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospective_stop_paths'").fetchone():return out
    rows=[];groups=defaultdict(list);bad=0
    for raw, in con.execute("SELECT state FROM prospective_stop_paths WHERE observed>=? AND observed<=?",(now-RETENTION,now)):
        try:
            s=json.loads(raw)
            if s.get("version")!=VERSION or s["phase"] not in ("pending","complete","unknown_gap"):raise ValueError("invalid state")
            key=(s["session"],s["strategy"]);groups[key].append(s);rows.append(s)
        except (TypeError,ValueError,KeyError,AttributeError):bad+=1
    if con.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('prospective_stop_handoffs','prospective_target_cases')").fetchone()[0]==2:
        from .target_study import VERSION as TARGET_VERSION
        out["pending_handoff_source_cases_before_alias_dedup"]=con.execute(
            "SELECT count(*) "+_PENDING,(TARGET_VERSION,now-RETENTION,now,VERSION)).fetchone()[0]
    out.update(state="recorded",**_summary(rows),unknown_records=bad,groups=[{"session":k[0],"strategy":k[1],**_summary(rs)} for k,rs in sorted(groups.items())])
    return out
