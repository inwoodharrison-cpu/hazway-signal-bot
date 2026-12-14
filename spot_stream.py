"""Shared read-only spot quote stream. Disabled by default; no key is exposed to browsers."""
import asyncio, json, math, time
from urllib.parse import urlencode

class SpotStream:
    def __init__(self):
        self.quote=None
        self.connected=False
        self.status="disabled"
        self.seq=0

    def ingest(self, event, symbol, now=None):
        now=time.time() if now is None else now
        if event.get("event")!="price" or event.get("symbol")!=symbol: return False
        try:
            ts=float(event["timestamp"]); price=float(event["price"])
        except (KeyError,TypeError,ValueError): return False
        if not (math.isfinite(ts) and math.isfinite(price) and price>0 and now-15<=ts<=now+3): return False
        if self.quote and ts<self.quote["timestamp"]: return False
        self.seq+=1
        self.quote={"symbol":symbol,"price":price,"timestamp":ts,"received_at":now,"seq":self.seq}
        return True

    def snapshot(self, now=None):
        now=time.time() if now is None else now
        q=self.quote
        fresh=bool(self.connected and q and 0<=now-q["received_at"]<=15 and -3<=now-q["timestamp"]<=15)
        return {"source":"Twelve Data spot WebSocket","status":"STREAMING" if fresh else self.status if not self.connected else "STALE",
                "fresh":fresh,"quote":dict(q) if q else None}

    async def run(self,key,symbol):
        import websockets
        delay=2
        while True:
            self.connected=False
            self.status="connecting"
            try:
                url="wss://ws.twelvedata.com/v1/quotes/price?"+urlencode({"apikey":key})
                async with websockets.connect(url,open_timeout=10,ping_interval=20,close_timeout=5) as ws:
                    self.quote=None
                    await ws.send(json.dumps({"action":"subscribe","params":{"symbols":symbol}}))
                    self.connected=True
                    self.status="waiting for quotes"
                    delay=2
                    while True:
                        try: message=await asyncio.wait_for(ws.recv(),timeout=10)
                        except asyncio.TimeoutError:
                            await ws.send(json.dumps({"action":"heartbeat"}))
                            continue
                        event=json.loads(message)
                        if event.get("event")=="subscribe-status" and event.get("status")=="error":
                            self.status="subscription rejected"
                            break
                        self.ingest(event,symbol)
            except asyncio.CancelledError:
                self.connected=False; self.status="stopped"; raise
            except Exception:
                # Never log exceptions containing API-key query strings.
                self.status="stream disconnected"
            self.connected=False
            await asyncio.sleep(delay)
            delay=min(60,delay*2)

STREAM=SpotStream()

def live_entry_check(sig, snapshot, zone_pct):
    if not snapshot.get("fresh"): return "stream unavailable or stale"
    px=snapshot["quote"]["price"]
    entry=float(sig["entry"]); sl=float(sig["sl"])
    width=abs(entry-sl)*min(.25,max(0,float(zone_pct)))
    lo,hi=(entry-width,entry) if sig["side"]=="BUY" else (entry,entry+width)
    return None if lo<=px<=hi else "stream price outside advertised entry zone"
