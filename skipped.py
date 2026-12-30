"""Follows every setup the scanner found, taken or not, so skipped trades can be judged. Paper research only."""
import json
import time
import math
from collections import Counter
from strong_policy import confirmed_at, closed_minutes

from desk_forward import paper_result, ENTRY_WINDOW, HORIZON, COST_PRICE

VERSION="skipped-observed-mid-touch-v2"
LEGACY_SCOPE="Legacy assumed-entry outcomes; historical values retained without re-certification. Not comparable to current research."
SCOPE="Prospective detection-time native OANDA MID touch model only; 3 complete minutes to touch entry, 24h horizon, fixed $0.25 modeled cost, half at TP1 then BE, stop-first and no target credit on entry bar. Published/rejected disposition is as recorded at report time; pending and unclassified are separate. Not actual fills or portfolio returns."
LATE_GRACE=15*60

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS skipped_setups(
        key TEXT PRIMARY KEY, confirmed_at INTEGER NOT NULL, strat TEXT NOT NULL, tf TEXT NOT NULL, side TEXT NOT NULL,
        entry REAL NOT NULL, sl REAL NOT NULL, tp1 REAL NOT NULL, tp2 REAL NOT NULL,
        reason TEXT, status TEXT NOT NULL DEFAULT 'watching', r REAL)""")
    cols={r[1] for r in con.execute("PRAGMA table_info(skipped_setups)")}
    for name,kind in (("integrity_version","TEXT"),("observed_at","REAL"),("provider","TEXT")):
        if name not in cols:con.execute(f"ALTER TABLE skipped_setups ADD COLUMN {name} {kind}")

def key(sig):
    return json.dumps([sig.get("strat"), int(sig["time"]), sig["side"]], separators=(",", ":"))

def detected(con, signals, *, observed_at=None, provider=None):
    """Freeze first actual observation, never the earlier candle clock."""
    schema(con)
    observed=time.time() if observed_at is None else observed_at
    for s in signals:
        confirmation=confirmed_at(s)
        valid_clock=type(observed) in (int,float) and math.isfinite(observed) and observed>=confirmation>0
        state="watching" if provider=="oanda" and valid_clock else "source_unavailable" if provider!="oanda" else "invalid"
        con.execute("""INSERT OR IGNORE INTO skipped_setups
                    (key,confirmed_at,strat,tf,side,entry,sl,tp1,tp2,integrity_version,observed_at,provider,status)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (key(s),confirmation,s["strat"],str(s["tf"]),s["side"],s["entry"],s["sl"],s["tp1"],s["tp2"],
                     VERSION,observed if valid_clock else None,provider,state))


def reason(con, sig, why):
    if not sig.get("strat") or sig.get("time") is None: return
    schema(con)
    con.execute("UPDATE skipped_setups SET reason=? WHERE key=?", (str(why)[:240], key(sig)))

def outcome(row, minutes, now, *, canonical=False):
    """Current fixed-plan shadow using the common contiguous MID model.

    A missing minute is never a proven non-fill, win or loss. Wait a bounded
    late-arrival grace before closing an incomplete path as unknown.
    """
    if row.get("integrity_version")!=VERSION:return None
    observed=row.get("observed_at")
    if row.get("provider")!="oanda":return "source_unavailable",None
    if type(observed) not in (float,int) or not math.isfinite(observed) or not row["confirmed_at"]<=observed<=now:
        return "invalid",None
    start=int(observed)//60*60+60
    bars=minutes if canonical else closed_minutes(minutes,now)
    result=paper_result(row,row,bars,observed,now)
    if result and result["status"]!="data_gap":
        return result["status"],result.get("R")
    # Only inspect as far as the required horizon or the first unresolved
    # complete minute. Previously observed exact entry results stay terminal.
    have={b["time"] for b in bars}
    expected=start
    while expected in have and expected<start+HORIZON:
        expected+=60
    if now>=expected+60+LATE_GRACE:
        return "data_gap",None
    return None


def advance(con, minutes, now):
    schema(con)
    cur=con.execute("SELECT * FROM skipped_setups WHERE status='watching' AND integrity_version=?",(VERSION,))
    cols=[x[0] for x in cur.description]
    # All callers pass the same existing native MID repaired view; no source
    # calls and no retroactive recalculation of already settled observations.
    bars=closed_minutes(minutes,now)
    for raw in cur.fetchall():
        row=dict(zip(cols,raw))
        out=outcome(row,bars,now,canonical=True)
        if out:
            con.execute("UPDATE skipped_setups SET status=?,r=? WHERE key=? AND integrity_version=? AND status='watching'",
                        (out[0],out[1],row["key"],VERSION))


