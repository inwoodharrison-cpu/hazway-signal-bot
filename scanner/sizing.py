"""Profitability checks: size, routing, decay, depth and adverse selection.

Uses prices and paper results the scanner already holds. The 0-100 rank is not a win chance.
Orders still leave through MT5. Routing only chooses between the feed quote and the MT5 quote.
"""
from . import book as B

NEED = 30
MIN_TOUCH = 1.0
ADVERSE_ATR = 0.15


def confidence(db, setup, now=None):
    """Share of closed paper trades for this setup that finished above zero. Blank until NEED trades."""
    if not setup:
        return {"pct": None, "n": 0, "wins": 0, "ready": False, "source": "paper",
                "note": "No setup name, so there is no paper record to score."}
    args, sql = [setup], "SELECT r FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND setup=?"
    if now is not None:
        sql += " AND closed<=?"
        args.append(now)
    rs = [t["r"] for t in B.rows(db, sql, args)]
    n, wins = len(rs), sum(r > 0 for r in rs)
    if n < NEED:
        return {"pct": None, "n": n, "wins": wins, "ready": False, "source": "paper",
                "note": f"Not enough closed paper trades yet ({n} of {NEED}). The rank score is not a win chance."}
    return {"pct": round(100 * wins / n, 1), "n": n, "wins": wins, "ready": True, "source": "paper",
            "note": "Share of closed paper trades for this setup that finished above zero. Past results, not a forecast."}


def size_factor(conf, today_r, max_dd_r, rules):
    """Multiplier on the normal risk. Never above 1. Never uses the rank score."""
    stop_r = rules["daily_stop_pct"] / rules["risk_pct"] if rules["risk_pct"] else 4
    factor, why = 1.0, []
    if conf and conf.get("ready"):
        pct = conf["pct"]
        factor *= 0.35 if pct < 45 else 0.55 if pct < 55 else 0.8 if pct < 65 else 1.0
        why.append(f"paper win record {pct}%")
    else:
        factor *= 0.5
        why.append("paper win record not ready, half size")
    drop = min(0.0, today_r or 0)
    if max_dd_r: drop = min(drop, -abs(max_dd_r))
    used = min(1.0, abs(drop) / stop_r) if stop_r else 0
    if used >= 0.75:
        factor *= 0.35
        why.append("close to the daily stop")
    elif used >= 0.4:
        factor *= 0.6
        why.append("drawdown is using part of the daily stop")
    return {"size": round(max(0.15, min(1.0, factor)), 3), "why": "; ".join(why)}


def touch(quote, side):
    if not quote: return None
    v = quote.get("ask_size" if side == "BUY" else "bid_size")
    return float(v) if isinstance(v, (int, float)) else None


def route(sym, side, feed, bridge):
    """Pick the live quote with the deeper touch. If neither shows size, pick the tighter spread.

    The order still goes to MT5. If the feed is deeper or tighter, skip rather than pretend we can fill there.
    """
    venues = []
    if feed and feed.get("bid") and feed.get("ask"):
        venues.append({"venue": feed.get("source") or "feed", "bid": feed["bid"], "ask": feed["ask"],
                       "depth": touch(feed, side), "spread": feed["ask"] - feed["bid"]})
    bq = ((bridge or {}).get("symbols") or {}).get(sym)
    if bq and bq.get("bid") and bq.get("ask"):
        venues.append({"venue": "mt5", "bid": bq["bid"], "ask": bq["ask"],
                       "depth": touch(bq, side), "spread": bq["ask"] - bq["bid"]})
    if not venues:
        return {"venue": None, "fill": None, "why": "no live quote", "slippage": None, "depth": None, "skip": None}
    known = [v for v in venues if v["depth"] is not None]
    pick = max(known, key=lambda v: v["depth"]) if known else min(venues, key=lambda v: v["spread"])
    mt5 = next((v for v in venues if v["venue"] == "mt5"), None)
    skip = None
    if pick["venue"] != "mt5" and mt5:
        skip = "MT5 book is thinner or wider than the feed; the order cannot leave on the feed"
    elif pick["venue"] != "mt5":
        skip = None
    why = "deeper touch" if known else "tighter spread, touch size not shown"
    if len(venues) == 1: why = "only one live quote"
    return {"venue": pick["venue"], "fill": "mt5" if mt5 else None, "why": why, "slippage": round(pick["spread"], 8),
            "depth": pick["depth"], "spread": pick["spread"], "skip": skip}


def thin(route_):
    if not route_ or route_.get("venue") is None: return "no live quote"
    if route_.get("skip"): return route_["skip"]
    if route_.get("depth") is None: return None
    if route_["depth"] < MIN_TOUCH: return "thin book at the touch"
    return None


def adverse(side, atr, history):
    """Skip when the last quotes moved against the side. Live price path, not a named faster trader."""
    rows = [x for x in (history or []) if x and x[1]]
    if len(rows) < 3 or not atr: return None
    move = rows[-1][1] - rows[-3][1]
    against = move < 0 if side == "BUY" else move > 0
    if against and abs(move) >= ADVERSE_ATR * atr:
        return "price moved against this side on the last quotes"
    return None


def decay(db):
    """Flag a setup whose recent closed paper trades are weaker than the ones before, while the older run was still ahead."""
    out = []
    rows = B.rows(db, "SELECT setup, r, closed FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL ORDER BY closed")
    by = {}
    for r in rows: by.setdefault(r["setup"], []).append(r["r"])
    for setup, rs in by.items():
        if len(rs) < 20: continue
        prior, recent = rs[-20:-10], rs[-10:]
        pa, ra = sum(prior) / len(prior), sum(recent) / len(recent)
        if pa > 0.05 and ra < pa - 0.15:
            out.append({"setup": setup, "prior_avg": round(pa, 3), "recent_avg": round(ra, 3), "n": len(rs),
                        "why": "recent paper results are weaker than the trades before them"})
    return out


def apply(card, market, history, bridge, db, rules, paper, now):
    quote = dict(market.quote or {})
    quote["source"] = getattr(market, "source", None)
    chosen = route(card["sym"], card["side"], quote, bridge)
    card["route"] = chosen
    card["thin"] = thin(chosen)
    atr = (card.get("plan") or {}).get("atr")
    card["adverse"] = adverse(card["side"], atr, history)
    conf = confidence(db, (card.get("plan") or {}).get("tag"), now)
    card["confidence"] = conf
    card["size"] = size_factor(conf, paper.get("today_r"), paper.get("max_dd_r"), rules)
    return card


def snapshot(cards, db):
    return {"decay": decay(db),
            "sizes": [{"s": c["sym"], "side": c["side"], "size": (c.get("size") or {}).get("size"), "why": (c.get("size") or {}).get("why"),
                       "route": c.get("route"), "thin": c.get("thin"), "adverse": c.get("adverse"),
                       "confidence": c.get("confidence")} for c in cards],
            "note": "Size uses the paper win record and drawdown, not the rank score. Depth is the size at the best bid or ask when the feed shows it. Orders still leave through MT5."}
