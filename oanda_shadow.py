"""Read-only OANDA sampled quote comparison, never a publication input.

Coverage means observed samples span the minute, with no >5 second quote
gap, including the boundary witnesses. OANDA pricing samples are not every
tick and midpoint OHLC from samples is not assured to equal native MID bars.
"""
from collections import deque
from threading import RLock
import math

MAX_GAP=5.0
LIMIT=180

class SampleShadow:
    def __init__(self):
        self.lock=RLock()
        self.current=None
        self.previous=None
        self.closed=deque(maxlen=LIMIT)
        self.compared=deque(maxlen=LIMIT)
        self.counts={"covered":0,"incomplete":0,"native_compared":0,"native_equal":0}

    def reset(self):
        with self.lock:
            self.current=self.previous=None
            self.closed.clear()

    def ingest(self,t,p):
        with self.lock:
            if not all(math.isfinite(x) for x in (t,p)) or p<=0 or (self.previous is not None and t<=self.previous):
                return
            m=int(t)//60*60
            b=self.current
            if b and m>b["time"]:
                covered=(m==b["time"]+60 and b["start_ok"] and t-b["last"]<=MAX_GAP
                         and b["max_gap"]<=MAX_GAP and b["n"]>=2)
                self.counts["covered" if covered else "incomplete"]+=1
                if covered:
                    self.closed.append({k:b[k] for k in ("time","open","high","low","close","n")})
                b=None
            if not b:
                b={"time":m,"open":p,"high":p,"low":p,"close":p,"n":1,
                   "start_ok":self.previous is not None and self.previous<m and t-self.previous<=MAX_GAP,
                   "last":t,"max_gap":0}
            else:
                b.update(high=max(p,b["high"]),low=min(p,b["low"]),close=p,n=b["n"]+1,
                         max_gap=max(b["max_gap"],t-b["last"]),last=t)
            self.current=b
            self.previous=t

    def bar(self,t):
        with self.lock:
            return next((dict(b) for b in reversed(self.closed) if b["time"]==t),None)

    def compare(self,rows,now):
        """Existing native history only; dedup by time while retained."""
        with self.lock:
            native={b["time"]:b for b in rows if b.get("complete") is True and b["time"]+60<=now}
            done={b["time"] for b in self.compared}
            for sample in self.closed:
                t=sample["time"]
                if t in done or t not in native:
                    continue
                n=native[t]
                diffs=[abs(sample[k]-n[k]) for k in ("open","high","low","close")]
                same=all(x<=.00001 for x in diffs)
                self.compared.append({"time":t,"sample_count":sample["n"],"equal":same,"max_abs_difference":max(diffs)})
                self.counts["native_compared"]+=1
                self.counts["native_equal"]+=same

    def report(self):
        with self.lock:
            return {"version":"oanda-sampled-shadow-v1","scope":"Observed sampled quotes only; native complete REST remains authoritative. Not full tick coverage or signal publication.",
                    "max_observed_gap_s":MAX_GAP,"retention_minutes":LIMIT,
                    **self.counts,"retained_comparisons":len(self.compared),
                    "last_comparison":dict(self.compared[-1]) if self.compared else None}

def compare_detected(native, sampled):
    """Compare keyed candidates only; never create or publish a trade."""
    common=native.keys() & sampled.keys()
    same=sum(all(abs(float(native[k][v])-float(sampled[k][v]))<=.01
                 for v in ("entry","sl","tp1","tp2")) for k in common)
    return {"native":len(native),"sampled":len(sampled),"same":same,
            "different_levels":len(common)-same,
            "native_only":len(native.keys()-sampled.keys()),
            "sampled_only":len(sampled.keys()-native.keys())}


def persist_pair(con,minute,observed,result):
    """Retain aggregate comparison receipts only. No sampled price coordinates."""
    import json
    con.execute("""CREATE TABLE IF NOT EXISTS oanda_shadow_pairs(
        minute INTEGER PRIMARY KEY,observed REAL NOT NULL,receipt TEXT NOT NULL)""")
    con.execute("INSERT OR IGNORE INTO oanda_shadow_pairs VALUES(?,?,?)",
                (int(minute),float(observed),json.dumps(result,allow_nan=False)))
    con.execute("DELETE FROM oanda_shadow_pairs WHERE minute<?",(observed-7*86400,))

def pair_summary(con,now):
    import json
    from collections import Counter
    base={"version":"oanda-pair-receipts-v1","scope":"Seven days of distinct covered sample-versus-native minute receipts, not every market tick or complete portfolio proof.","state":"not_initialized","minutes":0,"native_equal":0,"active":{},"research":{}}
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='oanda_shadow_pairs'").fetchone():return base
    active=Counter();research=Counter();base["state"]="recorded"
    for raw, in con.execute("SELECT receipt FROM oanda_shadow_pairs WHERE minute>=? AND minute<=?",(now-7*86400,now)):
        try:
            r=json.loads(raw);base["minutes"]+=1;base["native_equal"]+=r.get("native_equal") is True
            for key,c in (("active",active),("research",research)):
                x=r.get(key) or {}
                for k in ("checked","native","sampled","same","different_levels","native_only","sampled_only"):
                    if type(x.get(k)) is int and x[k]>=0:c[k]+=x[k]
        except (TypeError,ValueError,AttributeError):continue
    return {**base,"active":dict(active),"research":dict(research)}