def report(con, now=None):
    schema(con)
    now = now or time.time()
    taken = set()
    for (raw,) in con.execute("SELECT raw FROM signals"):
        try:
            d = json.loads(raw or "{}")
            strat = d.get("strat") or (d.get("strategy_direct") or {}).get("strategy")
            if strat: taken.add(key({**d, "strat": strat}))
        except (ValueError, TypeError, KeyError, AttributeError): pass
    council = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone():
        for cid, ev in con.execute("SELECT case_id, evidence FROM desk_cases WHERE confirmed_at>?", (int(now) - 45 * 86400,)):
            try:
                d = json.loads(ev)
                if d.get("decision") != "TAKE":
                    why = ((d.get("signal") or {}).get("strong_review") or {}).get("reasons") or []
                    council[cid] = "; ".join(why) or "the team voted no"
            except (ValueError, TypeError): pass
    # Only existing, actually linked signal IDs or exact stored raw call keys
    # prove publication. Current rejection cohort excludes pending/cancelled,
    # unresolved and unknown decisions; a recorded reason alone is not proof.
    recent=con.execute("""SELECT key,confirmed_at,strat,tf,side,entry,reason,status,r,integrity_version,observed_at
               FROM skipped_setups ORDER BY confirmed_at DESC LIMIT 500""").fetchall()
    decisions={}
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_direct_cases'").fetchone():
        for cid,ev,sid in con.execute("SELECT case_id,evidence,signal_id FROM strategy_direct_cases WHERE confirmed_at>=?",(min((r[1] for r in recent),default=now),)):
            try:
                d=json.loads(ev)
                linked=con.execute("SELECT raw FROM signals WHERE id=?",(sid,)).fetchone() if type(sid) is int and sid>0 else None
                exists=False
                if linked:
                    raw=json.loads(linked[0] or "{}")
                    strat=raw.get("strat") or (raw.get("strategy_direct") or {}).get("strategy")
                    try:exists=bool(strat and json.dumps([strat,confirmed_at(raw),raw["side"]],separators=(",",":"))==cid)
                    except (KeyError,ValueError,TypeError,OverflowError):pass
                state="published" if exists else d.get("state")
                if state=="published" and not exists:state="unresolved"
                decisions[cid]=state
            except (ValueError,TypeError,AttributeError):continue
    pending={}
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_pending'").fetchone():
        pending=dict(con.execute("SELECT case_id,state FROM paper_pending"))
    rows=[]
    for k,t,strat,tf,side,entry,why,status,r,version,observed in recent:
        was=k in taken
        cid=json.dumps([strat,t,side],separators=(",",":"))
        current=version==VERSION
        publication="published" if was else "legacy_unclassified"
        if current:
            state=decisions.get(cid)
            pstate=pending.get(cid)
            if was or state=="published":publication="published"
            elif pstate in ("pending","cancelled","unresolved"):publication=pstate
            elif pstate=="filled":publication="unresolved"
            elif state in ("pending","rejected","unresolved"):publication=state
            else:publication="not_published_unclassified"
        rows.append(dict(time=t,market="XAUUSD",strategy=strat,tf=tf,side=side,entry=entry,taken=publication=="published",status=status,r=r,
                         integrity_version=version if current else None,observed_at=observed if current else None,
                         publication_state=publication,reason=None if publication=="published" else why or council.get(cid) or "held at the final checks"))
    def total(xs):
        done=[x["r"] for x in xs if x["r"] is not None]
        return dict(setups=len(xs),finished=len(done),won=sum(v>0 for v in done),lost=sum(v<=0 for v in done),r=round(sum(done),1))
    current=[x for x in rows if x["integrity_version"]==VERSION]
    legacy=[x for x in rows if x["integrity_version"]!=VERSION]
    return dict(version=VERSION,taken=total([x for x in current if x["publication_state"]=="published"]),
                skipped=total([x for x in current if x["publication_state"]=="rejected"]),
                legacy={"taken":total([x for x in legacy if x["taken"]]),"skipped":total([x for x in legacy if not x["taken"]]),"scope":LEGACY_SCOPE},
                coverage={"current":len(current),"legacy":len(legacy),
                          "publication_status":dict(Counter(x["publication_state"] for x in current)),
                          "outcome_status":dict(Counter(x["status"] for x in current))},
                rows=rows[:100],note=SCOPE)
