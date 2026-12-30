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


def public_snapshot(out):
    """Hide exact licensed feed data across State/Terminal/Transfers."""
    result=dict(out)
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
    roles=(out.get("desk_roles") or {}).get("roles")
    if isinstance(roles,dict) and "atlas" in roles:
        result["desk_roles"]={**out["desk_roles"],"roles":{**roles,"atlas":_atlas_note(roles["atlas"],"atlas")}}
    for key in ("chat","events","transfers"):
        if isinstance(out.get(key),list):
            result[key]=[_atlas_note(row) for row in out[key]]
    return result
