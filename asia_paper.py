"""Isolated prospective Asia research. Never publishes signals or changes live settings."""
import asyncio
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from strong_policy import closed_minutes, complete_fives, confirmed_at
from desk_forward import paper_result, metrics

VERSION = "asia-paper-v1"

def in_window(t):
    return datetime.fromtimestamp(t, ZoneInfo("Europe/London")).hour < 7

def detect(rows, checkpoint, lineup, signal_fn, budget=8):
    """Only candidates confirmed at this checkpoint; no incomplete HTF candles."""
    fives = complete_fives(rows)
    minutes = {b["time"] for b in rows}
    hits, checked, errors = [], [], {}
    eligible = [(n, tf) for n, (_, _, tf) in sorted(lineup.items())
                if checkpoint % (tf * 60) == 0]
    start = time.monotonic()
    for name, tf in eligible:
        if time.monotonic() - start >= budget:
            break
        if not all(t in minutes for t in range(checkpoint-tf*60, checkpoint, 60)):
            errors[name] = "incomplete confirmation candle"
            continue
        try:
            candidates = signal_fn(name, fives[-1000:], "market", rows[-5000:])
            checked.append(name)
            for raw in candidates:
                sig = {**raw, "tf": str(tf), "strat": name}
                if confirmed_at(sig) == checkpoint:
                    hits.append(sig)
        except Exception as exc:
            errors[name] = type(exc).__name__
    return hits, checked, errors, len(eligible)

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS asia_paper_cases(
        id TEXT PRIMARY KEY, observed REAL NOT NULL, signal TEXT NOT NULL, result TEXT)""")

def save(S, rows, hits, observed):
    with S.db() as con:
        schema(con)
        con.execute("DELETE FROM asia_paper_cases WHERE observed<?", (observed-35*86400,))
        for cid, at, raw in con.execute("SELECT id,observed,signal FROM asia_paper_cases WHERE result IS NULL AND observed>=?", (observed-3*86400,)).fetchall():
            sig = json.loads(raw)
            result = paper_result(sig, sig, rows, at, observed)
            if result is not None:
                con.execute("UPDATE asia_paper_cases SET result=? WHERE id=? AND result IS NULL", (json.dumps(result), cid))
        count = 0
        for sig in hits:
            key = json.dumps([VERSION,sig["strat"],sig["side"],sig["time"]], separators=(",",":"))
            count += con.execute("INSERT OR IGNORE INTO asia_paper_cases VALUES(?,?,?,NULL)", (key, observed, json.dumps(sig, allow_nan=False, default=str))).rowcount
        # Aggregate results only: no licensed raw quote or candle data in logs.
        day = datetime.fromtimestamp(observed, ZoneInfo("Europe/London")).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        groups = {}
        for raw, result in con.execute("SELECT signal,result FROM asia_paper_cases WHERE observed>=?", (day,)):
            name = json.loads(raw)["strat"]
            groups.setdefault(name, []).append(json.loads(result) if result else {"status":"pending"})
        return count, {name: metrics(rs) for name, rs in groups.items()}

async def loop(S):
    import strategies as SG
    last = None
    while True:
        try:
            now = time.time()
            spot = S._spot_snapshot()
            if S.agents.market_status()[0] and spot and spot.get("provider") == "oanda":
                q = S.shared_quote()
                if q.get("provider") == "oanda" and q.get("streaming") and q.get("age_s", 999) <= 15:
                    rows = closed_minutes(spot["c1"], now)
                    checkpoint = rows[-1]["time"]+60 if rows else 0
                    if checkpoint != last and 0 <= now-checkpoint <= 75:
                        last = checkpoint
                        lineup = dict(SG.LINEUP)
                        if in_window(checkpoint-1):
                            hits, checked, errors, due = await asyncio.to_thread(detect, rows, checkpoint, lineup, SG.signals)
                        else:
                            hits, checked, errors, due = [], [], {}, 0
                        observed = time.time()
                        if observed-checkpoint > 75 or not in_window(observed):
                            hits = []
                        count, groups = await asyncio.to_thread(save, S, rows, hits, observed)
                        if in_window(checkpoint-1):
                            print("HAZWAY_ASIA_PAPER", json.dumps({"version":VERSION,"provider":"oanda","checkpoint":checkpoint,"registered":len(lineup),"due":due,"checked":checked,"errors":errors,"partial":len(checked)!=due,"saved":count,"metrics":groups},default=str), flush=True)
        except Exception as exc:
            print("HAZWAY_ASIA_PAPER_ERROR",type(exc).__name__,flush=True)
        await asyncio.sleep(5)
