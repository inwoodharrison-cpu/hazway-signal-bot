"""Read-side projection for licensed raw quote/Atlas refresh evidence.

Public published paper signal history and council decisions are separate from
broker observations. Do not change their visibility here or mutate worker
state. The owner still receives the original technical evidence.
"""
import re

PRIVATE_QUOTE={"price":None,"status":"PRIVATE FEED","source":"OANDA","streaming":False}


def _atlas_note(row,agent=None):
    """Atlas logs can duplicate its raw close and exact key levels.

    Limit redaction to the periodic price snapshot format (not published
    signal decisions or ordinary operational messages).
    """
    if not isinstance(row,dict):return row
    who=agent or row.get("agent")
    note=row.get("note")
    if who in ("liquidity","smc") and isinstance(note,str) and row.get("status")!="failed":
        return {**row,"note":"Technical price details private · sign in"}
    if who!="atlas":return row
    if isinstance(note,str) and re.match(r"^gold\s+[-+]?\d",note,re.IGNORECASE):
        m=re.match(r"^gold\s+[-+]?\d[^·]*·\s*4h\s+(UP|DOWN|\?)\s*·\s*daily\s+(UP|DOWN|\?)",note,re.IGNORECASE)
        label=f"4h {m.group(1)} · daily {m.group(2)} · " if m else ""
        return {**row,"note":label+"Private chart prices and key levels · sign in"}
    return row


def _only(row, fields):
    return {k:row[k] for k in fields if isinstance(row,dict) and k in row}


def _public_candidate(row):
    # A research candidate is not a published signal. Keep its identity,
    # decision clock and checks; exact quote-linked geometry remains private.
    fields=("family","side","tf","confirmed_at","stage","observed_at")
    result=_only(row,fields)
    if isinstance(row,dict) and "checks" in row:
        result["checks"]=[_only(check,("name","pass")) for check in row["checks"] or []]
    if isinstance(row,dict) and "result" in row:
        result["result"]=_only(row["result"],("status","R","closed_at","version"))
    return result


def _public_tracks(rows):
    tracks=[]
    for row in rows or []:
        if not isinstance(row,dict):continue
        t=_only(row,("family","tf","side","first_seen","last_seen","state","first_confirmed","lead_s"))
        if "evidence" in row:t["evidence"]=_public_candidate(row["evidence"])
        tracks.append(t)
    return tracks


def _public_role_container(out):
    roles=out.get("roles")
    if isinstance(roles,dict):
        return {**out,"roles":{k:_atlas_note(v,k) for k,v in roles.items()}}
    return dict(out)


def _public_study(out):
    result=dict(out)
    if "recent" in out:result["recent"]=[_public_candidate(x) for x in out["recent"] or []]
    return result


def _public_readiness(out):
    result=_public_role_container(out)
    if isinstance(out.get("last_structure_gate"),dict):
        raw=out["last_structure_gate"]
        result["last_structure_gate"]=_only(raw,("state","version","passed"))
        result["last_structure_gate"]["prices_private"]=True
    return result


