"""Live account and open-trade snapshot for the scanner desk. Read only: nothing here places or changes a trade."""
from . import book as B


def pip_size(sym, digits=5, price=None):
    s = str(sym or "").upper()
    if "JPY" in s: return 0.01
    if s.startswith("XAU") or s.startswith("XAG"): return 0.1
    if digits is not None and digits <= 2: return 1.0
    if digits == 3: return 0.01
    if price is not None and price >= 50: return 0.01 if price < 500 else 1.0
    return 0.0001


def r_multiple(side, entry, stop, price):
    try:
        entry, stop, price = float(entry), float(stop), float(price)
    except (TypeError, ValueError):
        return None
    risk = abs(entry - stop)
    if risk <= 0: return None
    signed = (price - entry) if side == "BUY" else (entry - price)
    return signed / risk


def progress(side, entry, stop, target, price, be=None, tp2=None):
    """Place stop, entry, break-even, live price and targets on a 0-100 track from stop to the far target."""
    try:
        entry, stop = float(entry), float(stop)
        target = float(target) if target not in (None, "", 0, 0.0) else None
        price = float(price) if price is not None else entry
    except (TypeError, ValueError):
        return None
    far = tp2 if tp2 not in (None, "", 0, 0.0) else target
    try:
        far = float(far) if far is not None else None
    except (TypeError, ValueError):
        far = None
    buy = side == "BUY"
    if far is None:
        span = abs(entry - stop) or 1.0
        far = entry + span * 2 if buy else entry - span * 2
    lo, hi = (min(stop, far, entry, price), max(stop, far, entry, price))
    if be not in (None, "", 0, 0.0):
        try:
            b = float(be); lo, hi = min(lo, b), max(hi, b)
        except (TypeError, ValueError):
            b = None
    else:
        b = None
    pad = (hi - lo) * 0.04 or abs(entry) * 0.0004 or 0.0001
    lo, hi = lo - pad, hi + pad
    span = hi - lo or 1.0
    pct = lambda v: max(0.0, min(100.0, (float(v) - lo) / span * 100.0))
    marks = {"sl": pct(stop), "entry": pct(entry), "now": pct(price)}
    if target is not None: marks["tp"] = pct(target)
    if far is not None and (target is None or abs(far - target) > 1e-12): marks["tp2"] = pct(far)
    if b is not None: marks["be"] = pct(b)
    fill_a, fill_b = pct(entry), pct(price)
    return {"lo": lo, "hi": hi, "marks": marks, "fill": [min(fill_a, fill_b), max(fill_a, fill_b)],
            "mood": mood(r_multiple(side, entry, stop, price))}


def mood(r, band=0.08):
    if r is None: return "flat"
    if r > band: return "up"
    if r < -band: return "dn"
    return "flat"


def balance_tone(pnl, eps=0.005):
    if pnl is None: return "flat"
    if pnl > eps: return "up"
    if pnl < -eps: return "dn"
    return "flat"


def tick_dir(prev, now, eps=1e-9):
    if prev is None or now is None: return ""
    if now > prev + eps: return "up"
    if now < prev - eps: return "dn"
    return ""


