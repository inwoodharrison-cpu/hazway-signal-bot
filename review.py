"""Weekly review of the paper strategies against their 9-month backtest. Read-only: it suggests, it never changes anything."""
import datetime as dt, json
import paper_lineup as PL
from competition import NICE, SPREAD

# Two-year backtest to 17 Dec 2026 with each strategy's own tested plan, after spread: average R per trade and deepest dip in R.
EXPECTED = {"Donchian": (0.42, 33.2), "London Breakout": (0.20, 10.1), "Hazway SDP": (0.17, 14.0), "VWAP Pullback": (0.36, 17.9), "London ORB": (0.72, 19.1),
            "Liquidity Sweep": (0.44, 8.0)}  # sweep: nine months only, real bot code, after spread
MIN_TRADES = 20


def build(con, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    week = (now - dt.timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    out = {n: {"name": n, "week_trades": 0, "week_R": 0.0, "trades": 0, "R": 0.0, "dip": 0.0, "_eq": 0.0, "_pk": 0.0} for n in NICE.values()}
    losses = []
    q = "SELECT setup, status, received, side, entry, sl, raw, upd_bar, r_out FROM signals WHERE status IN ('TP2','BE','BE0','SL','EOD') ORDER BY COALESCE(upd_bar, 0), id"
    for setup, status, received, side, entry, sl, raw, closed, r_out in con.execute(q):
        key = next((n for n in PL.FOCUS if n in (setup or "")), None)
        if not key: continue
        b = out[NICE[key]]
        dist = abs((entry or 0) - (sl or 0))
        r = PL.r_of(status, setup, r_out) - (SPREAD / dist if dist else 0)
        b["trades"] += 1; b["R"] += r
        b["_eq"] += r; b["_pk"] = max(b["_pk"], b["_eq"]); b["dip"] = max(b["dip"], b["_pk"] - b["_eq"])
        at = dt.datetime.fromisoformat(str(received).replace(" ", "T"))
        if at.tzinfo is None: at = at.replace(tzinfo=dt.timezone.utc)
        if at < week: continue
        b["week_trades"] += 1; b["week_R"] += r
        if status == "SL":
            try: rating = json.loads(raw or "{}").get("rating")
            except (ValueError, AttributeError): rating = None
            mins = round((closed - at.timestamp()) / 60) if closed else None
            losses.append({"name": b["name"], "side": side, "at": at.isoformat(timespec="minutes"), "rating": rating,
                           "minutes": mins if mins is not None and mins >= 0 else None})
    rows = []
    for name, b in out.items():
        avg, worst = EXPECTED[name]
        if b["dip"] > worst:
            verdict = ("flag", f"Losing run of {b['dip']:.1f}R is worse than anything in the backtest ({worst:g}R). Worth looking at.")
        elif b["trades"] < MIN_TRADES:
            verdict = ("wait", f"{b['trades']} of {MIN_TRADES} trades needed before judging it. Leave it alone.")
        elif b["R"] / b["trades"] < 0:
            verdict = ("flag", f"Losing money over {b['trades']} trades. The backtest made {avg:+.2f}R a trade.")
        else:
            verdict = ("ok", f"Averaging {b['R'] / b['trades']:+.2f}R a trade. Backtest was {avg:+.2f}R.")
        rows.append({"name": name, "week_trades": b["week_trades"], "week_R": round(b["week_R"], 1), "trades": b["trades"],
                     "R": round(b["R"], 1), "state": verdict[0], "verdict": verdict[1]})
    return {"week_from": week.date().isoformat(), "rows": rows, "losses": losses}
