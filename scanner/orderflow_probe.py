"""Opt-in one-shot public XAUUSDT transport diagnostic; never collects/trades.

No account, keys, polling or raw market values in the receipt. A run label is
claimed in persistent settings BEFORE any network access. Restarting/redeploying
with the same label cannot repeat an attempted probe.
"""
import asyncio
import hashlib
import json
import math
import re
import time

import httpx
import websockets

SOURCE = "Binance USD-M XAUUSDT (separate venue, research only)"
REST = "https://fapi.binance.com/fapi/v1/klines"
WS = "wss://fstream.binance.com/market/stream?streams=xauusdt@aggTrade"
REST_TIMEOUT = 8
WS_TIMEOUT = 10
MAX_BYTES = 8192
MAX_FRAMES = 8


def _initial(status):
    return {"source": SOURCE, "status": status, "rest": "not_attempted", "websocket": "not_attempted",
            "collector_enabled": False, "execution_enabled": False}


def _number(v):
    if isinstance(v, bool): raise ValueError("boolean")
    n = float(v)
    if not math.isfinite(n): raise ValueError("nonfinite")
    return n


def _rest_valid(data, now_ms):
    if not isinstance(data, list) or not 1 <= len(data) <= 2: return False
    for row in data:
        try:
            t, end = row[0], row[6]
            if type(t) is not int or type(end) is not int or t % 60000 or end != t+59999 or not 0 <= now_ms-end <= 180000:
                continue
            o,h,l,c,volume,buy = map(_number,(row[1],row[2],row[3],row[4],row[5],row[9]))
            if 0 < l <= min(o,c) <= max(o,c) <= h and 0 <= buy <= volume: return True
        except (IndexError,KeyError,TypeError,ValueError,OverflowError): continue
    return False


def _ws_valid(message, now_ms):
    try:
        d=message["data"]
        return (message["stream"]=="xauusdt@aggTrade" and d["e"]=="aggTrade" and d["s"]=="XAUUSDT" and
                d.get("st",1)==1 and type(d["a"]) is int and d["a"]>=0 and type(d["T"]) is int and
                -2000 <= now_ms-d["T"] <= 15000 and type(d["m"]) is bool and
                _number(d["p"])>0 and _number(d["q"])>0)
    except (KeyError,TypeError,ValueError,OverflowError): return False


def _status(code):
    if code in (403,451): return "access_restricted"
    if code in (418,429): return "rate_limited"
    if code != 200: return "http_error"
    return "ok"


async def read_rest():
    async with httpx.AsyncClient(timeout=REST_TIMEOUT, follow_redirects=False) as cli:
        async with cli.stream("GET",REST,params={"symbol":"XAUUSDT","interval":"1m","limit":2}) as r:
            if r.status_code != 200: return r.status_code,None
            payload=bytearray()
            async for part in r.aiter_bytes():
                payload.extend(part)
                if len(payload)>MAX_BYTES: return 200,None
            try: return 200,json.loads(payload)
            except (ValueError,UnicodeError): return 200,None


async def read_ws(clock=time.time):
    async with websockets.connect(WS,open_timeout=5,close_timeout=1,max_size=MAX_BYTES,max_queue=4) as ws:
        for _ in range(MAX_FRAMES):
            try:
                frame=json.loads(await asyncio.wait_for(ws.recv(),timeout=3))
            except (ValueError,UnicodeError): continue
            if _ws_valid(frame,int(clock()*1000)): return True
        return False


async def probe(rest=read_rest, websocket=read_ws, clock=time.time):
    result=_initial("complete")
    try:
        status,data=await asyncio.wait_for(rest(),REST_TIMEOUT)
        result["rest"]=_status(status)
        if status==200:
            result["rest"]="fresh_completed_m1" if _rest_valid(data,int(clock()*1000)) else "invalid_or_stale"
    except asyncio.TimeoutError: result["rest"]="timeout"
    except Exception: result["rest"]="connection_error"
    # Don't attempt another access path after region restriction or rate-limit.
    if result["rest"] in ("access_restricted","rate_limited"):
        result["websocket"]="skipped_after_rest_restriction"
    else:
        try:
            result["websocket"]="fresh_xauusdt_aggregate" if await asyncio.wait_for(websocket(),WS_TIMEOUT) else "no_fresh_aggregate"
        except asyncio.TimeoutError: result["websocket"]="timeout"
        except Exception as exc:
            code=getattr(exc,"status_code",None) or getattr(getattr(exc,"response",None),"status_code",None)
            result["websocket"]=_status(code) if code is not None else "connection_error"
    result["observed_at"]=int(clock())
    result["status"]="both_verified" if result["rest"]=="fresh_completed_m1" and result["websocket"]=="fresh_xauusdt_aggregate" else "not_verified"
    return result


def _claim(db,key):
    with db() as c:
        cur=c.execute("INSERT OR IGNORE INTO settings(k,v) VALUES(?,?)",(key,json.dumps(_initial("claimed"))))
        if cur.rowcount==1: return True,None
        return False,json.loads(c.execute("SELECT v FROM settings WHERE k=?",(key,)).fetchone()[0])


def _save(db,key,result):
    with db() as c: c.execute("UPDATE settings SET v=? WHERE k=?",(json.dumps(result),key))


async def run_once(db,label,state,*,fn=probe):
    """State is a sanitized process-local dict exposed via health telemetry."""
    if not label or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",label):
        state.update(_initial("disabled")); return
    key="orderflow_source_probe:"+hashlib.sha256(label.encode()).hexdigest()
    try:
        claimed,previous=await asyncio.to_thread(_claim,db,key)
        if not claimed:
            state.update(previous)
            if state["status"]=="claimed": state["status"]="already_attempted_result_unavailable"
            return
        state.update(_initial("running"))
        result=await asyncio.wait_for(fn(),REST_TIMEOUT+WS_TIMEOUT+2)
        await asyncio.to_thread(_save,db,key,result)
        state.update(result)
    except Exception:
        state.update(_initial("probe_or_storage_failed"))
