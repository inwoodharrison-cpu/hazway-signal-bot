"""Expanded native bid/ask challenge: frozen families, no publication.

Tests distinct rule mechanisms predeclared before results. Existing OANDA history
is used solely inside the account service. Only aggregate receipts leave it.
"""
import asyncio
import datetime as dt
import json
import time
from . import gold_candidate_challenge as C

VERSION="gold-candidate-coverage-v1"
KEY=VERSION
START=int(dt.datetime(2026,11,1,tzinfo=dt.timezone.utc).timestamp())
EVAL=int(dt.datetime(2026,11,15,tzinfo=dt.timezone.utc).timestamp())
END=C.END
# One or two variants per mechanism; count families, never parameter variants.
PRICE=(
 ("EMA pullback 5m (21/55)",5,"ema_pullback",{"fast":21,"slow":55}),
 ("Liquidity sweep 5m",5,"swing_sweep",{"tf":5}),
 ("RSI(2) reversion 5m (10/90)",5,"rsi2",{"lo":10,"hi":90}),
 ("RSI(2) reversion 15m (5/95)",15,"rsi2",{"lo":5,"hi":95}),
 ("Bollinger squeeze 5m",5,"bb_squeeze",{"n":20}),
 ("Bollinger squeeze 15m",15,"bb_squeeze",{"n":20}),
 ("Prev-day high/low sweep 5m",5,"pdh_sweep",{"buf":.3}),
 ("MACD trend 5m",5,"macd_trend",{}),
 ("MACD trend 15m",15,"macd_trend",{}),
 ("RSI divergence 5m",5,"rsi_divergence",{}),
 ("VWAP pullback 5m",5,"vwap_pullback",{}),
 ("London breakout 5m (Asia range)",5,"london_breakout",{}),
 ("London ORB 15m (close)",15,"london_orb",{}),
 ("NY opening range 5m (candle stop)",5,"ny_orb",{"stop":"candle"}),
 ("Donchian breakout 5m (20)",5,"donchian",{"n":20}),
 ("S/D zone rejection 5m (1h zones)",5,"sd_zone",{"ztf":60,"mode":"rejection","tf":5}),
 ("Key zone bounce 5m",5,"key_zone",{"tf":5}),
 ("SDP V4 retest 5m",5,"sdp_v4_retest",{"tf":5}),
 ("Reaction zone 5m (1h zones, fresh)",5,"reaction_zone",{"tf":5,"ztf":60}),
 ("Strong level bounce 5m",5,"strong_level",{}),
 ("FVG retest 5m",5,"fvg_retest",{}),
 ("Prev-day break 15m",15,"prev_day_break",{}),
 ("Asia sweep + structure break 5m",5,"asia_sweep_bos",{}),
 ("Camarilla R3/S3 bounce 15m",15,"camarilla_bounce",{}),
 ("Time-range break 15m (03-06 UTC, mid stop)",15,"time_range_break",{"start":3,"end":6}),
 ("Hazway SDP 5m (swing 5)",5,"sdp_sweep",{"piv":5,"sweep":30}),
)
REFERENCES=[
 {"title":"Does Technical Analysis Beat the Market? Evidence from High Frequency Trading in Gold and Silver","url":"https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2652637","scope":"Motivates testing moving-average rules; not a claim for this broker or timeframe."},
 {"title":"Intraday Time-series Momentum: Evidence from China","url":"https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3503816","scope":"Commodity-futures momentum and volatility context; not XAUUSD evidence."},
 {"title":"Hedging Demand and Market Intraday Momentum","url":"https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3760365","scope":"Intraday momentum motivation across futures markets; native Gold validation required."},
]
# Closely related mechanisms share a family for the headline count.
FAMILY={"ema_pullback":"trend pullback","macd_trend":"momentum cross","pdh_sweep":"liquidity sweep","swing_sweep":"liquidity sweep","asia_sweep_bos":"liquidity sweep","sdp_sweep":"liquidity sweep",
        "london_breakout":"session range breakout","london_orb":"session range breakout","ny_orb":"session range breakout","time_range_break":"session range breakout",
        "sd_zone":"supply demand rejection","reaction_zone":"supply demand rejection","sdp_v4_retest":"structure fib retest","strong_level":"level bounce","key_zone":"level bounce","camarilla_bounce":"level bounce",
        "rsi2":"oscillator mean reversion","rsi_divergence":"oscillator divergence","bb_squeeze":"volatility squeeze","donchian":"channel breakout","prev_day_break":"previous-day breakout","vwap_pullback":"VWAP retest","fvg_retest":"imbalance retest"}

def compute(raw):
    # This function runs in a dedicated spawned process only. Preserve V1 data.
    try:
        import os
        os.nice(5)
    except (AttributeError,OSError):pass
    C.START,C.EVAL,C.END,C.PRICE=START,EVAL,END,PRICE
    out=C.compute(raw,None)
    out["version"]=VERSION
    out["references"]=REFERENCES
    out["scope"]="Expanded, predeclared historical diagnostic on actual OANDA XAUUSD M1 bid and ask. Candidate selection informed by prior research; not an independent prospective sample. Same stop, cost, TP1 and runner rules as the initial challenge. Profiles are alternative models, not independent trades. No automatic promotion."
    rules={n:fn for n,tf,fn,params in PRICE}
    families={FAMILY.get(rules[s["name"]],rules[s["name"]]) for s in out["strategies"] if any(p["possible_research_candidate"] for p in s["profiles"])}
    out["positive_families"]=len(families)
    out["families"]=sorted(families)
    return out

def report(db):
    try:
        with db() as con:
            row=con.execute("SELECT v FROM settings WHERE k=?",(KEY,)).fetchone()
        return json.loads(row[0]) if row else {"state":"awaiting native history","activation":False}
    except Exception:return {"state":"unavailable","activation":False}

def save(db,value):
    with db() as con:con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)",(KEY,json.dumps(value,allow_nan=False)))

async def run_once(db):
    previous=await asyncio.to_thread(report,db)
    if previous.get("state")=="recorded" or (previous.get("at",0) and time.time()-previous["at"]<900):return
    await asyncio.sleep(50)
    await asyncio.to_thread(save,db,{"state":"running","at":time.time(),"activation":False})
    try:
        import oanda_data as OD
        from concurrent.futures import ProcessPoolExecutor
        import multiprocessing as mp
        raw=await asyncio.to_thread(OD.raw,"XAU_USD","M1",START,END,"MBA")
        if not isinstance(raw,list) or not 40000<=len(raw)<=90000:raise ValueError("incomplete extended native history")
        with ProcessPoolExecutor(max_workers=1,mp_context=mp.get_context("spawn")) as pool:
            result=await asyncio.get_running_loop().run_in_executor(pool,compute,raw)
        result["at"]=time.time()
        await asyncio.to_thread(save,db,result)
    except Exception as exc:
        await asyncio.to_thread(save,db,{"state":"unavailable","at":time.time(),"reason":type(exc).__name__,"activation":False})