def fmt_duration(seconds):
    s = max(0, int(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h: return f"{h:02d}:{m:02d}:{sec:02d}"
    return f"{m:02d}m {sec:02d}s"


def fmt_r(r):
    if r is None: return "–"
    return f"{r:+.2f}R"


def path_of(market, live=None, n=36):
    bars = (market.bars.get(15) or market.bars.get(60) or []) if market else []
    closes = [float(b[4]) for b in bars[-n:]]
    if live is not None:
        if not closes or abs(closes[-1] - live) > 1e-12: closes.append(float(live))
        else: closes[-1] = float(live)
    return closes[-n:]


def quote_px(sc, sym, side, now, bridge=None):
    m = sc.src.markets.get(sym)
    q = (m.quote or {}) if m else {}
    if q.get("bid") and q.get("ask"):
        return float(q["bid"] if side == "BUY" else q["ask"])
    if q.get("mid"): return float(q["mid"])
    bq = ((bridge or {}).get("symbols") or {}).get(sym) or {}
    if bq.get("bid") and bq.get("ask"):
        return float(bq["bid"] if side == "BUY" else bq["ask"])
    return None


def note_tickets(sc, now):
    seen = getattr(sc, "pos_seen", None)
    if seen is None: sc.pos_seen = seen = {}
    live = set()
    for p in ((sc.bridge or {}).get("positions") or []):
        t = str(p.get("ticket") or "")
        if not t: continue
        live.add(t); seen.setdefault(t, now)
    for t in list(seen):
        if t not in live: seen.pop(t, None)
    return seen


def _tf_name(tf):
    names = {15: "M15", 30: "M30", 60: "H1", 240: "H4", 1440: "D1"}
    if isinstance(tf, dict) and tf:
        try:
            key = max(tf.items(), key=lambda kv: abs(float(kv[1]) - 50))[0]
            return names.get(int(key), "")
        except (TypeError, ValueError):
            return ""
    try:
        return names.get(int(tf or 0), "")
    except (TypeError, ValueError):
        return ""


def snapshot(sc, private, now=None, role=None):
    import time
    now = now or time.time()
    role = role or ("owner" if private else "public")
    private = role == "owner"
    rules = B.rules()
    paper = B.paper_account(sc.S.db, rules["risk_pct"])
    per = paper.get("per_r") or 0
    day = __import__("datetime").datetime.fromtimestamp(now, __import__("zoneinfo").ZoneInfo("Europe/London")).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    today_r = round(sum(t["r"] for t in B.rows(sc.S.db, "SELECT r FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND closed>=?", (day,))), 2)
    score = ((sc.state or {}).get("score") or {})
    trades, held = [], set()
    bridge = sc.live_bridge(now) if hasattr(sc, "live_bridge") else sc.bridge
    mt5_live = bool(private and bridge and now - bridge.get("at", 0) <= B.BRIDGE_FRESH)
    seen = note_tickets(sc, now) if mt5_live else {}

    if mt5_live:
        setups = {}
        for idea in B.ideas(sc.S.db, "ticket IS NOT NULL AND ticket!=''", limit=200):
            setups[idea["id"]] = idea.get("setup")
        for p in bridge.get("positions") or []:
            ticket = str(p.get("ticket") or "")
            side = "BUY" if p.get("side") == "BUY" else "SELL"
            entry, sl, tp = p.get("open"), p.get("sl") or None, p.get("tp") or None
            px = quote_px(sc, p.get("sym"), side, now, bridge)
            r = r_multiple(side, entry, sl, px) if sl else None
            magic = p.get("magic")
            src = "AUTO" if magic == 20270202 else ("MT5 DEMO" if bridge.get("demo") else "MT5")
            comment = str(p.get("comment") or "")
            who = comment[3:] if comment.startswith("HZS") else ""
            setup = setups.get(who) or B.MAGIC.get(magic, "Manual / other")
            m = sc.src.markets.get(p.get("sym"))
            dg = sc.digits(p.get("sym"))
            be = entry if sl and abs(float(sl) - float(entry or 0)) < pip_size(p.get("sym"), dg, entry) * 0.6 else None
            opened = (p.get("opened") or 0) > 1e9 and p.get("opened") or seen.get(ticket) or now
            trades.append({
                "k": "m" + ticket, "kind": "mt5", "src": src, "sym": p.get("sym"), "side": side,
                "setup": setup, "tf": _tf_name((score.get(p.get("sym")) or {}).get("tf")),
                "entry": entry, "sl": sl, "tp": tp, "tp2": None, "be": be, "now": px,
                "r": None if r is None else round(r, 3), "cash": p.get("profit"), "c": bridge.get("currency") or "UNKNOWN",
                "lots": p.get("lots"), "risk": rules["risk_pct"], "opened": opened, "digits": dg,
                "path": path_of(m, px), "bot": B.MAGIC.get(magic, "Manual / other"),
            })
            held.add((p.get("sym"), side))

    for t in B.rows(sc.S.db, "SELECT * FROM scanner_paper WHERE status='OPEN' ORDER BY id DESC LIMIT 40"):
        if mt5_live and (t["sym"], t["side"]) in held: continue
        side = t["side"]
        from .paper_display import projection
        evidence = projection(t,sc.src.markets.get(t["sym"]),now,private)
        px = evidence["now"]
        r = t["live_r"]  # Recorded paper mark only; no alternative quote-derived R.
        m = sc.src.markets.get(t["sym"])
        dg = sc.digits(t["sym"])
        trades.append({
            "k": "p" + str(t["id"]), "kind": "paper", "src": "PAPER", "sym": t["sym"], "side": side,
            "setup": t["setup"], "tf": _tf_name((score.get(t["sym"]) or {}).get("tf")) or "M15",
            "entry": t["entry"], "sl": B.stop_now(t), "tp": None if B.open_ended(t) else B.target_now(t), "tp2": None, "be": None, "now": px,
            "r": None if r is None else round(float(r), 3), "cash": None if r is None else round(float(r) * per, 2),
            "c": "GBP", "lots": None, "risk": rules["risk_pct"], "opened": t["opened"], "digits": dg,
            **evidence, "path": path_of(m, px), "bot": "Paper", "origin": t.get("origin"), "exit_plan": B.exit_plan(t),
        })

    # Never sum GBP paper cash and native-currency MT5 account cash.
    open_cash = sum((p.get("profit") or 0) for p in (bridge.get("positions") or [])) if mt5_live else sum((x.get("cash") or 0) for x in trades)
    open_r = sum((x.get("r") or 0) for x in trades)
    if mt5_live:
        equity, balance = bridge.get("equity"), bridge.get("balance")
        base = bridge.get("day_start") or balance or 0
        pnl = (equity or 0) - base
        account = {"c": bridge.get("currency") or "UNKNOWN", "bal": equity, "balance": balance, "equity": equity,
                   "day": pnl, "open": open_cash, "tag": "MT5 demo" if bridge.get("demo") else "MT5 real",
                   "tone": balance_tone(pnl), "src": "mt5"}
    else:
        float_cash = open_r * per
        pnl = today_r * per + float_cash
        account = {"c": "GBP", "bal": paper.get("equity"), "balance": paper.get("balance"), "equity": paper.get("equity"),
                   "day": pnl, "open": float_cash, "tag": "paper", "tone": balance_tone(pnl), "src": "paper"}
    if not private:
        for trade in trades:
            for field in ("entry", "sl", "tp", "tp2", "be", "now", "path", "exit_plan"):
                trade.pop(field, None)
    from . import gbp_display
    return {"ts": now, "account": account, "trades": trades, "n": len(trades), "prices_private": not private,
            "gbp_fx": gbp_display.rate(sc, bridge.get("currency"), now) if mt5_live else None}
