"""Isolated prospective all-session research. Never publishes signals or changes live settings."""
import asyncio
import json
import math
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from strong_policy import closed_minutes, complete_fives, confirmed_at
from desk_forward import paper_result, metrics, BAR_INTEGRITY_VERSION

VERSION = "all-session-paper-v1"

def in_window(t):
    return datetime.fromtimestamp(t, ZoneInfo("Europe/London")).hour < 7

def _candidate(raw, name, tf):
    if not isinstance(raw,dict): raise ValueError("invalid candidate")
    stamp=raw.get("time")
    if type(stamp) not in (int,float) or not math.isfinite(stamp) or stamp%60:
        raise ValueError("invalid candidate time")
    return {**raw,"tf":str(tf),"strat":name}

def _geometry(sig):
    side=sig.get("side")
    if side not in ("BUY","SELL"): raise ValueError("invalid direction")
    values=tuple(float(sig[k]) for k in ("entry","sl","tp1","tp2","risk_pips"))
    if not all(math.isfinite(v) and v>0 for v in values): raise ValueError("invalid geometry")
    entry,stop,tp1,tp2,risk=values
    sign=1 if side=="BUY" else -1
    if not sign*(entry-stop)>0 or not 0<sign*(tp1-entry)<sign*(tp2-entry): raise ValueError("invalid geometry")
    return values

