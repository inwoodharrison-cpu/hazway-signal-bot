"""One bounded provider canary per deployed release, using synthetic phrases only.
No real user voice is retained or replayed. GET report cannot start a test.
"""
import asyncio
import gzip
import os
from pathlib import Path
import time

from .voice_recognise import normal
from . import ask

ROOT=Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "voice"
CASES={
    "clear":("clear the chart and remove my indicator",("clear","chart","remove","indicator")),
    "bias":("are we looking bullish or bearish on the five minute chart",("bullish","bearish","minute","chart")),
    "noisy_isolated":("clear the chart and remove my indicator",("clear","chart","remove","indicator")),
    "noisy_dsp":("clear the chart and remove my indicator",("clear","chart","remove","indicator")),
    "order_blocks":("draw the bullish order blocks and a trend line",("draw","bullish","order","blocks","trend","line")),
    "draw":("draw support and resistance and then switch to gold",("draw","support","resistance","gold")),
}
REPORT={"state":"not_run","synthetic_only":True}

def wer(reference,heard):
    r,h=normal(reference).split(),normal(heard).split()
    dp=list(range(len(h)+1))
    for i,w in enumerate(r,1):
        nextrow=[i]
        for j,z in enumerate(h,1):nextrow.append(min(nextrow[-1]+1,dp[j]+1,dp[j-1]+(w!=z)))
        dp=nextrow
    return round(dp[-1]/max(1,len(r)),3)

async def run():
    global REPORT
    # CI/local servers don't burn provider quota. Railway starts one canary
    # for this deployed process, after startup, with a bounded six-clip corpus.
    if not os.getenv("RAILWAY_DEPLOYMENT_ID") or not ask.ready():return
    if REPORT["state"]!="not_run":return
    REPORT={"state":"running","synthetic_only":True,"cases":[]}
    await asyncio.sleep(4)
    engine=ask.Asker(None)
    results=[]
    for label,(expected,essential) in CASES.items():
        try:
            started=time.monotonic()
            with gzip.open(ROOT/(("captured" if label=="clear" else label)+".wav.gz"),"rb") as handle:audio=handle.read(500_000)
            result=await engine.hear(audio,"audio/wav",quality_mode=True)
            heard=result.get("text") or "";words=set(normal(heard).split())
            # "5" vs "five" is not an acoustic error; essential words and WER
            # expose quality rather than requiring punctuation or casing.
            error=wer(expected,heard)
            results.append({"case":label,"expected":expected,"heard":heard,"wer":error,
                "passed":all(x in words for x in essential) and error<=.32,
                "recogniser":result.get("recogniser"),"agreement":result.get("agreement"),"browser_captured":label in ("clear","noisy_isolated","order_blocks"),
                "issue":result.get("why") or result.get("discarded"),"seconds":round(time.monotonic()-started,2)})
        except Exception as exc:results.append({"case":label,"passed":False,"issue":type(exc).__name__})
    REPORT={"state":"complete","synthetic_only":True,"cases":results,"passed":sum(bool(x["passed"]) for x in results),"total":len(CASES)}
