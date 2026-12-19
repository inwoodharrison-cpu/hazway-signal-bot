"""Trade log: every call the armed extra strategies would have made over the last year, with its outcome.
Usage: trade_log.py gold.json silver.json dxy.json out.xlsx
Prices are real gold prices (the scan rebases gold monthly so pips compare; this maps them back). Same plan and
spread as the scan: half off at TP1 (2R), stop to entry, rest to TP2 (3R), 2.5 pips spread per trade."""
import sys, json, datetime as dt, collections
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import strategies as SG, proven_scan as P
from agents import BE50
_C = None
def _init(c):
    global _C; _C = c
def detail(name):
    out = []
    sigs = SG.signals(name, _C); idx = {x["time"]: i for i, x in enumerate(_C)}
    for s in sigs:
        if s["time"] not in idx: continue
        i0 = idx[s["time"]]; buy = s["side"] == "BUY"; e, sl = s["entry"], s["sl"]; risk = abs(e - sl)
        stop, half, pnl, size, res, tx = sl, False, 0.0, 1.0, None, None
        for x in _C[i0 + 1:i0 + 289]:
            if (x["low"] <= stop) if buy else (x["high"] >= stop):
                pnl += size * ((stop - e) if buy else (e - stop)); res = "Stopped at entry after TP1" if half else "Stop loss"; tx = x["time"]; break
            if not half and ((x["high"] >= s["tp1"]) if buy else (x["low"] <= s["tp1"])):
                pnl += 0.5 * size * abs(s["tp1"] - e); size *= 0.5; half = True; stop = e
            if half and ((x["high"] >= s["tp2"]) if buy else (x["low"] <= s["tp2"])):
                pnl += size * abs(s["tp2"] - e); res = "TP2 hit"; tx = x["time"]; break
        if res is None:
            last = _C[min(i0 + 288, len(_C) - 1)]; tx = last["time"]; res = "Timed out (24h)" + (" after TP1" if half else "")
            pnl += size * ((last["close"] - e) if buy else (e - last["close"]))
        out.append((name, s, res, tx, round((pnl - 0.25) / risk, 2)))
    return name, out
if __name__ == "__main__":
    g = json.load(open(sys.argv[1])); month = collections.defaultdict(list)
    for r in g: month[r[0] // (30 * 86400)].append(r[4])
    k = {m: P.LEVEL / (sum(v) / len(v)) for m, v in month.items()}
    c = P.load(*sys.argv[1:4]); SG.register_tuned([("donchian", (50,), 15)])
    S = json.load(open(__file__.rsplit("/tools/", 1)[0] + "/proven.json"))["strategies"]
    arm = {n: v["armed_sessions"] for n, v in S.items() if v.get("proven") and v.get("armed_sessions") and n in SG.LINEUP}
    with Pool(2, initializer=_init, initargs=(c,)) as p: res = dict(p.map(detail, list(arm), chunksize=1))
    rows = []
    for n, lst in res.items():
        for nm, s, r, tx, R in lst:
            ses = SG.session_of(s["time"])
            if ses not in arm[n]: continue                      # only the sessions the bot arms it in
            f = 1 / k[s["time"] // (30 * 86400)]; rp = lambda v: round(v * f, 2)
            fmt = lambda t: dt.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d %H:%M")
            rows.append([fmt(s["time"]), n, ses, s["side"], rp(s["entry"]), rp(s["sl"]), rp(s["tp1"]), rp(s["tp2"]),
                         s["risk_pips"], r, fmt(tx), R])
    rows.sort(key=lambda r: r[0])
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = "Trades"
    head = ["Time (UTC)", "Strategy", "Session", "Side", "Entry", "Stop loss", "TP1 (2R)", "TP2 (3R)", "Stop (pips)", "Outcome", "Closed (UTC)", "R (after spread)"]
    ws.append(head)
    for c_ in ws[1]: c_.font = Font(bold=True, color="FFFFFF"); c_.fill = PatternFill("solid", fgColor="333333")
    for r in rows: ws.append(r)
    for col, w in zip("ABCDEFGHIJKL", (17, 44, 10, 7, 10, 10, 10, 10, 10, 26, 17, 15)): ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    sm = wb.create_sheet("By strategy"); sm.append(["Strategy", "Sessions armed", "Trades", "Win rate", "Total R", "Avg R"])
    for c_ in sm[1]: c_.font = Font(bold=True)
    by = collections.defaultdict(list)
    for r in rows: by[r[1]].append(r[-1])
    for n, v in sorted(by.items(), key=lambda kv: -sum(kv[1])):
        sm.append([n, ", ".join(arm[n]), len(v), round(sum(1 for x in v if x > 0) / len(v), 2), round(sum(v), 1), round(sum(v) / len(v), 3)])
    tot = [r[-1] for r in rows]; sm.append([]); sm.append(["ALL", "", len(tot), round(sum(1 for x in tot if x > 0) / len(tot), 2), round(sum(tot), 1), round(sum(tot) / len(tot), 3)])
    for col, w in zip("ABCDEF", (46, 40, 8, 10, 10, 10)): sm.column_dimensions[col].width = w
    wb.save(sys.argv[4]); print(len(rows), "trades", round(sum(tot), 1), "R")
