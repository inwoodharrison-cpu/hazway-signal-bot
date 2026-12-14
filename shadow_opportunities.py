"""Prospective broad scanner; separate paper research records, no order side effects."""
import json,time
from collections import defaultdict
from broad_paper_replay import replay
from decision_audit import outcome_metrics
from desk_forward import paper_result

VERSION="broad-shadow-v1"

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS broad_shadow_cases(
        id TEXT PRIMARY KEY, observed REAL NOT NULL, evidence TEXT NOT NULL, result TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS broad_shadow_status(
        id INTEGER PRIMARY KEY CHECK(id=1), evidence TEXT NOT NULL)""")

def advance(con,rows,now):
    for cid,observed,raw in con.execute("SELECT id,observed,evidence FROM broad_shadow_cases WHERE result IS NULL AND observed>=?",(now-3*86400,)):
        x=json.loads(raw)
        r=paper_result(x,x,rows,observed,now)
        if r is not None:
            con.execute("UPDATE broad_shadow_cases SET result=? WHERE id=? AND result IS NULL",(json.dumps(r),cid))
    con.execute("UPDATE broad_shadow_cases SET result=? WHERE result IS NULL AND observed<?",(json.dumps({"status":"not evaluated within window"}),now-3*86400))
    con.execute("DELETE FROM broad_shadow_cases WHERE observed<?",(now-35*86400,))

def capture(S,rows,checkpoint):
    # Capture settings and actual observed time; do not retrospectively credit a missed entry.
    settings=S.agents.get_settings(S)
    brief={"settings":settings,"before_session":True,"max_stop_pips":S.MAX_SL_PIPS,"agent_accuracy":settings.get("agent_accuracy") or {}}
    result=replay(rows,checkpoint,checkpoint+1,brief,S.agents.quant_score,budget_s=10)
    now=time.time()
    with S.db() as con:
        schema(con)
        advance(con,rows,now)
        count=0
        for x in result["cases"]:
            if not 0<=now-checkpoint<=150: continue
            key=json.dumps([VERSION,x["strategy"],x["side"],checkpoint],separators=(",",":"))
            x={k:v for k,v in x.items() if k!="result"}
            count+=con.execute("INSERT OR IGNORE INTO broad_shadow_cases VALUES(?,?,?,NULL)",(key,now,json.dumps(x,allow_nan=False,default=str))).rowcount
        status={"version":VERSION,"observed_at":now,"checkpoint":checkpoint,"registered":result["registered"],
                "strategies_checked":result["strategies_checked"],"errors":result["errors"],"budget_exhausted":result["budget_exhausted"],
                "state":"partial" if result["state"]=="partial" or now-checkpoint>150 else "observed",
                "candidates_detected":result["case_count"],"new_candidates_saved":count}
        con.execute("INSERT OR REPLACE INTO broad_shadow_status VALUES(1,?)",(json.dumps(status),))
    return status

def report(con):
    schema(con)
    row=con.execute("SELECT evidence FROM broad_shadow_status WHERE id=1").fetchone()
    latest=json.loads(row[0]) if row else {"state":"not observed"}
    groups=defaultdict(list); recent=[]
    for at,raw,result in con.execute("SELECT observed,evidence,result FROM broad_shadow_cases ORDER BY observed"):
        x=json.loads(raw); r=json.loads(result) if result else {"status":"pending"}
        groups["all"].append(r)
        groups["strategy:"+x["strategy"]].append(r)
        groups["score:"+str(x["score"])].append(r)
        for reason in x["reasons"]: groups["rejection:"+reason].append(r)
        for key,gate in x["grid"].items():
            if gate["eligible"]: groups["threshold:"+key].append(r)
        recent.append({**x,"observed_at":at,"result":r})
    for n in (7,8,9,10):
        groups.setdefault("score:"+str(n),[])
        for c in (60,70,80): groups.setdefault(f"threshold:{n}/{c}",[])
    return {"version":VERSION,"latest":latest,"candidate_count":len(recent),
            "groups":{k:outcome_metrics(v) for k,v in groups.items()},"recent":recent[-80:],
            "scope":"Prospective closed-candle technical research only; does not reconstruct live council votes, calendar, quote eligibility or portfolio risk. Candidate outcomes overlap. No publication or automatic promotion."}
