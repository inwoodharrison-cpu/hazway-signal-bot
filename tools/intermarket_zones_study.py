"""Location study: are gold trades better when the OTHER markets are at their own supply/demand zones too?
Usage: python3 tools/intermarket_zones_study.py LOG.xlsx DATA_DIR
For each past trade, find whether gold, silver, the dollar, platinum and USD/JPY were sitting in a supply or demand
zone (smc.supply_demand on the last ~7 days of closed 5m bars) at entry, then compare results.
A BUY wants: gold at demand, dollar at supply (they move opposite), silver/platinum at demand (they move together),
USD/JPY at supply (opposite). A SELL is the mirror. Research only."""
import sys, os, json, bisect, datetime as dt, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import openpyxl, smc
from multiprocessing import Pool

log, data = sys.argv[1], sys.argv[2]
FILES = {"gold": "gold.json", "silver": "silver.json", "dxy": "dxy.json", "platinum": "plat.json", "usdjpy": "usdjpy.json"}
REL = {"gold": 1, "silver": 1, "platinum": 1, "dxy": -1, "usdjpy": -1}
RAW = {k: sorted(json.load(open(os.path.join(data, f)))) for k, f in FILES.items()}
TS = {k: [r[0] for r in v] for k, v in RAW.items()}
BARS = 2016            # one week of 5m bars
NEAR = float(os.environ.get("NEAR", "0.25"))      # how close to a zone counts as "at" it, in typical hours
LEVELS = os.environ.get("LEVELS", "0") == "1"     # also count previous-day/week and 20-day highs/lows as supply/demand

def zone_state(k, t):
    i = bisect.bisect_right(TS[k], t - 300)
    if i < 600 or t - (TS[k][i - 1] + 300) > 900: return None
    c5 = [dict(time=r[0], open=r[1], high=r[2], low=r[3], close=r[4]) for r in RAW[k][max(0, i - BARS):i]]
    px = c5[-1]["close"]
    h = {}
    for b in c5[-14 * 12:]:
        h.setdefault(b["time"] // 3600, [b["high"], b["low"]]); h[b["time"] // 3600][0] = max(h[b["time"] // 3600][0], b["high"]); h[b["time"] // 3600][1] = min(h[b["time"] // 3600][1], b["low"])
    a = sum(x[0] - x[1] for x in h.values()) / max(1, len(h))
    if a <= 0: return None
    for z in smc.supply_demand(c5):
        near = NEAR * a
        if z["type"] == "demand" and z["bottom"] - near <= px <= z["top"] + near: return "demand"
        if z["type"] == "supply" and z["bottom"] - near <= px <= z["top"] + near: return "supply"
    if LEVELS:
        big = RAW[k][max(0, i - 7500):i]; days = {}
        for r in big:
            d = days.setdefault(r[0] // 86400, [r[2], r[3]]); d[0] = max(d[0], r[2]); d[1] = min(d[1], r[3])
        ks = sorted(days)
        if len(ks) >= 8:
            cur, prev = ks[-1], ks[-2]; da = sum(days[x][0] - days[x][1] for x in ks[-15:-1]) / len(ks[-15:-1]); tol = 0.3 * da
            hi = [days[prev][0], max(days[x][0] for x in ks[-21:-1])]; lo = [days[prev][1], min(days[x][1] for x in ks[-21:-1])]
            if any(abs(px - h) <= tol for h in hi): return "supply"
            if any(abs(px - l) <= tol for l in lo): return "demand"
    return "none"

def work(r):
    t = r[0]
    return t, {k: zone_state(k, t) for k in FILES}

if __name__ == "__main__":
    rows = [r for r in openpyxl.load_workbook(log, read_only=True)["Trades"].iter_rows(min_row=2, values_only=True) if r[0] and r[11] is not None]
    items = [(int(dt.datetime.strptime(r[0], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp()), r[3], float(r[11]), r[1]) for r in rows]
    import re
    if os.environ.get('STRAT'): items = [x for x in items if re.search(os.environ['STRAT'], x[3], re.I)]
    with Pool(2) as p: states = dict(p.map(work, [(t,) for t, *_ in items], chunksize=40))
    mid = sorted(t for t, *_ in items)[len(items) // 2]
    res = []
    for t, side, R, strat in items:
        s = 1 if side == "BUY" else -1
        st = states[t]; match = {}
        for k, v in st.items():
            if v in (None, "none"): match[k] = None
            else:
                # +1 = this market's zone supports the trade, -1 = it argues against it
                want = (1 if v == "demand" else -1) * REL[k]
                match[k] = 1 if want == s else -1
        res.append(dict(t=t, R=R, strat=strat, m=match))
    def stat(xs):
        n = len(xs)
        if not n: return "n=0"
        w = sum(1 for x in xs if x["R"] > 0); tot = sum(x["R"] for x in xs)
        return f"n={n:4d} win {w/n*100:4.1f}% avgR {tot/n:+.3f} totalR {tot:+7.1f}"
    others = ("silver", "dxy", "platinum", "usdjpy")
    def sup(x): return sum(1 for k in others if x["m"][k] == 1)
    def con(x): return sum(1 for k in others if x["m"][k] == -1)
    groups = {
        "everything": lambda x: True,
        "gold at its OWN matching zone": lambda x: x["m"]["gold"] == 1,
        "gold zone + DXY zone supports": lambda x: x["m"]["gold"] == 1 and x["m"]["dxy"] == 1,
        "gold zone + silver zone supports": lambda x: x["m"]["gold"] == 1 and x["m"]["silver"] == 1,
        "gold zone + any other supports, none against": lambda x: x["m"]["gold"] == 1 and sup(x) >= 1 and con(x) == 0,
        "gold zone + 2+ others support": lambda x: x["m"]["gold"] == 1 and sup(x) >= 2,
        "gold zone, no other market zone": lambda x: x["m"]["gold"] == 1 and sup(x) == 0 and con(x) == 0,
        "gold zone but another zone is AGAINST": lambda x: x["m"]["gold"] == 1 and con(x) >= 1,
        "gold NOT at zone, DXY zone supports": lambda x: x["m"]["gold"] != 1 and x["m"]["dxy"] == 1,
        "any 2+ other zones support (gold anywhere)": lambda x: sup(x) >= 2,
        "DXY zone supports (alone, any gold)": lambda x: x["m"]["dxy"] == 1,
        "DXY zone AGAINST": lambda x: x["m"]["dxy"] == -1,
        "silver zone supports": lambda x: x["m"]["silver"] == 1,
        "silver zone AGAINST": lambda x: x["m"]["silver"] == -1,
    }
    for name, f in groups.items():
        print(f"{name:<46}", stat([x for x in res if f(x)]), "|| H1", stat([x for x in res if f(x) and x["t"] < mid]).split("totalR")[0], "|| H2", stat([x for x in res if f(x) and x["t"] >= mid]).split("totalR")[0])
