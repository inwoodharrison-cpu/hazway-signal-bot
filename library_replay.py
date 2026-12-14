"""Offline research only. Input is historical closed XAUUSD minute OHLC."""
import json
import sys
from collections import defaultdict
from strong_policy import closed_minutes, complete_fives
from library_research import detect
from desk_forward import paper_result, metrics, HORIZON

def replay(minutes, start, end, outcome_end=None):
    outcome_end = end if outcome_end is None else outcome_end
    rows=closed_minutes(minutes,outcome_end)
    fives=complete_fives(rows)
    groups=defaultdict(list)
    seen=set()
    errors={}
    j=0
    checks=0
    for i,b in enumerate(rows):
        t=b["time"]+60
        while j<len(fives) and fives[j]["time"]+300<=t:
            j+=1
        if t<start or t>=end or j<40:
            continue
        checks+=1
        found, failures=detect(fives[max(0,j-1000):j],rows[max(0,i-4999):i+1],t,{},set(),{})
        for name in failures:
            errors[name]=errors.get(name,0)+1
        for sig,_ in found:
            key=(sig["strat"],sig["time"],sig["side"])
            if key in seen:
                continue
            seen.add(key)
            future=rows[i+1:i+1442]
            result=paper_result(sig,sig,future,t,min(outcome_end,t+HORIZON+120))
            groups[sig["strat"]].append(result or {"status":"pending"})
    import strategies as sg
    return {"scope":"Independent overlapping paper candidates; not portfolio returns or live approvals",
            "checkpoints":checks,"errors":errors,"start":start,"end":end,
            "strategies":{name:{"candidates":len(groups[name]),**metrics(groups[name]),
                "tp2_rate":sum(r["status"]=="TP2" for r in groups[name])/sum("R" in r for r in groups[name]) if any("R" in r for r in groups[name]) else None}
                for name in sorted(sg.LINEUP)}}

if __name__=="__main__":
    with open(sys.argv[1]) as f:
        candles=json.load(f)
    print(json.dumps(replay(candles,int(sys.argv[2]),int(sys.argv[3])),indent=2))
