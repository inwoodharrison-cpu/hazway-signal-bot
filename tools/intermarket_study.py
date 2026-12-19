"""Does intermarket confirmation help the bot's past trades?  Usage: python3 tools/intermarket_study.py LOG.xlsx DATA_DIR
Reads every trade in the trade log, works out what silver / dollar / platinum / euro / yen were doing at that moment
(closed 5m bars only), and compares results by grade. Research only; no live effect."""
import sys, os, json, datetime as dt, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import openpyxl, intermarket as IM

log, data = sys.argv[1], sys.argv[2]
FILES = {"silver": "silver.json", "dxy": "dxy.json", "platinum": "plat.json", "eurusd": "eurusd.json", "usdjpy": "usdjpy.json"}
series = {k: IM.Series.from_rows(json.load(open(os.path.join(data, f)))) for k, f in FILES.items() if os.path.exists(os.path.join(data, f))}
gold = IM.Series.from_rows(json.load(open(os.path.join(data, "gold.json"))))
use = {k: v for k, v in IM.MARKETS.items() if k in series}
print("markets loaded:", list(series))
rows = list(openpyxl.load_workbook(log, read_only=True)["Trades"].iter_rows(min_row=2, values_only=True))
res = []
for r in rows:
    if not r[0] or r[11] is None: continue
    t = int(dt.datetime.strptime(r[0], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
    reads = IM.read_all(series, t)
    a = IM.evaluate(r[3], reads, IM.direction(gold, t))
    res.append(dict(t=t, strat=r[1], side=r[3], R=float(r[11]), grade=a["grade"], a=a, reads=reads))

def stat(xs):
    n = len(xs); 
    if not n: return "n=0"
    w = sum(1 for x in xs if x["R"] > 0); tot = sum(x["R"] for x in xs)
    return f"n={n:4d}  win {w/n*100:4.1f}%  avgR {tot/n:+.3f}  totalR {tot:+8.1f}"

mid = sorted(x["t"] for x in res)[len(res)//2]
for title, sub in (("ALL TRADES", res), ("FIRST HALF of the year", [x for x in res if x["t"] < mid]), ("SECOND HALF", [x for x in res if x["t"] >= mid])):
    print("\n==", title)
    print(" everything       ", stat(sub))
    for g in ("CONFIRMED", "MIXED", "DIVERGENT"):
        print(f" {g:<16}", stat([x for x in sub if x["grade"] == g]))
print("\n== each market alone (all trades): trade side agrees vs opposes")
for k in series:
    for st in ("agrees", "flat", "against", "unknown"):
        print(f" {k:<9}{st:<8}", stat([x for x in res if x["a"]["status"].get(k) == st]))
print("\n== silver AND dollar both agree / both against")
print(" both agree   ", stat([x for x in res if x["a"]["status"].get("silver") == "agrees" and x["a"]["status"].get("dxy") == "agrees"]))
print(" both against ", stat([x for x in res if x["a"]["status"].get("silver") == "against" and x["a"]["status"].get("dxy") == "against"]))
print("\n== gold/silver divergence flagged:", stat([x for x in res if x["a"]["divergence"]]), "| not flagged:", stat([x for x in res if not x["a"]["divergence"]]))
print("\n== by strategy: CONFIRMED vs not")
by = collections.defaultdict(list)
for x in res: by[x["strat"]].append(x)
for s, xs in sorted(by.items(), key=lambda kv: -len(kv[1]))[:12]:
    c = [x for x in xs if x["grade"] == "CONFIRMED"]; o = [x for x in xs if x["grade"] != "CONFIRMED"]
    print(f" {s[:40]:<40} conf: {stat(c)}\n {'':<40} rest: {stat(o)}")