def public_snapshot(out):
    """Hide exact licensed feed and unpublished research snapshot prices."""
    result=_public_readiness(out)
    if "quote" in result:result["quote"]=dict(PRIVATE_QUOTE)
    if isinstance(out.get("intel"),dict) and isinstance(out["intel"].get("atlas"),dict):
        at=out["intel"]["atlas"]
        # Level prices and their distances can reconstruct the latest close;
        # names like 'Round 3,000' also encode exact levels.
        result["intel"]={**out["intel"],"atlas":{
            **{k:at.get(k) for k in ("at","trend_4h","trend_daily")},
            "price":None,"levels":[],"support":None,"resistance":None,"prices_private":True,
        }}
    if isinstance(out.get("agents"),dict):
        result["agents"]={k:_atlas_note(v,k) for k,v in out["agents"].items()}
    if isinstance(out.get("agent_log"),dict):
        result["agent_log"]={k:[_atlas_note(row,k) for row in rows] if isinstance(rows,list) else rows for k,rows in out["agent_log"].items()}
    if isinstance(out.get("desk_roles"),dict):
        result["desk_roles"]=_public_role_container(out["desk_roles"])
    if isinstance(out.get("sdp_v4"),dict):
        fields=("version","symbol","feed","tf","bar_time","bar_close","fresh","age_s","armed","touched",
                "bias","signal","trade_side","active","long_score","short_score")
        result["sdp_v4"]={k:{**_only(v,fields),"prices_private":True} for k,v in out["sdp_v4"].items()
                          if isinstance(v,dict)}
    if isinstance(out.get("radar"),dict):
        raw=out["radar"]
        result["radar"]={**_only(raw,("state","at","version","trends","scope")),
                         "price":None,"prices_private":True,
                         "levels":[_only(x,("name","kind")) for x in raw.get("levels") or []],
                         "ranges":{k:_only(v,("name",)) for k,v in (raw.get("ranges") or {}).items()},
                         "opportunities":[_public_candidate(x) for x in raw.get("opportunities") or []]}
    if "tracks" in out:result["tracks"]=_public_tracks(out["tracks"])
    if "groups" in out and "promotion" in out and "recent" in out:
        result["recent"]=_public_study(out)["recent"]
    if isinstance(out.get("intelligence_study"),dict):
        result["intelligence_study"]=_public_study(out["intelligence_study"])
    if isinstance(out.get("opportunity_review"),dict):
        review=out["opportunity_review"]
        result["opportunity_review"]={**review,"tracks":_public_tracks(review.get("tracks",[]))}
    if isinstance(out.get("readiness"),dict):result["readiness"]=_public_readiness(out["readiness"])
    if isinstance(out.get("briefings"),list):
        result["briefings"]=[{**b,"readiness":_public_readiness(b["readiness"])}
                             if isinstance(b,dict) and isinstance(b.get("readiness"),dict) else b for b in out["briefings"]]
    for key in ("chat","events","transfers"):
        if isinstance(out.get(key),list):
            result[key]=[_atlas_note(row) for row in out[key]]
    if isinstance(result.get("intel"),dict):result["intel"]=_public_technical_intel(result["intel"])
    if isinstance(result.get("strategy_direct"),dict):result["strategy_direct"]=_public_direct(result["strategy_direct"])
    if isinstance(result.get("waiting"),list):
        result["waiting"]=[_only(x,("side","strat","until")) for x in _items(result["waiting"])]
    return result

# Unpublished execution geometry belongs to the existing owner/price
# entitlement. These projections keep aggregate research, status and safe
# classifications; they are not blanket anonymization of published trades.
def _items(rows):
    return [x for x in (rows or []) if isinstance(x,dict)]

def _public_outcome(row):
    result=_only(row,("status","R","closed_at","integrity_version","version","cost_R"))
    if isinstance(row,dict) and type(row.get("tp1")) is bool:result["tp1"]=row["tp1"]
    return result

def _public_mtf(out):
    if not isinstance(out,dict): return out
    result=_only(out,("version","mode","cutoff","aligned","complete","strict_shadow_eligible"))
    for k in ("4h_direction","1h_structure","15m_setup","5m_entry"):
        if isinstance(out.get(k),dict):
            result[k]=_only(out[k],("direction","bars","closed_at","rule","alignment","structure_event","trend_before_break","setup"))
    return {**result,"prices_private":True}

def _public_gate(out):
    if not isinstance(out,dict): return out
    data=_only(out,("version","state","confirmed_at","passed"))
    if isinstance(out.get("checks"),list):
        data["checks"]=[_only(x,("name","passed")) for x in _items(out["checks"])]
    return {**data,"prices_private":True}

def _public_precision(out, *, report=False):
    if not isinstance(out,dict): return out
    if report:
        result=_only(out,("version","candidates","minute_integrity","execution_counts","paired","regimes","strategy_regimes","holdout","scope"))
        if "current" in out:result["current"]=_public_precision(out["current"])
        result["recent"]=[]
        for row in _items(out.get("recent")):
            r=_only(row,("official_signal_id","strategy","state"))
            if isinstance(row.get("official_outcome"),dict):r["official_outcome"]=_only(row["official_outcome"],("status","tracking_version","tracking_state","scope"))
            r["evidence"]=_public_precision(row.get("evidence"))
            r["outcomes"]={k:_public_outcome(v) for k,v in (row.get("outcomes") or {}).items() if isinstance(v,dict)}
            result["recent"].append(r)
    else:
        result=_only(out,("version","decision_at","state"))
        for k,fields in (("execution",("state","source","spread_state","quote_age_s")),("regime",("state",)),("entry_stage",("state",))):
            if isinstance(out.get(k),dict):result[k]=_only(out[k],fields)
    return {**result,"prices_private":True}

def _public_quality(out):
    if not isinstance(out,dict): return out
    result=_only(out,("policy",))
    result["loss_reviews"]=[]
    for row in _items(out.get("loss_reviews")):
        r=_only(row,("version","signal_id","official_status","state","start","end","mae_pips","mfe_pips","observed_max_stop_overshoot_pips"))
        r["original"]=_only(row.get("original"),("risk_pips","tf","side","setup"))
        for k in ("alternatives","fixed_target_alternatives"):
            if isinstance(row.get(k),dict):
                r[k]={p:_only(v,("status","tp1","stop_survived_observed_horizon","rr1","model")) for p,v in row[k].items() if isinstance(v,dict)}
        result["loss_reviews"].append(r)
    return {**result,"prices_private":True}

