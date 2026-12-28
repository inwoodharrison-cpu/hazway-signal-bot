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
        # Join by the durable watch ID, not merely a matching variant name.
        watches = {int(r["_marker_rowid"]): r for r in rows(con,"gold_zone_watch",tables,max(0,since-600))}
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
                    parts=variant.split("_")
                    watch_id=number(r.get("setup_bar"))
                    watch=watches.get(int(-watch_id)) if watch_id is not None and watch_id<0 and watch_id.is_integer() else None
                    confirmation=timestamp(r.get("confirmation_at"))
                    observed=timestamp(r.get("opened"))
                    edge,far=number(r.get("zone")),number(r.get("zone_far"))
                    tf=parts[3] if len(parts)==5 else None
                    same=lambda a,b: a is not None and b is not None and abs(a-b)<.00001
                    side=r.get("side")
                    watch_edge=number(watch.get("top") if side=="BUY" else watch.get("bottom")) if watch else None
                    watch_far=number(watch.get("bottom") if side=="BUY" else watch.get("top")) if watch else None
                    zone_live=bool(watch and len(parts)==5 and parts[:2]==["sdp","live"] and tf in ("m1","m5")
                                   and parts[2]==watch.get("color") and parts[4] in ("reclaim","sweep")
                                   and side==watch.get("side") and same(edge,watch_edge) and same(far,watch_far)
                                   and same(timestamp(r.get("setup_at")),timestamp(watch.get("opened")))
                                   and same(confirmation,timestamp(watch.get(tf+"_at")))
                                   and timestamp(watch.get("quote_at")) is not None
                                   and timestamp(watch.get("born")) is not None
                                   and timestamp(watch.get("born"))<=timestamp(watch.get("quote_at"))<=confirmation
                                   and number(watch.get("entry")) is not None
                                   and min(edge,far)-.5<=number(watch.get("entry"))<=max(edge,far)+.5
                                   and confirmation is not None and observed is not None and 0<=observed-confirmation<=25)
                    m = marker(r, table, "zone_entry" if zone_live else "research", r.get("opened"),
                               setup=variant, source="Verified live zone test" if zone_live else "Algorithm research (not a verified live zone reaction)")
                    if m:
                        m.update(confirmation_at=confirmation,watch_at=timestamp(r.get("setup_at")))
                        if zone_live:
                            spread=number(r.get("spread"))
                            quote_at=timestamp(r.get("quote_at"))
                            quote_mid=number(r.get("quote_mid"))
                            m.update(zone=edge,zone_far=far,zone_color=parts[2],watch_id=int(-watch_id),confirmation_tf=tf,
                                     confirmation_price=number(r.get("confirmation_price")),latency_s=round(observed-confirmation,1),
                                     quote_at=quote_at if quote_at is not None and confirmation<=quote_at<=observed+2 else None)
                            # OANDA candles are mid-price; keep actual bid/ask entry in the details.
                            m["plot_price"]=quote_mid if quote_mid is not None and quote_mid>0 else m["entry"]-(1 if side=="BUY" else -1)*spread/2 if spread is not None and spread>=0 else m["entry"]
                            m["plot_at"]=m["quote_at"] or observed
                        elif variant.startswith("sdp_live_"):
                            m["reason"]="Live zone linkage not verified; diagnostic only"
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
                key = (table, m["opened"], m["entry"], m["side"], m["reason"],m.get("zone_color"),m.get("watch_id"),m.get("confirmation_at"))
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
                top,bottom=number(r.get("top")),number(r.get("bottom"))
                born,quoted=timestamp(r.get("born")),timestamp(r.get("quote_at"))
                if top is None or bottom is None or born is None or quoted is None or not born<=quoted<=m["opened"]+2 or not bottom-.5<=m["entry"]<=top+.5:
                    continue
                m.update(zone=number(r.get("top") if r.get("side")=="BUY" else r.get("bottom")),
                         zone_far=number(r.get("bottom") if r.get("side")=="BUY" else r.get("top")),
                         zone_color=r.get("color"),quote_at=timestamp(r.get("quote_at")),watch_id=int(r["_marker_rowid"]))
                m["plot_at"]=m["quote_at"] or m["opened"]
                m["plot_price"]=m["entry"]
                out.append(m)
    out.extend(groups.values())
    return sorted(out, key=lambda r: (-r["opened"], r["id"]))
