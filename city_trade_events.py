"""Bounded read-only City events; never delay or decide trades."""
from collections import deque
from threading import Lock
import time
import uuid
import math

_EVENTS=deque(maxlen=120)
_LOCK=Lock()

def publish(kind, sig, mode, **details):
    if kind not in ("council_started","council_finished","council_error","trade_called"):
        return None
    row={"id":uuid.uuid4().hex,"at":time.time(),"kind":kind,"mode":mode,
         "side":sig.get("side"),"symbol":sig.get("symbol","XAUUSD"),"tf":sig.get("tf"),
         "strategy":sig.get("strat") or sig.get("setup")}
    for k in ("entry","sl","tp1","tp2"):
        v=sig.get(k)
        if isinstance(v,(float,int)) and math.isfinite(v): row[k]=v
    row.update(details)
    with _LOCK: _EVENTS.appendleft(row)
    return row["id"]

def snapshot():
    with _LOCK: return list(_EVENTS)
