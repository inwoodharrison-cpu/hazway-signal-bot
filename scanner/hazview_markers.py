"""Owner-only, read-only projection of recorded gold trade/candidate entries.

A marker is not an order. Archived ledgers and research observations never
enter Hazway Auto's active paper P&L. Missing historical observations are not
reconstructed from current candles or from the aggregate backtest report.
"""
import datetime as dt
import math

PAPER_TABLES = ("scanner_paper", "scanner_paper_before_20261228")
SIGNAL_TABLES = ("signals", "signals_before_20261217")
RESEARCH_TABLES = ("gold_entry_research", "gold_score_research", "gold_review")


def number(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (ValueError, TypeError, OverflowError):
        return None


def timestamp(v):
    n = number(v)
    if n is not None:
        return n if n > 0 else None
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        n = t.timestamp()
        return n if n > 0 else None
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def rows(con, table, tables, since=0):
    # All names are fixed constants, never supplied by an API client. Older
    # installations may lack an archive or a new research ledger.
    if table not in tables:
        return ()
    col={"scanner_paper":"opened","scanner_paper_before_20261228":"opened",
         "gold_entry_research":"opened","gold_score_research":"opened",
         "gold_review":"at","gold_zone_watch":"opened"}.get(table)
    sql=f'SELECT rowid AS _marker_rowid, * FROM "{table}"'
    cur=con.execute(sql+f" WHERE {col}>=?",(since,)) if since and col else con.execute(sql)
    cols = [d[0] for d in cur.description]
    return (dict(zip(cols, r)) for r in cur)


def projection(db, since=0):
    """All available recorded XAUUSD entries since a timestamp.

    Multiple stop/target research variants at the *same observed entry* are
    grouped to avoid painting identical calls repeatedly. Individual outcomes
    remain accessible in the research ledger, and are not blended into P&L.
    """
    out, groups = [], {}

    def marker(r, table, kind, at, setup=None, source=None, reason=None):
        opened = timestamp(at)
        entry = number(r.get("entry"))
        side = str(r.get("side") or "").upper()
        if opened is None or opened < since or entry is None or entry <= 0 or side not in ("BUY", "SELL"):
            return None
        archived = table in (PAPER_TABLES[1], SIGNAL_TABLES[1])
        status = str(r.get("status") or "RECORDED")
        if archived and status == "OPEN":
            status = "ARCHIVED (was open)"
        return {"id": table + ":" + str(r["_marker_rowid"]), "kind": kind,
                "source": source, "side": side, "opened": opened, "entry": entry,
                "setup": str(setup or r.get("setup") or "Setup"), "status": status,
                "archived": archived, "stop": number(r.get("stop", r.get("sl"))),
                "target": number(r.get("target", r.get("tp1"))),
                "reason": reason, "count": 1}

    with db() as con:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in PAPER_TABLES:
            for r in rows(con, table, tables,since):
                if r.get("sym") != "XAUUSD":
                    continue
                m = marker(r, table, "paper", r.get("opened"), source="Hazway Auto paper")
                if m:
                    # A live trailing exit carries a distant placeholder TP.
                    from .book import open_ended, target_now
                    if open_ended(r):
                        m["target"] = None
                    elif r.get("manual_target") is not None:
                        m["target"] = target_now(r)
                        m["reason"] = "Owner target override"
                    out.append(m)
        for table in SIGNAL_TABLES:
            for r in rows(con, table, tables,since):
                if r.get("symbol") != "XAUUSD":
                    continue
                m = marker(r, table, "signal", r.get("received"), source="Gold signal bot")
                if m:
                    out.append(m)
        for table in RESEARCH_TABLES:
            for r in rows(con, table, tables,since):
                if table == "gold_entry_research":
                    variant=str(r.get("variant") or "")
                    zone_live=variant.startswith("sdp_live_")
                    m = marker(r, table, "zone_entry" if zone_live else "research", r.get("opened"),
                               setup=variant, source="Live zone test" if zone_live else "Entry research")
                    if m:
                        m.update(zone=number(r.get("zone")),zone_far=number(r.get("zone_far")),
                                 confirmation_at=timestamp(r.get("confirmation_at")),watch_at=timestamp(r.get("setup_at")),
                                 zone_color=variant.split("_")[2] if zone_live else None)
                        if m["confirmation_at"] is not None:
                            m["latency_s"]=round(m["opened"]-m["confirmation_at"],1)
                elif table == "gold_score_research":
                    cohort = str(r.get("cohort") or "")
                    if cohort not in ("score_blocked", "score_passed"):
                        continue
                    m = marker(r, table, "research", r.get("opened"),
                               source="Score-only research",
                               reason="Score blocked" if cohort == "score_blocked" else "Score passed")
                else:
                    m = marker(r, table, "skipped", r.get("at"),
                               source="Rejected setup observation", reason=str(r.get("reason") or "Rejected"))
                if not m:
                    continue
                # Group only identical time/price/direction observations. Do
                # not merge distinct calls or select a winner on hindsight.
                key = (table, m["opened"], m["entry"], m["side"], m["reason"],m.get("zone_color"))
                if key not in groups:
                    groups[key] = m
                    m["variants"] = [m["setup"]]
                else:
                    g = groups[key]
                    g["count"] += 1
                    if m["setup"] not in g["variants"]:
                        g["variants"].append(m["setup"])
                    # A group may have different stop/target/outcome variants;
                    # don't imply the first variant represents the others.
                    g["stop"] = g["target"] = None
                    g["status"] = "Multiple hypothetical variants"
        for r in rows(con,"gold_zone_watch",tables,since):
            m=marker(r,"gold_zone_watch","zone_watch",r.get("opened"),
                     setup=f"{r.get('color','Zone').title()} zone touch",source="Live OANDA zone watch",
                     reason=r.get("reason"))
            if m:
                m.update(zone=number(r.get("top") if r.get("side")=="BUY" else r.get("bottom")),
                         zone_far=number(r.get("bottom") if r.get("side")=="BUY" else r.get("top")),
                         zone_color=r.get("color"),quote_at=timestamp(r.get("quote_at")))
                out.append(m)
    out.extend(groups.values())
    return sorted(out, key=lambda r: (-r["opened"], r["id"]))
