"""Execution checks: gaps, volatility stops, order-flow timing, correlated heat.

Orders still leave through MT5. A feed-versus-MT5 gap is flagged, not filled as a two-venue arb.
"""
from . import engine as E

HEAT_CAP = 1.25          # percent of the account across this trade and correlated open risk
FLOW_AGAINST = 0.25


def rescale(plan, bars):
    """Widen or tighten a scanner stop with recent hourly range, inside the existing ATR stop limits."""
    rows = (bars or {}).get(60) or []
    base = plan.get("atr")
    if len(rows) < 20 or not base: return {"changed": False, "why": "not enough bars"}
    short = E.atr(rows[-40:])
    if not short: return {"changed": False, "why": "no recent range"}
    ratio = max(0.75, min(1.5, short / base))
    if abs(ratio - 1) < 0.08: return {"changed": False, "ratio": round(ratio, 3), "why": "recent range is close to the plan"}
    side = 1 if plan["side"] == "BUY" else -1
    dist = abs(plan["entry"] - plan["stop"]) * ratio
    dist = max(E.MIN_STOP_ATR * base, min(E.MAX_STOP_ATR * base, dist))
    plan["stop"] = plan["entry"] - side * dist
    plan["target"] = plan["entry"] + side * dist * plan["rr"]
    plan["vol_ratio"] = round(ratio, 3)
    return {"changed": True, "ratio": round(ratio, 3), "why": "stop and target scaled to the recent hourly range"}


def flow(bars, quote, side):
    """Buy-sell pressure from signed candle volume, plus touch-size imbalance when the feed shows size."""
    rows = ((bars or {}).get(60) or [])[-8:]
    signed = vol = 0.0
    for r in rows:
        if len(r) < 6: continue
        v = float(r[5] or 0)
        signed += v if r[4] >= r[1] else -v
        vol += v
    tape = (signed / vol) if vol else None
    touch_imb = None
    if quote and isinstance(quote.get("bid_size"), (int, float)) and isinstance(quote.get("ask_size"), (int, float)):
        tot = quote["bid_size"] + quote["ask_size"]
        if tot: touch_imb = (quote["bid_size"] - quote["ask_size"]) / tot
    score = tape if tape is not None else touch_imb
    against = score is not None and ((side == "BUY" and score < -FLOW_AGAINST) or (side == "SELL" and score > FLOW_AGAINST))
    return {"tape": None if tape is None else round(tape, 3), "touch": None if touch_imb is None else round(touch_imb, 3),
            "against": against, "why": "signed volume on the last hourly candles" if tape is not None else "no volume on this feed"}


def gaps(markets, bridge):
    """Price gaps between the scanner feed and the MT5 quote for the same market. Not a second exchange fill."""
    out = []
    symbols = (bridge or {}).get("symbols") or {}
    for sym, m in (markets or {}).items():
        q, b = getattr(m, "quote", None), symbols.get(sym)
        if not q or not b or not b.get("bid") or not b.get("ask") or not q.get("bid") or not q.get("ask"): continue
        feed_mid = q.get("mid") or (q["bid"] + q["ask"]) / 2
        mt5_mid = (b["bid"] + b["ask"]) / 2
        gap = mt5_mid - feed_mid
        spread = max(q["ask"] - q["bid"], b["ask"] - b["bid"])
        if spread and abs(gap) > spread:
            out.append({"s": sym, "feed": getattr(m, "source", "feed"), "gap": round(gap, 8), "spread": round(spread, 8),
                        "why": "feed mid and MT5 mid differ by more than the spread"})
    return out


def heat_peers(ctx):
    """Open risk counted once. An MT5 position, its sent/filled idea, and a matching paper row are the same trade.

    Paper-only trades that never went to MT5 stay out of the real MT5 correlation heat budget.
    """
    peers, seen = [], set()
    bridge = ctx.get("bridge")
    for p in (bridge or {}).get("positions") or []:
        sym, side = p.get("sym"), p.get("side")
        if not sym: continue
        key = (sym, side)
        if key in seen: continue
        seen.add(key); peers.append(key)
    for i in ctx.get("active") or []:
        if i.get("state") == "WAITING": continue
        sym, side = i.get("sym"), i.get("side")
        if not sym: continue
        key = (sym, side)
        if key in seen: continue
        seen.add(key); peers.append(key)
    if not bridge:
        for t in ctx.get("paper_open") or []:
            sym, side = t.get("sym") or t.get("s"), t.get("side")
            if not sym: continue
            key = (sym, side)
            if key in seen: continue
            seen.add(key); peers.append(key)
    return peers


def heat(card, ctx):
    """Sum this trade's risk with open risk in correlated markets on the same side."""
    rules = ctx["rules"]
    unit = rules["risk_pct"] * ((card.get("size") or {}).get("size") or card.get("plan", {}).get("size") or 1)
    total, corr = unit, ctx.get("corr")
    for sym, side in heat_peers(ctx):
        if not sym or sym == card.get("sym"): continue
        r = corr(sym, card["sym"]) if corr else None
        if r is None: continue
        same = r * (1 if side == card.get("side") else -1)
        if same >= 0.6: total += unit * same
    card["heat"] = round(total, 3)
    if total > HEAT_CAP:
        card["heat_block"] = f"portfolio heat {total:.2f}% is over {HEAT_CAP}%"
        return card["heat_block"]
    card["heat_block"] = None
    return None


def apply(card, market):
    if card.get("origin") == "scanner": card["vol"] = rescale(card["plan"], getattr(market, "bars", None))
    card["flow"] = flow(getattr(market, "bars", None), getattr(market, "quote", None), card["side"])
    if card["flow"]["against"]: card["flow_block"] = "order flow is against this side"
    return card


def snapshot(cards, markets, bridge):
    return {"gaps": gaps(markets, bridge),
            "heat_cap": HEAT_CAP,
            "gap_note": "A gap is the scanner feed against the MT5 quote for the same market. The bot does not place a two-venue arbitrage order.",
            "cards": [{"s": c["sym"], "side": c["side"], "vol": c.get("vol"), "flow": c.get("flow"),
                       "heat": c.get("heat"), "heat_block": c.get("heat_block")} for c in cards]}