def _public_direct(out):
    if not isinstance(out,dict): return out
    result=_only(out,("enabled","mode","structure_policy"))
    result["recent"]=[]
    for row in _items(out.get("recent")):
        r=_only(row,("version","state","updated_at","signal_id","trade_outcome","council","score"))
        r["delivery"]=[_only(v,("channel","state","confirmation_age_s","quote_age_s","request_ms")) for v in _items(row.get("delivery"))]
        # The published signal ledger is already a separate public contract.
        # Do not expose unpublished candidate plans or private delivery IDs.
        r["signal"]=_only(row.get("signal"),("strat","side","tf","time","risk_pips"))
        m=row.get("mandatory")
        if isinstance(m,dict):
            r["mandatory"]=_only(m,("version","strategy","tf","verified","required","satisfied","policy_path"))
            if "timeframe_review" in m:r["mandatory"]["timeframe_review"]=_public_mtf(m["timeframe_review"])
            if "structure_gate" in m:r["mandatory"]["structure_gate"]=_public_gate(m["structure_gate"])
        result["recent"].append(r)
    if "precision" in out:result["precision"]=_public_precision(out["precision"],report=True)
    if "quality" in out:result["quality"]=_public_quality(out["quality"])
    if isinstance(out.get("comparison"),dict):
        c=out["comparison"]
        safe=_only(c,("version","scope","minute_integrity","sampled_quote_replay","strategy_selection","publication_policy_paths","verified_risk_clear","direct_published","pending","direct","council_selected","profitable_council_rejects","losing_council_rejects","historical"))
        if isinstance(c.get("structure_gate"),dict):
            safe["structure_gate"]=_only(c["structure_gate"],("scope","counts","cohorts"))
        if isinstance(c.get("rejection_benchmark"),dict):
            b=c["rejection_benchmark"]
            groups=b.get("groups") or {}
            # Keys are free-form rejection reasons and can contain raw prices.
            # Keep anonymous group metrics instead of leaking the reason string.
            safe["rejection_benchmark"]={"scope":b.get("scope"),"groups":{f"group_{i+1}":v for i,v in enumerate(groups.values())},"reason_details_private":True}
        safe["post_upgrade_trade_audit"]=[{**_only(x,("signal_id","strategy","side","risk_pips","clearance_pips","spread_source")),"outcome":_public_outcome(x.get("outcome"))} for x in _items(c.get("post_upgrade_trade_audit"))]
        result["comparison"]=safe
    return {**result,"prices_private":True}

def public_desk_report(out,kind):
    if kind=="direct":return _public_direct(out)
    if kind=="precision":return _public_precision(out,report=True)
    if kind=="quality":return _public_quality(out)
    if kind=="timeframes":
        return {**_only(out,("comparison","structure_policy")),
                "current":_public_mtf(out.get("current")),
                "last_structure_gate":_public_gate(out.get("last_structure_gate")),"prices_private":True}
    raise ValueError("unknown desk public projection")

def _public_technical_intel(out):
    result=dict(out)
    if isinstance(out.get("structure"),dict):
        v=out["structure"]
        result["structure"]={**_only(v,("bias","aligned")),"tfs":{k:_only(t,("trend","event")) for k,t in (v.get("tfs") or {}).items()},"prices_private":True}
    if isinstance(out.get("liquidity"),dict):
        v=out["liquidity"]
        result["liquidity"]={**_only(v,("bias",)),"levels":[],"sweeps":[],"level_count":len(v.get("levels") or []),"sweep_count":len(v.get("sweeps") or []),"prices_private":True}
    if isinstance(out.get("smc"),dict):
        v=out["smc"]
        result["smc"]={**_only(v,("bias",)),"zones":[],"zone_count":len(v.get("zones") or []),"prices_private":True}
    if "timeframe_review" in out:result["timeframe_review"]=_public_mtf(out["timeframe_review"])
    if "structure_gate" in out:result["structure_gate"]=_public_gate(out["structure_gate"])
    if "precision_entry" in out:result["precision_entry"]=_public_precision(out["precision_entry"])
    for k,fields in (("execution_review",("version","state")),("strong_review",("version","state","score","support","verdict")),("dappa",("state","buy_n","sell_n","bias"))):
        if isinstance(out.get(k),dict):result[k]={**_only(out[k],fields),"prices_private":True}
    return result