def detect(rows, checkpoint, lineup, signal_fn, budget=8, attempted_at=None):
    """Research only: complete point-in-time candles and fair bounded scan coverage."""
    rows=closed_minutes(rows,checkpoint)
    fives=complete_fives(rows)
    minutes={b["time"] for b in rows}
    hits,checked,errors=[],[],{}
    eligible=[(n,tf) for n,(_,_,tf) in lineup.items() if checkpoint%(tf*60)==0]
    # Least-recently attempted first, including failed attempts, so a time cap
    # or one broken detector cannot permanently starve later strategies.
    attempted_at={} if attempted_at is None else attempted_at
    eligible.sort(key=lambda item:(attempted_at.get(item[0],-math.inf),item[0]))
    start=time.monotonic()
    for name,tf in eligible:
        if time.monotonic()-start>=budget: break
        attempted_at[name]=checkpoint
        if not all(t in minutes for t in range(checkpoint-tf*60,checkpoint,60)):
            errors[name]="incomplete confirmation candle"
            continue
        try:
            candidates=signal_fn(name,fives[-1000:],"market",rows[-5000:])
            accepted={}
            for raw in candidates:
                sig=_candidate(raw,name,tf)
                if confirmed_at(sig)!=checkpoint: continue
                geometry=_geometry(sig)
                json.dumps(sig,allow_nan=False,default=str)
                key=(sig["side"],sig["time"])
                if key in accepted:
                    if _geometry(accepted[key])!=geometry: raise ValueError("conflicting candidate geometry")
                    continue
                accepted[key]=sig
            hits.extend(accepted.values())
            checked.append(name)
        except Exception as exc:
            errors[name]=type(exc).__name__+": "+str(exc)[:80]
    return hits,checked,errors,len(eligible)

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS asia_paper_cases(
        id TEXT PRIMARY KEY, observed REAL NOT NULL, signal TEXT NOT NULL, result TEXT)""")
    con.execute("CREATE TABLE IF NOT EXISTS all_session_scan_audit(checkpoint INTEGER PRIMARY KEY, evidence TEXT NOT NULL)")

def restore_scan_state(S, lineup, now):
    """Recover fairness from the existing committed audit, not a second ledger."""
    remaining=set(lineup)
    attempted={}
    last=None
    with S.db() as con:
        schema(con)
        for checkpoint,raw in con.execute("""SELECT checkpoint,evidence FROM all_session_scan_audit
                WHERE checkpoint<=? AND checkpoint>=? ORDER BY checkpoint DESC""",(now,now-35*86400)):
            if type(checkpoint) is not int or checkpoint%60: continue
            if last is None: last=checkpoint
            try: evidence=json.loads(raw)
            except (TypeError,ValueError): continue
            if not isinstance(evidence,dict): continue
            checked=evidence.get("checked")
            errors=evidence.get("errors")
            names=checked if isinstance(checked,list) else []
            names=names+list(errors) if isinstance(errors,dict) else names
            for name in names:
                if isinstance(name,str) and name in remaining:
                    attempted[name]=checkpoint
                    remaining.remove(name)
            if not remaining: break
    return last,attempted

class DuplicateScan(Exception):
    """The same research checkpoint is already committed."""

def save(S, rows, hits, observed, scan=None, target_prepared=None):
    events=[]
    with S.db() as con:
        schema(con)
        if scan is not None:
            # Reserve this checkpoint inside the same transaction as evidence.
            # A duplicate worker cannot append fresh candidates to an old audit.
            inserted=con.execute("INSERT OR IGNORE INTO all_session_scan_audit VALUES(?,?)",
                (scan["checkpoint"],json.dumps({**scan,"saved":0}))).rowcount
            if not inserted: raise DuplicateScan()
        con.execute("DELETE FROM asia_paper_cases WHERE observed<?", (observed-35*86400,))
        for cid, at, raw in con.execute("SELECT id,observed,signal FROM asia_paper_cases WHERE result IS NULL AND observed>=?", (observed-3*86400,)).fetchall():
            sig = json.loads(raw)
            result = paper_result(sig, sig, rows, at, observed)
            if result is not None:
                # Existing rows stay unchanged; only new settlements receive current evidence version.
                result={**result,"integrity_version":BAR_INTEGRITY_VERSION}
                changed=con.execute("UPDATE asia_paper_cases SET result=? WHERE id=? AND result IS NULL", (json.dumps(result), cid)).rowcount
                if changed:
                    events.append(("researcher","archive",f"{sig['strat']} · {sig['side']} · paper outcome: {result['status']}","paper_candidate_outcome"))
        count = 0
        for sig in hits:
            key = json.dumps([VERSION,sig["strat"],sig["side"],sig["time"]], separators=(",",":"))
            changed=con.execute("INSERT OR IGNORE INTO asia_paper_cases VALUES(?,?,?,NULL)", (key, observed, json.dumps(sig, allow_nan=False, default=str))).rowcount
            count += changed
            if changed:
                events.append(("listener","researcher",f"{sig['strat']} · {sig['side']} · candidate detected; paper tracking started (fill not confirmed)","paper_candidate_detected"))
        if target_prepared is not None:
            con.execute("SAVEPOINT target_study")
            try:
                from scanner import target_study as T
                T.save(con,target_prepared,observed)
                T.advance(con,rows,observed)
                con.execute("RELEASE target_study")
            except Exception as exc:
                con.execute("ROLLBACK TO target_study")
                con.execute("RELEASE target_study")
                print("TARGET_STUDY_SAVE_ERROR",type(exc).__name__,flush=True)
            # A separate savepoint keeps a research fault from changing the
            # existing target study, call book or scan receipt.
            con.execute("SAVEPOINT entry_timing")
            try:
                from scanner import entry_timing as E
                E.save(con,target_prepared,observed)
                E.advance(con,rows,observed)
                con.execute("RELEASE entry_timing")
            except Exception as exc:
                con.execute("ROLLBACK TO entry_timing")
                con.execute("RELEASE entry_timing")
                print("ENTRY_TIMING_SAVE_ERROR",type(exc).__name__,flush=True)
        if scan is not None:
            con.execute("UPDATE all_session_scan_audit SET evidence=? WHERE checkpoint=?", (json.dumps({**scan,"saved":count}),scan["checkpoint"]))
            con.execute("DELETE FROM all_session_scan_audit WHERE checkpoint<?",(observed-35*86400,))
        # Aggregate results only: no licensed raw quote or candle data in logs.
        day = datetime.fromtimestamp(observed, ZoneInfo("Europe/London")).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        groups = {}
        for raw, result in con.execute("SELECT signal,result FROM asia_paper_cases WHERE observed>=?", (day,)):
            name = json.loads(raw)["strat"]
            groups.setdefault(name, []).append(json.loads(result) if result else {"status":"pending"})
        return count, {name: metrics(rs) for name, rs in groups.items()}, events

async def loop(S):
    import strategies as SG
    last = None
    attempted_at={}
    restored=False
    while True:
        try:
            now = time.time()
            spot = S._spot_snapshot()
            if S.agents.market_status()[0] and spot and spot.get("provider") == "oanda":
                q = S.shared_quote()
                if q.get("provider") == "oanda" and q.get("streaming") and q.get("age_s", 999) <= 15:
                    rows = closed_minutes(spot["c1"], now)
                    checkpoint = rows[-1]["time"]+60 if rows else 0
                    lineup = dict(SG.LINEUP)
                    if not restored:
                        last,attempted_at=await asyncio.to_thread(restore_scan_state,S,lineup,now)
                        restored=True
                    if (last is None or checkpoint>last) and 0 <= now-checkpoint <= 75:
                        session = SG.session_of(checkpoint-1)
                        trial_attempts=dict(attempted_at)
                        hits, checked, errors, due = await asyncio.to_thread(detect, rows, checkpoint, lineup, SG.signals, attempted_at=trial_attempts)
                        observed = time.time()
                        if not 0 <= observed-checkpoint <= 75:
                            hits = []
                        if hits:
                            try:
                                from threshold_study import assess_research
                                await asyncio.to_thread(assess_research,S,hits,rows,observed)
                            except Exception as exc:
                                print("HAZWAY_THRESHOLD_STUDY_ERROR",type(exc).__name__,flush=True)
                        observed=time.time()
                        expired=not 0 <= observed-checkpoint <= 75
                        if expired: hits=[]
                        scan = {"version":VERSION,"provider":"oanda","session":session,"checkpoint":checkpoint,"registered":len(lineup),"due":due,"checked":checked,"errors":errors,"not_attempted":max(0,due-len(checked)-len(errors)),"ordering":"least-recently-attempted-restored-v2","partial":len(checked)!=due or expired,"expired":expired}
                        # Extend the existing worker, not a second strategy scanner.
                        # Freeze the actual latest quote, current arming and completed history before modeling.
                        target_prepared=[]
                        if getattr(S,"SIGNAL_MODE",None)=="paper":
                            try:
                                from scanner import target_study as T
                                from paper_lineup import effective_armed
                                settings=S.agents.get_settings(S)
                                armed=effective_armed(settings,lineup).get(session,[])
                                native={tf:list(S.BROKER.history.get(tf) or []) for tf in (60,240)}
                                from scanner.hayz_forward import candidates as hayz_candidates
                                from trade_room import native_snapshot
                                # Research only: never add to the registered or published signal roster.
                                decision=time.time()
                                try:
                                    snapshot,_=native_snapshot(S.BROKER,decision)
                                    extra,hayz_state=await asyncio.to_thread(hayz_candidates,snapshot,rows,checkpoint)
                                except Exception:
                                    extra,hayz_state=[],"H1 research observation unavailable"
                                scan["hayz_entry_study"]={"state":hayz_state,"candidates":len(extra)}
                                decision_quote=S.shared_quote(include_spread=True)
                                decision=time.time()
                                from scanner.gold_candidate_registry import watch as candidate_watch
                                candidate_hits,candidate_scan=await asyncio.to_thread(candidate_watch,S.db,rows,checkpoint,trial_attempts)
                                scan["candidate_watch"]=candidate_scan
                                decision=time.time();decision_quote=S.shared_quote(include_spread=True)
                                target_prepared=await asyncio.to_thread(T.prepare,candidate_hits+extra+hits,rows,decision_quote,decision,native,armed)
                            except Exception as exc:
                                print("TARGET_STUDY_PREP_ERROR",type(exc).__name__,flush=True)
                        try:
                            count, groups, events = await asyncio.to_thread(save, S, rows, hits, observed, scan,target_prepared if getattr(S,"SIGNAL_MODE",None)=="paper" else None)
                        except DuplicateScan:
                            last,attempted_at=await asyncio.to_thread(restore_scan_state,S,lineup,time.time())
                            continue
                        last,attempted_at=checkpoint,trial_attempts
                        for sender,recipient,note,kind in events:
                            S.record_transfer(sender,recipient,note,kind)
                        print("HAZWAY_SESSION_PAPER", json.dumps({**scan,"saved":count},default=str), flush=True)
        except Exception as exc:
            print("HAZWAY_ASIA_PAPER_ERROR",type(exc).__name__,flush=True)
        await asyncio.sleep(5)

def research_report(S, start, end):
    """Read persisted prospective evidence, grouped by session and strategy; no live settings writes."""
    from collections import defaultdict, Counter
    from strategies import session_of
    groups=defaultdict(list)
    current=defaultdict(list)
    threshold_rows=[]
    coverage=defaultdict(lambda: {"scans":0,"partial":0,"due":0,"checked":0,"strategy_checks":Counter()})
    with S.db() as con:
        schema(con)
        for raw, in con.execute("SELECT evidence FROM all_session_scan_audit WHERE checkpoint>? AND checkpoint<=?",(start,end)):
            x=json.loads(raw); c=coverage[x["session"]]
            c["scans"]+=1; c["partial"]+=int(x["partial"]); c["due"]+=x["due"]; c["checked"]+=len(x["checked"])
            c["strategy_checks"].update(x["checked"])
        for raw,result in con.execute("SELECT signal,result FROM asia_paper_cases WHERE observed>=? AND observed<?",(start,end)):
            sig=json.loads(raw); session=session_of(confirmed_at(sig)-1)
            r=json.loads(result) if result else {"status":"pending"}
            groups[(session,sig["strat"])].append(r)
            if r.get("integrity_version")==BAR_INTEGRITY_VERSION:
                current[(session,sig["strat"])].append(r)
            threshold_rows.append((sig.get("threshold_study") or {},r))
    from threshold_study import report as threshold_report, official_report
    with S.db() as con:
        official=official_report(con)
    return {"current_outcomes":{"version":BAR_INTEGRITY_VERSION,"scope":"Newly settled versioned outcomes only; previous outcomes are not re-certified.","strategies":[{"session":ses,"strategy":name,**metrics(rs)} for (ses,name),rs in sorted(current.items())]},"threshold_study":{"official":official,"broad_research":threshold_report(threshold_rows),"research_limitation":"Daily trend unavailable in broad assessment; not equivalent to official score."},"version":VERSION,"coverage":dict(coverage),"strategies":[{"session":session,"strategy":name,"candidates":len(rs),**metrics(rs),"tp2_rate":sum(r.get("status")=="TP2" for r in rs)/sum("R" in r for r in rs) if any("R" in r for r in rs) else None} for (session,name),rs in sorted(groups.items())],"scope":"Prospective OANDA paper candidates; modelled cost, overlapping trades, no live approvals or execution. No automatic promotion."}
