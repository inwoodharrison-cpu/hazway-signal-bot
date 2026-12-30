"""Bounded, read-only diagnostics over the existing PAPER ledger and frozen studies."""
import datetime as dt
import json
import math
import time
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

VERSION = "execution-review-v1"
LIMIT = 200
TERMINAL = {"SL", "BE", "BE0", "TP2"}

def parse(raw):
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except (ValueError, TypeError):
        return {}

def stamp(value):
    try:
        t = dt.datetime.fromisoformat(value)
        if t.tzinfo is None:
            return None
        return t.timestamp()
    except (ValueError, TypeError, OverflowError):
        return None

def session(ts):
    h = dt.datetime.fromtimestamp(ts, ZoneInfo("Europe/London")).hour
    return "LONDON" if 7 <= h < 12 else "OVERLAP" if 12 <= h < 16 else "NEW YORK" if 16 <= h < 21 else "ASIA"

def exists(con, table):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())

def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

def metrics(rows):
    resolved = [r for r in rows if number(r.get("R")) and r.get("status") in TERMINAL]
    n = len(resolved)
    vals = [x["R"] for x in resolved]
    return {"candidates":len(rows),"resolved":n,"total_R":round(sum(vals),4) if n else None,
            "expectancy_R":round(sum(vals)/n,4) if n else None,
            "win_rate":round(sum(x>0 for x in vals)/n,4) if n else None,
            "tp1_rate":round(sum(bool(x.get("tp1")) for x in resolved)/n,4) if n else None,
            "tp2_rate":round(sum(x["status"]=="TP2" for x in resolved)/n,4) if n else None,
            "statuses":dict(Counter(x.get("status","pending") for x in rows))}

