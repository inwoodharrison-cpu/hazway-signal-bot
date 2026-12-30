"""Point-in-time score ablation; no production rank, book, or gate changes."""
import copy
import math
from . import book as B, gold_guard as G

VERSION="score-ablation-m1-touch-v2"
ENTRY_WINDOW=180
LATE_GRACE=15*60
TERMINAL={"STOP","TARGET","TIME"}


def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS gold_score_research(
            candle INTEGER, setup TEXT, side TEXT, cohort TEXT, strength REAL, threshold REAL,
            ranked INTEGER, opened REAL, entry REAL, stop REAL, target REAL,
            spread REAL, close_by REAL,last_bar REAL,live_r REAL,status TEXT,
            closed REAL,r REAL,PRIMARY KEY(candle,setup,side))""")
        cols={r[1] for r in con.execute("PRAGMA table_info(gold_score_research)")}
        for name,kind in (("integrity_version","TEXT"),("filled_at","REAL")):
            if name not in cols:con.execute(f"ALTER TABLE gold_score_research ADD COLUMN {name} {kind}")


def finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)


def valid_plan(p,side,spread):
    if side not in ("BUY","SELL") or not finite(spread) or spread<0:return False
    e,sl,tp=(p.get(k) for k in ("entry","stop","target"))
    if not all(finite(x) and x>0 for x in (e,sl,tp)):return False
    return sl<e<tp if side=="BUY" else tp<e<sl


def observe(db,card,m,ctx,info,paper,ranked):
    if ctx["rules"]["live"] or card["origin"]!="scanner" or card["sym"]!=G.SYM or G.feed(m,ctx["now"]):
        return False
    strength=card["strength"];threshold=ctx["rules"]["min_score"];now=ctx["now"]
    if not all(finite(x) for x in (strength,threshold,now)):return False
    rows=m.bars.get(15) or []
    if not rows:return False
    candle=rows[-1][0]
    if not finite(candle) or candle%900 or candle+900>now:return False
    trial=copy.deepcopy(card)
    trial.pop("checked",None)
    # Bypass precisely the score threshold in a detached candidate; no
    # production card is changed, and the same structural/risk gate is run.
    shadow_ctx={**ctx,"rules":{**ctx["rules"],"min_score":0}}
    G.decide(trial,m,shadow_ctx,info,paper)
    if not trial.get("checked"):return False
    with db() as con:
        if B.paper_entry_block(con,G.SYM,now):return False
        p=trial["plan"]; spread=card["spread"]
        if not valid_plan(p,card["side"],spread) or B.open_ended(p):return False
        deadline=p.get("close_by") or now+B.PAPER_MAX_AGE
        if not finite(deadline) or deadline<=now:return False
        cohort="score_blocked" if strength<threshold else "score_passed"
        return con.execute("""INSERT OR IGNORE INTO gold_score_research
            (candle,setup,side,cohort,strength,threshold,ranked,opened,entry,stop,target,
            spread,close_by,last_bar,live_r,status,integrity_version)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,'OPEN',?)""",
            (candle,p["tag"],card["side"],cohort,strength,threshold,int(ranked),now,
             p["entry"],p["stop"],p["target"],spread,deadline,(int(now)//60+1)*60,VERSION)).rowcount==1


def minute_path(m, now):
    """Existing provider-complete native M1 MID observations only.
    Conflicting or invalid rows at a known time are unusable evidence.
    """
    out={}; bad=set(); watermark=None
    for row in (m.bars.get(1) or []) if m and m.source=="oanda" else []:
        if not isinstance(row,(tuple,list)) or not row:continue
        ts=row[0]
        if not finite(ts) or ts%60 or ts+60>now:continue
        ts=int(ts); watermark=ts if watermark is None else max(watermark,ts)
        vals=row[1:5]
        if len(vals)!=4 or not all(finite(x) and x>0 for x in vals) or not vals[2]<=min(vals[0],vals[3])<=max(vals[0],vals[3])<=vals[1]:
            bad.add(ts);continue
        vals=tuple(vals)
        if ts in out and out[ts]!=vals:bad.add(ts)
        out[ts]=vals
    return out,bad,watermark


def step(t,bars,bad,watermark,now):
    """Same planned levels and frozen spread for both cohorts; exact later
    complete-minute path, never sampled latest quote. The entry touch is an
    approximation, not a broker fill. Return the next persisted cursor.
    """
    if not valid_plan(t,t.get("side"),t.get("spread")) or not all(finite(t.get(k)) for k in ("opened","close_by","last_bar")):
        return "INVALID",None,now,t.get("last_bar"),None,t.get("filled_at")
    e,sl,tp,spread=t["entry"],t["stop"],t["target"],t["spread"]
    sign=1 if t["side"]=="BUY" else -1; half=spread/2
    risk=sign*(e-sl)
    r_at=lambda price:sign*(price-e)/risk
    start=(int(t["opened"])//60+1)*60
    deadline=int(t["close_by"])//60*60
    entry_end=min(start+ENTRY_WINDOW,deadline)
    last=int(t["last_bar"]); filled=t.get("filled_at"); live=t.get("live_r")
    def done(st,r=None,at=None,next_at=None):
        return st,r,at if st!="OPEN" else None,last if next_at is None else next_at,live,filled
    if last<start or last%60 or (filled is not None and (not finite(filled) or not start<=filled<last)):
        return done("INVALID",at=now)
    while True:
        if filled is None and last>=entry_end:
            return done("UNFILLED",at=last)
        if watermark is None or last>watermark:
            # The awaited bar might still arrive. A bounded late interval
            # beyond the required complete minute means unknown path.
            if now>=last+60+LATE_GRACE:return done("DATA_GAP",at=now)
            return done("OPEN")
        if last in bad or last not in bars:return done("DATA_GAP",at=now)
        o,h,l,c=bars[last]
        exit_open=o-sign*half
        worst=(l if sign>0 else h)-sign*half
        best=(h if sign>0 else l)-sign*half
        end=last+60
        if filled is None:
            # Exact touch on entry quote side; not a broker fill.
            if l+sign*half<=e<=h+sign*half:
                filled=last
                # Entry and stop ordering is ambiguous; conservatively
                # credit the stop, never a target or pre-entry open gap.
                if sign*(worst-sl)<=0:
                    live=r_at(sl);return done("STOP",live,end,end)
                live=r_at(c-sign*half)
        elif last>=deadline:
            px=exit_open if sign*(exit_open-sl)<=0 else tp if sign*(exit_open-tp)>=0 else exit_open
            st="STOP" if sign*(exit_open-sl)<=0 else "TARGET" if sign*(exit_open-tp)>=0 else "TIME"
            live=r_at(px);return done(st,live,last,end)
        elif sign*(worst-sl)<=0:
            px=min(exit_open,sl) if sign>0 else max(exit_open,sl)
            live=r_at(px);return done("STOP",live,end,end)
        elif sign*(best-tp)>=0:
            live=r_at(tp);return done("TARGET",live,end,end)
        else:
            live=r_at(c-sign*half)
        last=end


def advance(db,m,now):
    bars,bad,watermark=minute_path(m,now)
    rows=B.rows(db,"SELECT * FROM gold_score_research WHERE status='OPEN' AND integrity_version=?",(VERSION,))
    with db() as con:
        for t in rows:
            st,r,closed,last,live,filled=step(t,bars,bad,watermark,now)
            con.execute("""UPDATE gold_score_research SET status=?,r=?,closed=?,last_bar=?,live_r=?,filled_at=?
                         WHERE candle=? AND setup=? AND side=? AND status='OPEN' AND integrity_version=?""",
                        (st,r,closed,last,live,filled,t["candle"],t["setup"],t["side"],VERSION))


def view(db,need=30):
    rows=B.rows(db,"SELECT * FROM gold_score_research ORDER BY closed,candle")
    out={}
    for cohort in ("score_blocked","score_passed"):
        rr=[r for r in rows if r["cohort"]==cohort]
        current=[r for r in rr if r["integrity_version"]==VERSION]
        done=[r for r in current if finite(r["r"]) and finite(r["closed"]) and r["status"] in TERMINAL and finite(r["filled_at"])]
        unfilled=sum(t["status"]=="UNFILLED" for t in current)
        pending=sum(t["status"]=="OPEN" for t in current)
        unresolved=len(current)-len(done)-unfilled-pending
        stats=B.judge([(t["closed"],t["r"]) for t in done],need)
        classifiable=len(done)+unfilled
        out[cohort]={"observed":len(rr),"current":len(current),"legacy_unverified":len(rr)-len(current),
            "open":pending,"unfilled":unfilled,"unresolved":unresolved,"classifiable":classifiable,
            "wins":sum(t["r"]>0 for t in done),"losses":sum(t["r"]<0 for t in done),
            "flat":sum(t["r"]==0 for t in done),"net_r":stats["total"],"average_r":stats["avg"],
            "net_r_per_classifiable_candidate":round(sum(t["r"] for t in done)/classifiable,4) if classifiable else None,
            "win_rate":stats["win"],"confidence_lower_r":stats["low"],"closed":stats["n"],
            "rank_excluded":sum(not t["ranked"] for t in current),"proven":stats["proven"]}
    b,p=out["score_blocked"],out["score_passed"]
    if b["closed"]<need or p["closed"]<need:
        recommendation="collect more same-gate observations"
    elif b["unresolved"] or p["unresolved"]:
        recommendation="unresolved paths remain; score change not justified"
    elif b["wins"]>b["losses"] and b["net_r"]>0 and b["proven"]:
        recommendation="candidate for a controlled no-score paper trial; not automatic promotion"
    else:
        recommendation="retain the score; positive blocked expectancy not proven"
    return {"version":VERSION,"cohorts":out,"minimum_each":need,"recommendation":recommendation,
            "note":"Current model: exact planned entry quote-side touch on completed OANDA M1 MID + frozen observed spread, starting strictly after observation, 3-minute entry window; stop first, no target on entry bar, no fill or outcome across missing minutes, deadline rounded down to a minute open. Legacy outcomes retained but unverified and excluded. Hypothetical observations, not observed fills or account P&L."}
