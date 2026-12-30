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
    if not isinstance(row,dict) or (agent or row.get("agent"))!="atlas":return row
    note=row.get("note")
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
    if isinstance(roles,dict) and "atlas" in roles:
        return {**out,"roles":{**roles,"atlas":_atlas_note(roles["atlas"],"atlas")}}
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
    if isinstance(out.get("agents"),dict) and "atlas" in out["agents"]:
        result["agents"]={**out["agents"],"atlas":_atlas_note(out["agents"]["atlas"],"atlas")}
    if isinstance(out.get("agent_log"),dict) and "atlas" in out["agent_log"]:
        result["agent_log"]={**out["agent_log"],"atlas":[_atlas_note(row,"atlas") for row in out["agent_log"]["atlas"]]}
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
    return result