def excursions(row, bars, now):
    """Verified full post-publication minutes, strictly BEFORE terminal minute."""
    from signal_tracking import VERSION as TRACKING
    if row.get("tracking_version") != TRACKING or row.get("status") not in TERMINAL:
        return {"state":"unverified or open"}
    t=stamp(row.get("received")); end=row.get("upd_bar")
    if t is None or not number(end) or end%60 or end+60>now:
        return {"state":"invalid terminal timestamp"}
    first=(int(t)//60+1)*60
    if end<=first:
        return {"state":"no full pre-exit minute"}
    if end-first>3*86400:
        return {"state":"outside bounded data window"}
    if any(k not in bars for k in range(first,int(end)+60,60)):
        return {"state":"data gap"}
    e,sl=row.get("entry"),row.get("sl")
    if not number(e) or not number(sl) or e==sl or row.get("side") not in ("BUY","SELL"):
        return {"state":"invalid geometry"}
    sign=1 if row["side"]=="BUY" else -1
    risk=sign*(e-sl)
    if risk<=0: return {"state":"invalid geometry"}
    seq=[bars[k] for k in range(first,int(end),60)]
    favorable=lambda b: sign*((b["high"] if sign==1 else b["low"])-e)
    adverse=lambda b: -sign*((b["low"] if sign==1 else b["high"])-e)
    return {"state":"measured","minutes":len(seq),"pre_exit_mfe_R":round(max(0,max(map(favorable,seq)))/risk,4),
            "pre_exit_mae_R":round(max(0,max(map(adverse,seq)))/risk,4)}

def report(con, now=None, minutes=None, private=False):
    """No writes or trade decisions; caller uses query-only connection."""
    from signal_tracking import VERSION as TRACKING
    from strong_policy import closed_minutes
    now=time.time() if now is None else now
    bars={b["time"]:b for b in closed_minutes(minutes or [],now)} if private else {}
    # Use the existing immutable precision cohort. Do not merge different policies or
    # treat cases with no outcome as wins/losses.
    groups=defaultdict(list); candidates=[]
    has_precision=exists(con,"precision_outcomes")
    has_direct=exists(con,"strategy_direct_cases")
    has_cases=exists(con,"desk_cases")
    has_loss=exists(con,"quality_loss_research")
    if has_direct:
        entries=con.execute("SELECT case_id,confirmed_at,evidence,signal_id FROM strategy_direct_cases ORDER BY confirmed_at DESC LIMIT ?",(LIMIT,)).fetchall()
        for cid,ts,raw,sid in entries:
            d=parse(raw); sig=d.get("signal") or {}; p=(d.get("mandatory") or {}).get("precision") or {}
            if p.get("version")!="precision-v1": continue
            result={}
            if has_precision:
                v=con.execute("SELECT result FROM precision_outcomes WHERE case_id=? AND variant='original'",(cid,)).fetchone()
                if v: result=parse(v[0])
            regime=(p.get("regime") or {}).get("state","unavailable")
            name=sig.get("strat") or "unknown"
            for k in (("strategy",name),("session",session(ts)),("regime",regime),("strategy_session",name+" | "+session(ts))):
                groups[k].append(result)
            candidates.append({"strategy":name,"time":ts,"side":sig.get("side"),"state":d.get("state"),"signal_id":sid})
    # A five-minute cluster of distinct strategies is evidence of contemporaneous
    # candidates, not evidence of measured statistical correlation.
    clusters=[]
    for i,a in enumerate(candidates):
        matches=[b for b in candidates[i+1:] if 0<=a["time"]-b["time"]<=300 and a["side"]==b["side"] and a["strategy"]!=b["strategy"]]
        for b in matches:
            clusters.append({"strategies":[a["strategy"],b["strategy"]],"side":a["side"],"separation_s":a["time"]-b["time"],
                             "published_count":sum(x["signal_id"] is not None and x["state"]=="published" for x in (a,b))})
    losses=[]; ledger=Counter(); paths=Counter(); path_rows=[]
    if exists(con,"signals"):
        rows=con.execute("SELECT id,received,symbol,side,entry,sl,status,tracking_version,upd_bar,raw FROM signals WHERE symbol='XAUUSD' ORDER BY id DESC LIMIT ?",(LIMIT,)).fetchall()
        for raw in rows:
            row=dict(raw); status=row["status"]; ledger[status]+=1
            d=parse(row["raw"]); p=(d.get("strategy_direct") or {}).get("precision") or {}
            source=(p.get("execution") or {}).get("source")
            verified=row["tracking_version"]==TRACKING
            if not verified: paths["legacy or unverified"]+=1
            elif status not in TERMINAL: paths["open"]+=1
            elif not private: paths["private history not accessed"]+=1
            elif source!="oanda": paths["OANDA provenance not recorded"]+=1
            else:
                ev=excursions(row,bars,now); paths[ev["state"]]+=1
                path_rows.append({"signal_id":row["id"],"status":status,**ev})
            if status!="SL": continue
            saved={}
            if has_loss:
                v=con.execute("SELECT evidence FROM quality_loss_research WHERE signal_id=?",(row["id"],)).fetchone()
                if v: saved=parse(v[0])
            state=saved.get("state","unavailable") if verified else "unverified official stop"
            # Only describe recorded complete research; no attribution or promotion.
            post=saved.get("original_tp1_after_stop") if state=="complete" else None
            post2=saved.get("original_tp2_after_stop") if state=="complete" else None
            entry={"signal_id":row["id"],"strategy":d.get("strat"),"state":state,
                   "tp1_later":bool(post) if state=="complete" else None,
                   "tp2_later":bool(post2) if state=="complete" else None,
                   "finding":"Original TP1 later touched; cause not established" if post else
                             "No original TP1 observed in complete review" if state=="complete" else "Insufficient completed evidence"}
            if private and verified and source=="oanda":
                entry["excursions"]=excursions(row,bars,now)
            alt=saved.get("fixed_target_alternatives") or {}
            entry["fixed_target_stop_research"]={k:v.get("status") for k,v in alt.items() if k in ("60","70","80","90","100") and isinstance(v,dict)} if state=="complete" else {}
            losses.append(entry)
    grouped=defaultdict(dict)
    for (kind,k),rs in groups.items(): grouped[kind][k]=metrics(rs)
    # Rejected candidate benchmark: recorded scan rejections only, excluding candidates
    # later reviewed in the council ledger. Never assert unknown missed setups.
    from opportunity_review import rejection_disposition, rejection_grade, rejection_metrics
    rejection=Counter(); dispositions=Counter(); examined=0; rejection_results=[]
    if exists(con,"opportunity_rejections"):
        for cid,result in con.execute("SELECT id,result FROM opportunity_rejections ORDER BY first_seen DESC LIMIT ?",(LIMIT,)):
            disposition=rejection_disposition(con,cid,has_cases,has_direct)
            dispositions[disposition]+=1
            if disposition!="rejected_only": continue
            examined+=1; r=rejection_grade(result); rejection_results.append(r)
            rejection["positive_modelled_R" if number(r.get("R")) and r["R"]>0 else r["status"]]+=1
    return {"version":VERSION,"mode":"read-only paper research","scope":"Latest 200 per source; frozen precision-v1 shadow results, not account performance or executable fills; no automatic strategy changes.",
            "official_ledger_status_counts":dict(ledger),"precision_candidates":len(candidates),"precision_breakdown":dict(grouped),
            "same_direction_strategy_pairs_within_5m":len(clusters),"recent_overlaps":clusters[:20],
            "overlap_scope":"Contemporaneous distinct strategy candidates; not measured correlation or a suggested block.",
            "pre_exit_excursion_coverage":dict(paths),"recent_pre_exit_excursions":path_rows[:30],"loss_reviews":losses[:30],
            "loss_scope":"Existing stop-first minute research; later target contact is not proof that a wider stop was safe.",
            "rejection_benchmark":{"examined":examined,"statuses":dict(rejection),"captured":sum(dispositions.values()),
                                   "later_published":dispositions["later_published"],"later_reviewed":dispositions["later_reviewed"],
                                   "coverage":rejection_metrics(rejection_results),
                                   "scope":"Latest persisted scan rejections only; excludes later reviews/publishes and legacy outcomes from current return metrics; paper model, not proof of missed fills."},
            "tick_archive":"not implemented; OANDA price stream is not a complete exchange tick record",
            "cost_scope":"Existing shadow outcomes use fixed research costs; not observed execution costs",
            "individual_agent_performance":"not independently attributed by this report"}

def install(S):
    from fastapi import Request
    from fastapi.responses import JSONResponse
    @S.app.get("/api/desk/execution-review")
    def endpoint(request:Request):
        if S.SIGNAL_MODE!="paper":
            return JSONResponse({"mode":"unavailable outside paper"},status_code=409)
        private=S.broker_display_enabled() and S.broker_authorized(request)
        # Read-only and bounded. No scheduler, no feed calls, no modifications to trade state.
        from contextlib import closing
        with closing(S.db()) as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("PRAGMA busy_timeout=250")
            data=report(con,minutes=list(S.BROKER.history.get(1) or []) if private else [],private=private)
        return JSONResponse(data,headers={"Cache-Control":"private, no-store","Vary":"Cookie"})
