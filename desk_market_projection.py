"""Read-side projection for licensed raw quote/Atlas refresh evidence.

Public published paper signal history and council decisions are separate from
broker observations. Do not change their visibility here or mutate worker
state. The owner still receives the original technical evidence.
"""
import re

PRIVATE_QUOTE={"price":None,"status":"PRIVATE FEED","source":"OANDA","streaming":False}


def _atlas_note(row,agent=None):
    """Project known price-bearing worker notes, not published signal records.

    Worker status and chat can repeat licensed quotes or unapproved candidate
    geometry. Redact the specific generated formats at the shared public
    boundary; keep operational classifications, counts and published decisions.
    """
    if not isinstance(row,dict):return row
    who=agent or row.get("agent")
    note=row.get("note")
    if not isinstance(note,str):return row
    # Periodic scanner/management heartbeat formats include an exact OANDA
    # close or live quote. Preserve session/armed lineup and position count,
    # not the private price. Generic fallback handles a truncated note.
    if who=="listener" and re.match(r"^gold\s+[-+]?\d",note,re.IGNORECASE):
        m=re.match(r"^gold\s+[-+]?\d[^·]*·\s*((?:ASIA|LONDON|OVERLAP|NEW YORK) session · calling: .+)$",note,re.IGNORECASE)
        return {**row,"note":(m.group(1)+" · " if m else "")+"Private chart price · sign in"}
    if who=="manager" and re.match(r"^managing\s+\d+\s+open call\(s\)\s*·\s*gold\s+[-+]?\d",note,re.IGNORECASE):
        m=re.match(r"^(managing\s+\d+\s+open call\(s\))",note,re.IGNORECASE)
        return {**row,"note":m.group(1)+" · Private chart price · sign in"}
    if who=="listener" and re.match(r"^strong-call review:\s*(BUY|SELL)\s*@",note,re.IGNORECASE):
        return {**row,"note":"Strong-call candidate review · detailed evidence private · sign in"}
    # Council evidence starts with side @ entry followed by a colon; its
    # free-text reason can repeat other unpublished prices. This is a review,
    # not a confirmed signal or published ledger record.
    review=re.match(r"^\s*(BUY|SELL)\s*@\s*[-+]?\d[\d.,]*\s*(:|·)",note,re.IGNORECASE)
    if review and (row.get("kind")=="council_evidence" or row.get("recipient")=="head" or review.group(2)==":"):
        return {**row,"note":review.group(1).upper()+" candidate review · detailed evidence private · sign in"}
    if who=="head":
        # Preserve the safe decision summary if in the exact council
        # aggregate format; arbitrary veto reasons may contain geometry.
        m=re.match(r"^\s*(BUY|SELL)\s*@\s*[-+]?\d[\d.,]*\s*·\s*((?:TAKE|WAIT|SKIP) · \d+% support · \d+ for, \d+ against(?: · \d+(?:\.\d+)?% risk)?)$",note,re.IGNORECASE)
        if m:return {**row,"note":m.group(1).upper()+" council review · "+m.group(2)+" · candidate price private"}
        if re.match(r"^\s*(BUY|SELL)\s*@\s*[-+]?\d[\d.,]*\s*·\s*(?:NO TRADE\b|TAKE\b|WAIT\b|SKIP\b|[a-z_]+ veto:)",note,re.IGNORECASE) or re.match(r"^NO TRADE · final gate held · (BUY|SELL)\s*@",note,re.IGNORECASE):
            return {**row,"note":"Council candidate held or vetoed · detailed evidence private · sign in"}
    if who=="listener" and re.match(r"^got\s+(BUY|SELL)\s+XAUUSD\s+@",note,re.IGNORECASE):
        return {**row,"note":"Authenticated TradingView alert received · candidate price private"}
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


def public_sdp(snapshots):
    fields=("version","symbol","feed","tf","bar_time","bar_close","fresh","age_s","armed","touched",
            "bias","signal","trade_side","active","long_score","short_score")
    return {k:{**_only(v,fields),"prices_private":True} for k,v in snapshots.items() if isinstance(v,dict)}


def public_skipped(out):
    """Candidate-level prices and arbitrary written reasons are private.

    The existing public taken/skipped counts and outcome R summaries remain
    unchanged. Published signal geometry is still available on its own ledger.
    """
    result=_only(out,("taken","skipped","since","note","version","legacy","coverage"))
    result["rows"]=[{**_only(row,("time","market","strategy","tf","side","taken","status","r","from","integrity_version","observed_at","publication_state")),
                      "reason":None if row.get("taken") else "Detailed evidence private · sign in"}
                     for row in _items(out.get("rows"))]
    if isinstance(out.get("stopped"),dict):
        st=out["stopped"]
        result["stopped"]={**_only(st,("n",)),"why":[{"why":f"Private reason group {i+1}","n":g.get("n")}
                          for i,g in enumerate(_items(st.get("why")))]}
    return {**result,"prices_private":True}


