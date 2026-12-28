"""Point-in-time scanner-score ablation. Observes both sides independently
of ranking, but never changes the actual rank, card, paper book or broker.
Only candidates that pass every other existing paper gate are counted.
"""
import copy
from . import book as B, gold_guard as G

def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS gold_score_research(
            candle INTEGER, setup TEXT, side TEXT, cohort TEXT, strength REAL, threshold REAL,
            ranked INTEGER, opened REAL, entry REAL, stop REAL, target REAL,
            spread REAL, close_by REAL,last_bar REAL,live_r REAL,status TEXT,
            closed REAL,r REAL,PRIMARY KEY(candle,setup,side))""")

def observe(db,card,m,ctx,info,paper,ranked):
    if ctx["rules"]["live"] or card["origin"]!="scanner" or card["sym"]!=G.SYM or G.feed(m,ctx["now"]):
        return False
    strength=card["strength"];threshold=ctx["rules"]["min_score"];now=ctx["now"]
    trial=copy.deepcopy(card)
    # Bypass precisely the score threshold in a detached candidate; no
    # production card is changed, and the same structural/risk gate is run.
    shadow_ctx={**ctx,"rules":{**ctx["rules"],"min_score":0}}
    G.decide(trial,m,shadow_ctx,info,paper)
    if not trial.get("checked"):
        return False
    with db() as con:
        if B.paper_entry_block(con,G.SYM,now):return False
        p=trial["plan"]
        cohort="score_blocked" if strength<threshold else "score_passed"
        return con.execute("""INSERT OR IGNORE INTO gold_score_research
            (candle,setup,side,cohort,strength,threshold,ranked,opened,entry,stop,target,
            spread,close_by,last_bar,live_r,status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,'OPEN')""",
            (m.bars[15][-1][0],p["tag"],card["side"],cohort,strength,threshold,int(ranked),now,
             p["entry"],p["stop"],p["target"],card["spread"],p.get("close_by") or now+B.PAPER_MAX_AGE,now)).rowcount==1

def advance(db,m,now):
    if G.feed(m,now): return
    candles=[r for r in m.bars.get(15,[]) if r[0]+900<=now]
    rows=B.rows(db,"SELECT * FROM gold_score_research WHERE status='OPEN'")
    with db() as con:
        for t in rows:
            st,_,r,last,live=B.paper_step(t,candles,m.quote,now)
            con.execute("""UPDATE gold_score_research SET status=?,r=?,closed=?,last_bar=?,live_r=?
                         WHERE candle=? AND setup=? AND side=? AND status='OPEN'""",
                        (st,r,now if st!="OPEN" else None,last,live,t["candle"],t["setup"],t["side"]))

def view(db,need=30):
    rows=B.rows(db,"SELECT * FROM gold_score_research ORDER BY closed,candle")
    out={}
    for cohort in ("score_blocked","score_passed"):
        rr=[r for r in rows if r["cohort"]==cohort]
        done=[r for r in rr if r["r"] is not None and r["status"]!="OPEN"]
        stats=B.judge([(t["closed"],t["r"]) for t in done],need)
        out[cohort]={"observed":len(rr),"open":len(rr)-len(done),
            "wins":sum(t["r"]>0 for t in done),"losses":sum(t["r"]<0 for t in done),
            "flat":sum(t["r"]==0 for t in done),"net_r":stats["total"],"average_r":stats["avg"],
            "win_rate":stats["win"],"confidence_lower_r":stats["low"],"closed":stats["n"],
            "rank_excluded":sum(not t["ranked"] for t in rr),"proven":stats["proven"]}
    b,p=out["score_blocked"],out["score_passed"]
    # Do not turn off the gate based on an immature or losing test.
    if b["closed"]<need or p["closed"]<need:
        recommendation="collect more same-gate observations"
    elif b["wins"]>b["losses"] and b["net_r"]>0 and b["proven"]:
        recommendation="candidate for a controlled no-score paper trial; not automatic promotion"
    else:
        recommendation="retain the score; positive blocked expectancy not proven"
    return {"cohorts":out,"minimum_each":need,"recommendation":recommendation,
            "note":"Only score ablated. Every other existing paper gate stays; overlapping hypothetical observations are not account P&L."}
