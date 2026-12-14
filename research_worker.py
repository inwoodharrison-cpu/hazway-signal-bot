"""Offline worker: run with dataset path and persistent output directory."""
import hashlib
import json
import os
import sys
from pathlib import Path
from library_replay import replay

def save(path, obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,indent=2))
    os.replace(tmp,path)

def run(source, destination):
    source=Path(source)
    raw=source.read_bytes()
    candles=json.loads(raw)
    times=[b["time"] for b in candles]
    if not times or times!=sorted(set(times)):
        raise ValueError("Dataset must be sorted and unique")
    if any(not b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"] for b in candles):
        raise ValueError("Invalid OHLC")
    out=Path(destination)/("v2-"+hashlib.sha256(raw).hexdigest())
    out.mkdir(parents=True,exist_ok=True)
    split=times[int(len(times)*.7)]
    start=times[min(5000,len(times)-1)]
    for day in range(start,split,86400):
        end=min(day+86400,split)
        path=out/f"train-{day}.json"
        if path.exists(): continue
        # Include warmup but never expose held-out candles.
        subset=[b for b in candles if day-10*86400<=b["time"]<split and b["time"]<end+86400]
        result=replay(subset,day,end,min(split,end+86400))
        save(path,result)
        print("RESEARCH_BATCH_COMPLETE",day,end,flush=True)
    save(out/"manifest.json",{"training_end":split,"holdout_start":split,"state":"training_batches_complete","dataset_candles":len(candles),"scope":"paper research only; outcomes observed up to 24 hours beyond each batch, capped at training boundary"})
if __name__=="__main__":
    run(sys.argv[1],sys.argv[2])