def _public_research_receipts(rows):
    # Authenticated inbound free text (including title, market, settings,
    # source and claimed verdict) can contain private identifiers/geometry.
    # Keep the receipt's descriptive numerical research metrics, not payload.
    import math
    result=[]
    for r in _items(rows):
        d=_only(r,("date_tested","validation_state"))
        if not isinstance(d.get("date_tested"),str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",d["date_tested"]):
            d["date_tested"]=None
        d["validation_state"]="legacy_unverified" if d.get("validation_state")=="legacy_unverified" else "unverified"
        for k in ("sharpe_is","sharpe_oos","return_oos","maxdd_oos","trades"):
            v=r.get(k)
            d[k]=v if type(v) in (int,float) and math.isfinite(v) else None
        result.append({**d,"strategy":"Submitted research · sign in","market":"Private",
                       "verdict":"Unverified — research only","details_private":True})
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
        result["sdp_v4"]=public_sdp(out["sdp_v4"])
    if isinstance(out.get("radar"),dict):
        raw=out["radar"]
        result["radar"]={**_only(raw,("state","at","version","trends","scope")),
                         "price":None,"prices_private":True,
                         "levels":[_only(x,("name","kind")) for x in raw.get("levels") or []],
                         "ranges":{k:_only(v,("name",)) for k,v in (raw.get("ranges") or {}).items()},
                         "opportunities":[_public_candidate(x) for x in raw.get("opportunities") or []]}
    if isinstance(out.get("radar"),dict) and isinstance(out.get("risk"),dict) and "spread_state" in out["risk"]:
        risk=dict(out["risk"])
        risk.pop("spread_usd",None)
        risk["spread"]="OANDA two-sided quote observed; exact spread owner-only" if risk.get("spread_state")=="observed" else "Fresh two-sided OANDA quote unavailable"
        result["risk"]=risk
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
    if isinstance(result.get("research"),list):result["research"]=_public_research_receipts(result["research"])
    if isinstance(result.get("strategy_direct"),dict):result["strategy_direct"]=_public_direct(result["strategy_direct"])
    if isinstance(result.get("signals"),list):
        # Published signal geometry remains public by existing design, but
        # internal raw decision JSON and Telegram receipt IDs are not required
        # to render a published call or its status.
        signals=[]
        for r in _items(result["signals"]):
            row=dict(r)
            for key in ("raw","tg_private_id","tg_msg_id"):
                if key in row:row[key]=None
            if isinstance(row.get("raw_council"),dict):
                row["raw_council"]=_only(row["raw_council"],("verdict","support","risk_pct","for","against"))
            signals.append(row)
        result["signals"]=signals
    if isinstance(result.get("waiting"),list):
        result["waiting"]=[_only(x,("side","strat","until")) for x in _items(result["waiting"])]
    if isinstance(result.get("current_cohort"),dict):
        result["current_cohort"]=_public_cohort(result["current_cohort"])
        result["prices_private"]=True
    if isinstance(result.get("reports"),list):
        result["reports"]=[_public_training_report(r) for r in _items(result["reports"])]
        result["prices_private"]=True
    if isinstance(result.get("session_paper_research"),dict) and "official_scans" in result["session_paper_research"]:
        result["session_paper_research"]=_public_training_city(result["session_paper_research"])
        result["prices_private"]=True
        if isinstance(result.get("rooms"),list):
            # Only the review room embeds individual free-form rejection reasons.
            result["rooms"]=[{**r,"rows":list(r.get("rows") or [])[:2]+["Detailed rejection evidence private · sign in"]} if r.get("name")=="Review Room" else r for r in _items(result["rooms"])]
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
        result=_only(out,("version","candidates","minute_integrity","execution_counts","paired","regimes","strategy_regimes","holdout","scope","receipt_epoch_coverage"))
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
        r=_only(row,("version","review_version","official_tracking_version","price_basis","signal_id","official_status","state","start","end","mae_pips","mfe_pips","observed_max_stop_overshoot_pips"))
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
    if isinstance(out.get("tradingview_candidate"),dict):
        candidate=out["tradingview_candidate"]
        # Webhook geometry is validated but tf itself is arbitrary input.
        tf=candidate.get("tf")
        result["tradingview_candidate"]={**_only(candidate,("symbol","side","confirmed_at")),
                                        "tf":tf if type(tf) in (str,int) and re.fullmatch(r"[0-9]{1,4}",str(tf)) else None,
                                        "prices_private":True}
    if isinstance(out.get("sdp_v4"),dict):result["sdp_v4"]=public_sdp(out["sdp_v4"])
    if isinstance(out.get("structure"),dict):
        v=out["structure"]
        result["structure"]={**_only(v,("version","bias","aligned","available")),"tfs":{k:_only(t,("trend","event","source","completed_through")) for k,t in (v.get("tfs") or {}).items()},"prices_private":True}
    if isinstance(out.get("liquidity"),dict):
        v=out["liquidity"]
        result["liquidity"]={**_only(v,("version","bias")),"levels":[],"sweeps":[],"level_count":len(v.get("levels") or []),"sweep_count":len(v.get("sweeps") or []),"prices_private":True}
    if isinstance(out.get("smc"),dict):
        v=out["smc"]
        result["smc"]={**_only(v,("bias",)),"zones":[],"zone_count":len(v.get("zones") or []),"prices_private":True}
    if "timeframe_review" in out:result["timeframe_review"]=_public_mtf(out["timeframe_review"])
    if "structure_gate" in out:result["structure_gate"]=_public_gate(out["structure_gate"])
    if "precision_entry" in out:result["precision_entry"]=_public_precision(out["precision_entry"])
    for k,fields in (("execution_review",("version","state")),("strong_review",("version","state","score","support","verdict")),("dappa",("state","buy_n","sell_n","bias"))):
        if isinstance(out.get(k),dict):result[k]={**_only(out[k],fields),"prices_private":True}
    return result

def _public_training_scan(row):
    r=_only(row,("at","session","armed","conflict","funnel"))
    r["scan"]=_only(row.get("scan"),("at","fetch_ms","strategy_ms","newest_confirmed_minute_age_s","fresh_candidates","candidate_ages_s","funnel"))
    r["quote_at_detection"]=_only(row.get("quote_at_detection"),("status","timestamp","age_s"))
    r["detected"]=[_only(v,("strat","tf","time","side")) for v in _items(row.get("detected"))]
    r["rejected"]=[{**_only(v,("strategy","tf","time","side")),"reason":"Detailed evidence private · sign in"} for v in _items(row.get("rejected"))]
    return {**r,"prices_private":True}

def _public_cohort(co):
    if not isinstance(co,dict):return co
    result=_only(co,("groups","legacy_groups","roles","scope","integrity_version","integrity_counts"))
    result["cases"]=[{**_only(r,("time","strategy","score","selection","decision","result_integrity")),
                      "signal":_only(r.get("signal"),("side",)),
                      "result":_public_outcome(r.get("result"))} for r in _items(co.get("cases"))]
    if isinstance(co.get("scan_audit"),dict):
        sa=co["scan_audit"]
        result["scan_audit"]={**_only(sa,("scans_recorded","timing_rejections")),
                              "recent":[_public_training_scan(r) for r in _items(sa.get("recent"))]}
    return {**result,"prices_private":True}

def _public_training_report(row):
    out=_only(row,("day","created_at","version","state","source","coverage","limitations","intelligence_benchmark","session_paper_research"))
    if isinstance(row.get("cohort"),dict):out["cohort"]=_public_cohort(row["cohort"])
    if isinstance(row.get("technical_replay"),dict):
        x=row["technical_replay"]
        out["technical_replay"]={**_only(x,("version","state","scope","configuration_before_session","armed","checkpoints","cases","roles","metrics")),
                "errors":["Details private"]*len(x.get("errors") or []),
                "examples":[{**_only(v,("at","strategy","side","score","technical_verdict")),"reasons":["Details private"] if v.get("reasons") else []} for v in _items(x.get("examples"))],
                "positions_private":True,"position_count":len(x.get("positions") or [])}
    if isinstance(row.get("research"),dict):
        x=row["research"]
        out["research"]={**_only(x,("version","scope","groups")),"examples":[{**_only(v,("confirmed_at","mode","tf","side")),"outcome":_public_outcome(v.get("outcome"))} for v in _items(x.get("examples"))]}
    if row.get("debrief"):out["debrief"]=["Detailed saved debrief private · sign in"]
    return {**out,"prices_private":True}

def _public_training_city(p):
    if not isinstance(p,dict):return p
    out=dict(p)
    for key in ("recent_cases",):
        out[key]=[{**_only(v,("id","observed","session","strategy","side","tf")),"result":_public_outcome(v.get("result")),"prices_private":True} for v in _items(p.get(key))]
    out["official_scans"]=[_public_training_scan(r) for r in _items(p.get("official_scans"))]
    if isinstance(p.get("latest_review"),dict):out["latest_review"]={**_only(p["latest_review"],("t","agent","recipient","kind","status")),"note":"Detailed review private · sign in"}
    for key in ("recent_scans","latest_scan"):
        def safe_scan(r):
            if not isinstance(r,dict):return r
            return {**_only(r,("version","provider","session","checkpoint","registered","due","checked","not_attempted","ordering","partial","expired","saved")),
                    "errors":{f"error_{i+1}":"Details private" for i,_ in enumerate(r.get("errors") or {})}}
        if key in p:out[key]=[safe_scan(v) for v in _items(p[key])] if key=="recent_scans" else safe_scan(p[key])
    return {**out,"prices_private":True}
