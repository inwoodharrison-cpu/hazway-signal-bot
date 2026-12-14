"""Independent broker price observation. Never publishes signals or places orders."""
import asyncio
import datetime as dt
import json
import math
import time
from collections import deque

class BrokerFeed:
    def __init__(self):
        self.state = "not configured"
        self.quote = None
        self.received = 0
        self.rejected = 0
        self.reconnects = 0
        self.delays = deque(maxlen=1000)
        self.comparisons = deque(maxlen=1000)
        self.last_reject = None

    def ingest(self, event, now=None):
        now = time.time() if now is None else now
        if event.get("type") != "PRICE" or event.get("instrument") != "XAU_USD":
            return False
        try:
            if event.get("status") != "tradeable":
                raise ValueError("not tradeable")
            ts = dt.datetime.fromisoformat(event["time"].replace("Z","+00:00")).timestamp()
            bid = float(event["bids"][0]["price"])
            ask = float(event["asks"][0]["price"])
            if not all(map(math.isfinite,(ts,bid,ask))) or not 0 < bid <= ask:
                raise ValueError("invalid quote")
            if not -3 <= now-ts <= 15:
                raise ValueError("stale or future provider timestamp")
            if self.quote and ts < self.quote["timestamp"]:
                raise ValueError("out of order")
        except (KeyError, IndexError, ValueError, TypeError, OverflowError):
            self.rejected += 1
            self.last_reject = now
            return False
        self.received += 1
        self.delays.append(max(0,now-ts))
        self.quote = {"bid":bid,"ask":ask,"price":(bid+ask)/2,
                      "timestamp":ts,"received_at":now}
        return True

    def snapshot(self, now=None):
        now=time.time() if now is None else now
        q=self.quote
        age=now-q["timestamp"] if q else None
        fresh=bool(self.state=="connected" and q and -3<=age<=15 and 0<=now-q["received_at"]<=15)
        delays=sorted(self.delays)
        diffs=sorted(self.comparisons)
        return {"mode":"shadow only; not a signal input","source":"OANDA practice XAU_USD",
                "state":("STREAMING" if fresh else "STALE") if self.state=="connected" else self.state,
                "fresh":fresh,"quote":dict(q) if q else None,"age_s":round(age,3) if age is not None else None,
                "valid":self.received,"rejected":self.rejected,"reconnects":self.reconnects,
                "p95_latency_s":round(delays[int(.95*(len(delays)-1))],3) if delays else None,
                "comparison_samples":len(diffs),"p95_price_difference":round(diffs[int(.95*(len(diffs)-1))],5) if diffs else None}

    def compare(self, reference, now=None):
        now=time.time() if now is None else now
        if not self.snapshot(now)["fresh"] or not reference.get("fresh"):
            return
        q=reference.get("quote") or {}
        try:
            if abs(self.quote["timestamp"]-float(q["timestamp"]))<=2:
                self.comparisons.append(abs(self.quote["price"]-float(q["price"])))
        except (KeyError,ValueError,TypeError):
            pass

    async def run(self, token, account, market_open, reference):
        import httpx
        delay=2
        # Fixed practice host, GET only; no order API is used.
        url="https://stream-fxpractice.oanda.com/v3/accounts/"+account+"/pricing/stream"
        while True:
            if not market_open():
                self.state="market closed"
                await asyncio.sleep(30)
                continue
            self.state="connecting"
            self.quote=None
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(15,connect=10)) as client:
                    async with client.stream("GET",url,params={"instruments":"XAU_USD"},
                                             headers={"Authorization":"Bearer "+token}) as response:
                        if response.status_code in (401,403,404):
                            self.state="credentials or instrument unavailable"
                            return
                        response.raise_for_status()
                        self.state="connected"
                        last_valid=time.monotonic()
                        async for line in response.aiter_lines():
                            if not market_open():
                                break
                            if time.monotonic()-last_valid>90:
                                break
                            if not line:
                                continue
                            try:
                                event=json.loads(line)
                            except ValueError:
                                continue
                            if self.ingest(event):
                                last_valid=time.monotonic()
                                delay=2
                                self.compare(reference())
            except asyncio.CancelledError:
                self.state="stopped"
                raise
            except Exception:
                # Never log credentials, account IDs or request headers.
                self.state="connection failed"
            if self.state=="connected":
                self.state="reconnecting"
            self.reconnects+=1
            await asyncio.sleep(delay)
            delay=min(60,delay*2)

BROKER=BrokerFeed()
