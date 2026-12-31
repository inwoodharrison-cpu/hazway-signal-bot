"""One shared review and forward-watch registry, never an execution roster."""
import hashlib,json,time
from . import gold_candidate_challenge as initial
from . import gold_candidate_coverage as extended

def _identity(version,name,mode,target):
    return hashlib.sha256(json.dumps([version,name,mode,target],separators=(",",":")).encode()).hexdigest()[:20]

def catalog(db,include_forward=True):
    # Verify exact registered detector specification from a fixed code catalogue.
    specs={n:(tf,fn,p) for n,tf,fn,p in initial.PRICE+extended.PRICE}
    reports=[initial.report(db),extended.report(db)]
    picks={}
    for report in reports:
        if report.get("state")!="recorded":continue
        for strategy in report.get("strategies",[]):
            name=strategy.get("name")
            if name not in specs:continue # separate venue requires its own validated live feed
            tf,fn,params=specs[name]
            family=extended.FAMILY.get(fn,fn)
            for p in strategy.get("profiles",[]):
                if not p.get("possible_research_candidate") or p.get("known",0)<12 or not p.get("stressed_R_known",0)>0:continue
                ident=_identity(report["version"],name,p["mode"],p["tp1_pips"])
                entry={"id":ident,"name":name,"family":family,"tf":tf,"detector":fn,"parameters":params,
                       "rules":strategy["rules"],"receipt":report["version"],"from":report.get("evaluation_from"),"until":report.get("evaluation_until"),
                       "profile":p,"forward_name":"Gold candidate "+ident+" · "+name,
                       "watch_eligible":True,"activation":False}
                # Prefer extended evidence, then larger resolved sample; not arbitrary parameter count.
                rank=(report["version"]==extended.VERSION,p["tp1_goal_screen"],p["stressed_R_known"]/max(1,p["entered"]),p["known"])
                if family not in picks or rank>picks[family][0]:picks[family]=(rank,entry)
    reviews={};watch_receipt=None;last_due_receipt=None;last_checked={}
    try:
        with db() as con:
            r=con.execute("SELECT v FROM settings WHERE k='gold_candidate_owner_reviews_v1'").fetchone()
        reviews=json.loads(r[0]) if r else {}
    except Exception:pass
    try:
        with db() as con:
            recent=con.execute("SELECT checkpoint,evidence FROM all_session_scan_audit ORDER BY checkpoint DESC LIMIT 30").fetchall()
        ids={item["id"] for _,item in picks.values()}
        for checkpoint,raw in recent:
            evidence=json.loads(raw)
            observed=evidence.get("candidate_watch")
            if evidence.get("provider")!="oanda" or not isinstance(observed,dict):continue
            receipt={"checkpoint":checkpoint,**observed}
            if watch_receipt is None:watch_receipt=receipt
            if observed.get("due",0)>0 and last_due_receipt is None:last_due_receipt=receipt
            for ident in observed.get("checked_ids",[]):
                if ident in ids and ident not in last_checked:
                    last_checked[ident]={"at":checkpoint,"detected":ident in observed.get("detected_ids",[])}
    except Exception:pass
    entries=[]
    for _,item in sorted(picks.values(),key=lambda x:x[0],reverse=True):
        item["review"]="approved for paper forward review" if item["id"] in reviews else "awaiting owner review"
        item["last_check"]=last_checked.get(item["id"])
        entries.append(item)
    if include_forward:
        from .candidate_forward import summary
        evidence=summary(db,entries)
        for item in entries:item["forward"]=evidence[item["id"]]
    return {"version":"gold-candidate-registry-v1","state":"available" if entries else "awaiting positive evidence",
            "count":len(entries),"candidates":entries,"publication":False,"activation":False,"watch_receipt":watch_receipt,"last_due_receipt":last_due_receipt,
            "initial_state":reports[0].get("state"),"extended_state":reports[1].get("state"),
            "scope":"Distinct positive historical models, not independent proof. Scanner watches exact rule in the existing all-session forward study. Approval records owner review only; no order or automatic paper-signal promotion."}

def approve(db,ident):
    if not isinstance(ident,str) or len(ident)!=20 or not any(x["id"]==ident for x in catalog(db,include_forward=False)["candidates"]):return False
    with db() as con:
        r=con.execute("SELECT v FROM settings WHERE k='gold_candidate_owner_reviews_v1'").fetchone()
        current=json.loads(r[0]) if r else {}
        current[ident]=time.time()
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('gold_candidate_owner_reviews_v1',?)",(json.dumps(current),))
    return True

def watch(db,rows,checkpoint,attempted):
    """Piggyback actual scanner's guarded fresh-confirmation detector; no separate order route."""
    from asia_paper import detect
    import strategies as SG
    c=catalog(db,include_forward=False)["candidates"]
    rules={x["forward_name"]:(getattr(SG,x["detector"]),x["parameters"],x["tf"]) for x in c}
    def raw(name,fives,entry,minutes):
        fn,params,tf=rules[name]
        b=minutes if tf==1 else SG.resample(fives,tf)
        return fn(b,**params)
    hits,checked,errors,due=detect(rows,checkpoint,rules,raw,budget=2,attempted_at=attempted)
    ids={x["forward_name"]:x["id"] for x in c}
    return hits,{"available":len(rules),"due":due,"checked":len(checked),"errors":len(errors),"detections":len(hits),
                 "checked_ids":[ids[n] for n in checked],"detected_ids":sorted({ids[s["strat"]] for s in hits}),
                 "scope":"Forward research only; no publication or account changes."}
