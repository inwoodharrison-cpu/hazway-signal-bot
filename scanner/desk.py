"""Dashboard features for the scanner: paper win records, risk, audit, styles, and the Jarvis panels.

Win confidence is the share of closed paper trades for that setup that finished above zero.
It is not the 0-100 rank score, and it stays blank until there are enough closed trades.
"""
import json
import re
import time

NEED = 30
KEEP = 4000
SAME = 0.85
STYLES = ("scanner", "lab", "signal-bot")
WHALE_BTC = 50
POLL_AGE = 300          # same window as scanner.service.LIVE_AGE: polled bid/ask older than this is stale
STREAM_AGE = 15         # same freshness as the gold/city stream quotes


def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS scanner_audit(
            id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, actor TEXT, action TEXT, sym TEXT, side TEXT, why TEXT, detail TEXT)""")
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")


def audit(db, actor, action, why, sym="", side="", detail="", now=None):
    with db() as con:
        con.execute("INSERT INTO scanner_audit(t,actor,action,sym,side,why,detail) VALUES(?,?,?,?,?,?,?)",
                    (now or time.time(), str(actor)[:24], str(action)[:40], str(sym)[:16], str(side)[:8], str(why)[:180], str(detail)[:240]))
        con.execute("DELETE FROM scanner_audit WHERE id<=(SELECT MAX(id) FROM scanner_audit)-?", (KEEP,))


def recent(db, limit=80):
    from . import book as B
    return B.rows(db, "SELECT t,actor,action,sym,side,why,detail FROM scanner_audit ORDER BY id DESC LIMIT ?", (int(limit),))


def styles(db):
    from . import book as B
    got = B.rows(db, "SELECT v FROM settings WHERE k='scanner_styles'")
    raw = {}
    if got:
        try: raw = json.loads(got[0]["v"])
        except ValueError: raw = {}
    off = [str(x)[:80] for x in (raw.get("off") or []) if x]
    return {k: raw.get(k, True) is not False for k in STYLES} | {"off": off}


def set_style(db, key, on, now=None):
    cur = styles(db)
    if key in STYLES:
        cur[key] = bool(on)
    elif key:
        off = set(cur["off"])
        if on: off.discard(key)
        else: off.add(key)
        cur["off"] = sorted(off)
    else:
        return False, "Unknown style."
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_styles',?)", (json.dumps({"scanner": cur["scanner"], "lab": cur["lab"], "signal-bot": cur["signal-bot"], "off": cur["off"]}),))
    audit(db, "owner", "style", ("on" if on else "off") + ": " + key, detail="Takes effect on the next scan. No redeploy.", now=now)
    return True, ("On: " if on else "Off: ") + key + ". The next scan will use this."


def confidence(db, setup, now=None):
    from . import book as B
    if not setup:
        return {"pct": None, "n": 0, "wins": 0, "ready": False, "source": "paper", "note": "No setup name, so there is no paper record to score."}
    args = [setup]
    sql = "SELECT r FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND setup=?"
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


def attach(db, cards, now=None):
    cache = {}
    for c in cards:
        setup = (c.get("plan") or {}).get("tag") or c.get("tag") or ""
        if setup not in cache: cache[setup] = confidence(db, setup, now)
        c["confidence"] = cache[setup]
    return cards


def risk_view(rules, paper, paper_open, today_r, mt5=None):
    open_n = len(paper_open or [])
    out = {
        "open": open_n, "open_r": paper.get("open_r"), "exposure_pct": round(open_n * rules["risk_pct"], 2),
        "risk_pct": rules["risk_pct"], "daily_stop_pct": rules["daily_stop_pct"], "max_open": rules["max_open"],
        "today_r": today_r, "max_dd_r": paper.get("max_dd_r"), "equity": paper.get("equity"), "balance": paper.get("balance"),
        "room": max(0, rules["max_open"] - open_n),
        "note": "Exposure counts open paper trades at the planned risk each. Drawdown uses closed results plus the latest open mark. Moves inside a trade are not stored.",
    }
    if mt5:
        base = mt5.get("day_start") or mt5.get("balance") or 0
        day = None if not base else round((mt5.get("equity", 0) - base) / base * 100, 2)
        out["mt5"] = {"equity": mt5.get("equity"), "balance": mt5.get("balance"), "day_pct": day, "positions": len(mt5.get("positions") or []), "live": mt5.get("live"), "demo": mt5.get("demo")}
    return out


def feed_kind(m, now, poll_age=POLL_AGE, stream_age=STREAM_AGE):
    """One market: stream, poll, delayed (Yahoo), stale, or missing. Never invent a stream."""
    q = getattr(m, "quote", None)
    if not q:
        return "missing"
    try:
        age = now - float(q.get("ts") or 0)
    except (TypeError, ValueError):
        return "stale"
    if q.get("streaming") is True:
        return "stream" if -3 <= age <= stream_age else "stale"
    if getattr(m, "source", None) == "yahoo":
        return "delayed"
    if not q.get("tradeable") or age > poll_age or age < -3:
        return "stale"
    return "poll"


def feed_line(f, age=None):
    """One muted strip: stream vs poll counts, Yahoo takeover, stale quotes, last scan age."""
    age = f.get("scan_age_s") if age is None else age
    bits = []
    if f.get("yahoo"):
        bits.append("Yahoo takeover")
    bits.append(f"{int(f.get('stream') or 0)} stream")
    bits.append(f"{int(f.get('poll') or 0)} poll")
    delayed = int(f.get("delayed") or 0)
    if delayed:
        bits.append(f"{delayed} delayed")
    stale = int(f.get("stale") or 0) + int(f.get("missing") or 0)
    if stale:
        bits.append(f"{stale} stale")
    if age is None:
        bits.append("no scan yet")
    elif age > 200:
        bits.append(f"scan {max(1, round(age / 60))} min late")
    elif age >= 90:
        bits.append(f"scan {max(1, round(age / 60))} min ago")
    else:
        bits.append(f"scan {int(age)}s ago")
    return " · ".join(bits)


def feed_status(markets, now, scan_ts=None, mode=None, poll_age=POLL_AGE, stream_age=STREAM_AGE):
    """Count how each scanned market is priced. Scanner quotes are HTTP polls unless a quote is marked streaming."""
    rows = list(markets.values()) if isinstance(markets, dict) else list(markets or [])
    counts = {"stream": 0, "poll": 0, "delayed": 0, "stale": 0, "missing": 0}
    for m in rows:
        k = feed_kind(m, now, poll_age, stream_age)
        counts[k] = counts.get(k, 0) + 1
    yahoo = mode == "yahoo"
    scan_age = None if scan_ts is None else max(0, int(now - scan_ts))
    out = {"yahoo": yahoo, "scan_age_s": scan_age, "poll_age_s": poll_age, "stream_age_s": stream_age,
           "total": len(rows), **counts}
    out["line"] = feed_line(out)
    return out


def correlation_view(symbols, corr):
    pairs = []
    syms = list(dict.fromkeys(symbols))
    for i, a in enumerate(syms):
        for b in syms[i + 1:]:
            r = corr(a, b) if corr else None
            if r is None: continue
            pairs.append({"a": a, "b": b, "corr": round(r, 2), "same": abs(r) >= SAME})
    pairs.sort(key=lambda x: -abs(x["corr"]))
    return {"same_at": SAME, "pairs": pairs[:40], "same": [p for p in pairs if p["same"]][:20]}


def anomalies(db, state, paper_open, rules, now, every=60):
    from . import book as B
    out = []
    scans = B.rows(db, "SELECT ts,bull,bear,n,ms FROM scanner_scans ORDER BY ts DESC LIMIT 90")
    if state and now - state["now"] > max(180, every * 3):
        out.append({"kind": "late", "why": f"Last scan is {int(now - state['now'])} seconds old."})
    if len(scans) >= 12:
        ms = sorted(s["ms"] for s in scans[1:] if s["ms"] is not None)
        mid = ms[len(ms) // 2] if ms else None
        cur = scans[0]["ms"]
        if mid and cur and cur > max(1000, mid * 3):
            out.append({"kind": "slow", "why": f"This scan took {cur:.0f} ms. The usual scan is about {mid:.0f} ms."})
        shares = [s["bull"] / s["n"] for s in scans[1:] if s["n"]]
        if shares and scans[0]["n"]:
            base = sorted(shares)[len(shares) // 2]
            now_share = scans[0]["bull"] / scans[0]["n"]
            if abs(now_share - base) >= 0.28:
                out.append({"kind": "breadth", "why": f"Bull share is {now_share:.0%}. The usual share is {base:.0%}."})
    if len(paper_open or []) > rules["max_open"]:
        out.append({"kind": "exposure", "why": f"{len(paper_open)} paper trades are open. The limit is {rules['max_open']}."})
    return out


def sandbox(lab, proof, need, live):
    rows = []
    for s in (lab or {}).get("strategies") or []:
        p = s.get("paper") or {}
        n = p.get("n") or 0
        proven = bool(s.get("proven") or (proof.get(s.get("name")) or {}).get("proven"))
        rows.append({"id": s.get("id"), "name": s.get("name"), "paper_n": n, "need": need, "proven": proven,
                     "sandbox": not proven, "real_money": bool(live and proven)})
    return {"paper_first": True, "real_money": bool(live), "need": need, "strategies": rows,
            "note": "A new or unproven strategy stays on paper. Real money stays locked until the paper record clears the proof bar."}


def regime(score, path):
    if not score: return {"label": "unknown", "why": "not enough price history"}
    trend = abs((score.get("parts") or {}).get("trend") or 0)
    xs = [x for x in (path or []) if isinstance(x, (int, float))]
    span = (max(xs) - min(xs)) if len(xs) > 4 else 0
    if span >= 2.4: return {"label": "volatile", "why": f"recent path spans {span:.1f} ATR"}
    if trend >= 0.35: return {"label": "trending", "why": f"trend check {trend:.2f}"}
    return {"label": "ranging", "why": f"trend check {trend:.2f}, path span {span:.1f}"}


def mtf_check(side, tf):
    tf = tf or {}
    frames = {}
    for key, name in (("240", "H4"), ("1440", "D1")):
        v = tf.get(key)
        if v is None: frames[name] = None
        else: frames[name] = "with" if (v >= 50 if side == "BUY" else v <= 50) else "against"
    known = [v for v in frames.values() if v]
    agree = bool(known) and all(v == "with" for v in known)
    return {"frames": frames, "agree": agree, "why": "higher timeframes agree" if agree else "higher timeframes do not both agree"}


def scorecard(lab):
    rows = []
    for s in (lab or {}).get("strategies") or []:
        tr, un, p = s.get("train") or {}, s.get("unseen") or {}, s.get("paper") or {}
        rows.append({"id": s.get("id"), "name": s.get("name"), "group": s.get("group"), "status": s.get("status"),
                     "trades": tr.get("n"), "win": s.get("win"), "avg": tr.get("avg"), "unseen_avg": un.get("avg"),
                     "paper_n": p.get("n") or 0, "paper_avg": p.get("avg")})
    rows.sort(key=lambda r: (-(r["avg"] or -999), r["name"] or ""))
    return rows


def whales_from_unconfirmed(payload, floor=WHALE_BTC):
    """Large public BTC outputs from blockchain.info unconfirmed transactions. Addresses only, no identity."""
    out = []
    for tx in (payload or {}).get("txs") or []:
        for o in tx.get("out") or []:
            btc = (o.get("value") or 0) / 1e8
            addr = o.get("addr")
            if addr and btc >= floor:
                out.append({"addr": str(addr)[:64], "btc": round(btc, 2), "hash": str(tx.get("hash") or "")[:16],
                            "why": f"unconfirmed output of {btc:.1f} BTC"})
    out.sort(key=lambda x: -x["btc"])
    return out[:12]


def learn(db, kind, acted, now=None):
    cur = prefs(db)
    row = cur.setdefault(kind or "unknown", {"acted": 0, "skipped": 0})
    row["acted" if acted else "skipped"] += 1
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_alert_prefs',?)", (json.dumps(cur),))
    audit(db, "owner", "learn", ("acted on " if acted else "skipped ") + (kind or "alert"), now=now)


def prefs(db):
    from . import book as B
    got = B.rows(db, "SELECT v FROM settings WHERE k='scanner_alert_prefs'")
    if not got: return {}
    try: return json.loads(got[0]["v"])
    except ValueError: return {}


def memory_get(db):
    from . import book as B
    got = B.rows(db, "SELECT v FROM settings WHERE k='scanner_ask_memory'")
    if not got: return []
    try:
        past = json.loads(got[0]["v"])
        return past if isinstance(past, list) else []
    except ValueError:
        return []


def memory_set(db, past):
    clean = []
    for x in past if isinstance(past, list) else []:
        if isinstance(x, dict) and x.get("role") in ("user", "assistant") and x.get("text"):
            clean.append({"role": x["role"], "text": str(x["text"])[:500]})
    clean = clean[-8:]
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_ask_memory',?)", (json.dumps(clean),))
    return clean


def command(text):
    """Map a short phrase to a desk action. Trade approval is not a command."""
    q = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower())
    q = re.sub(r"\s+", " ", q).strip()
    if re.search(r"\b(pause|stop) (the )?(bot|scanner|trading)\b", q) or q in ("pause", "pause bot"):
        return {"do": "pause", "say": "Pause new trades."}
    if re.search(r"\b(resume|unpause|start) (the )?(bot|scanner)\b", q) or q == "resume":
        return {"do": "resume", "say": "Resume the scanner."}
    if re.search(r"\b(auto off|turn auto off|switch auto off)\b", q):
        return {"do": "auto_off", "say": "Turn auto off."}
    if re.search(r"\b(auto on|turn auto on|switch auto on)\b", q):
        return {"do": "auto_on", "say": "Turn auto on. Gates still apply."}
    if "loser" in q and re.search(r"today|show", q):
        return {"do": "show", "go": "results", "say": "Today's losing paper trades."}
    if re.search(r"\b(show|open) (the )?(risk|exposure|drawdown)\b", q):
        return {"do": "show", "go": "auto", "say": "Risk panel."}
    if re.search(r"\b(show|open) (the )?(audit|decisions|log)\b", q):
        return {"do": "show", "go": "auto", "say": "Decision log."}
    if re.search(r"\b(show|open) (the )?(correlation|same bet)\b", q):
        return {"do": "show", "go": "auto", "say": "Correlation view."}
    if re.search(r"\b(show|open) (the )?markets\b", q):
        return {"do": "show", "go": "markets", "say": "Markets."}
    return None
