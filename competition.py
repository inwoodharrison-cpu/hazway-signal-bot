"""Live league table for the paper strategies. Display only: it never changes which trades are taken."""
import paper_lineup as PL

R_OF = {"TP2": 2.5, "BE": 1.0, "BE0": 0.0, "SL": -1.0}
SPREAD = 0.25
NICE = dict(zip(PL.FOCUS, ["Donchian", "London Breakout", "Hazway SDP", "VWAP Pullback", "London ORB", "Liquidity Sweep"]))
MEDALS = ["\U0001F947", "\U0001F948", "\U0001F949"]


def standings(con):
    board = {n: {"name": NICE[n], "trades": 0, "wins": 0, "losses": 0, "open": 0, "R": 0.0, "best": None} for n in PL.FOCUS}
    for setup, status, received, side, entry, sl in con.execute("SELECT setup, status, received, side, entry, sl FROM signals"):
        key = next((n for n in PL.FOCUS if n in (setup or "")), None)
        if not key:
            continue
        b = board[key]
        if status in ("OPEN", "TP1"):
            b["open"] += 1
        if status not in R_OF:
            continue
        dist = abs((entry or 0) - (sl or 0))
        r = PL.r_of(status, setup) - (SPREAD / dist if dist else 0)
        b["trades"] += 1; b["R"] += r
        b["wins" if r > 0 else "losses"] += 1
        if r > 0 and (b["best"] is None or r > b["best"]["R"]):
            b["best"] = {"R": round(r, 2), "side": side, "entry": entry, "received": received}
    rows = sorted(board.values(), key=lambda b: (-b["R"], -b["wins"], b["losses"]))
    scores = [(round(b["R"], 2), b["wins"], b["losses"]) for b in rows]
    for b, s in zip(rows, scores):
        b["rank"] = scores.index(s) + 1
        b["joint"] = scores.count(s) > 1
        b["R"] = s[0]
    return rows


def line(con, sig):
    name = NICE.get(sig.get("strat")) or next((v for k, v in NICE.items() if k in (sig.get("setup") or "")), None)
    b = next((x for x in standings(con) if x["name"] == name), None)
    if not b:
        return ""
    if not any(x["trades"] for x in standings(con)):
        return f"\n🏁 {name} · all level, season just started"
    place = ["1st", "2nd", "3rd"][b["rank"] - 1]
    return f"\n{MEDALS[b['rank'] - 1]} {name} is {'joint ' if b['joint'] else ''}{place} · {b['wins']}W {b['losses']}L · {b['R']:+.1f}R"
