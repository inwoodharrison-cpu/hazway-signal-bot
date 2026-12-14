"""Shared read-only spot quote stream; no provider key is exposed to browsers."""
import asyncio, json, math, time
from collections import deque
from urllib.parse import urlencode

class SpotStream:
    def __init__(self):
        self.quote=None
        self.connected=False
        self.status="disabled"
        self.seq=0
        self.reconnects=0
        self.stale_reconnects=0
        self.rejected_prices=0
        self.valid_prices=0
        self.rejection_reasons={}
        self.last_rejection=None
        self.last_valid_at=None
        self.last_event_at=None
        self.last_disconnect_reason=None
        self.bars={}
        self.shadow_minutes=deque(maxlen=240)
        self.shadow_current=None
        self.shadow_seen=set()
        self.shadow_checks=deque(maxlen=240)

    def reject(self, reason, now, age=None):
        self.rejected_prices+=1
        self.rejection_reasons[reason]=self.rejection_reasons.get(reason,0)+1
        self.last_rejection={"reason":reason,"at":now,"provider_age_s":round(age,3) if age is not None and math.isfinite(age) else None}
        return False

    def ingest(self, event, symbol, now=None):
        now=time.time() if now is None else now
        if event.get("event")!="price" or event.get("symbol")!=symbol: return False
        try:
            ts=float(event["timestamp"]); price=float(event["price"])
        except (KeyError,TypeError,ValueError): return self.reject("malformed_price",now)
        if not (math.isfinite(ts) and math.isfinite(price) and price>0):
            return self.reject("invalid_price_or_timestamp",now)
        if ts<now-15: return self.reject("provider_timestamp_stale",now,now-ts)
        if ts>now+3: return self.reject("provider_timestamp_future",now,now-ts)
        if self.quote and ts<self.quote["timestamp"]: return self.reject("out_of_order",now,now-ts)
        self.valid_prices+=1
        self.seq+=1
        self.last_valid_at=now
        self._shadow_tick(ts, price, now)
        for tf in (1,5,15,60,240):
            t=int(ts)//(60*tf)*(60*tf)
            b=self.bars.get(str(tf))
            if not b or t>b["time"]:
                self.bars[str(tf)]={"time":t,"open":price,"high":price,"low":price,"close":price}
            elif t==b["time"]:
                b.update(high=max(b["high"],price),low=min(b["low"],price),close=price)
        self.quote={"symbol":symbol,"price":price,"timestamp":ts,"received_at":now,"seq":self.seq}
        return True

    def _shadow_tick(self, ts, price, now):
        """Observe tick-derived OHLC in shadow mode only, never as a live signal input."""
        minute=int(ts)//60*60
        b=self.shadow_current
        if b is not None and minute<b["time"]:
            return
        if b is None or minute>b["time"]:
            if b is not None:
                complete=(minute==b["time"]+60 and b["first"]-b["time"]<=5
                          and b["time"]+60-b["last"]<=5 and b["max_gap"]<=15
                          and b["ticks"]>=4 and not b["partial"])
                self.shadow_minutes.append({**b,"complete":complete,"closed_observed_at":now})
            self.shadow_current={"time":minute,"open":price,"high":price,"low":price,"close":price,
                                 "first":ts,"last":ts,"max_gap":0,"ticks":1,
                                 "partial":b is None}
        else:
            b.update(high=max(b["high"],price),low=min(b["low"],price),close=price,
                     max_gap=max(b["max_gap"],ts-b["last"]),last=ts,ticks=b["ticks"]+1)

    def compare_rest(self, candles):
        """Compare each stream minute once against a provider-confirmed REST candle."""
        by_time={x["time"]:x for x in candles}
        for b in self.shadow_minutes:
            t=b["time"]
            if t in self.shadow_seen or t not in by_time:
                continue
            self.shadow_seen.add(t)
            rest=by_time[t]
            delta=max(abs(float(b[k])-float(rest[k])) for k in ("open","high","low","close"))
            self.shadow_checks.append({"time":t,"complete":b["complete"],"max_ohlc_error":round(delta,5),
                                       "match":b["complete"] and delta<=.01,
                                       "close_delay_s":round(b["closed_observed_at"]-t-60,3)})
        self.shadow_seen.intersection_update({x["time"] for x in self.shadow_minutes})

    def shadow_report(self):
        rows=list(self.shadow_checks)
        eligible=[x for x in rows if x["complete"]]
        return {"mode":"shadow only; REST candles remain authoritative",
                "observed_closed_minutes":len(self.shadow_minutes),"compared":len(rows),
                "coverage_eligible":len(eligible),"matching":sum(x["match"] for x in eligible),
                "max_error":max((x["max_ohlc_error"] for x in eligible),default=None),
                "latest":rows[-1] if rows else None,
                "stream_status":self.snapshot()["status"],"reconnects":self.reconnects,
                "stale_reconnects":self.stale_reconnects,"rejected_prices":self.rejected_prices,
                "valid_prices":self.valid_prices,"rejection_reasons":dict(self.rejection_reasons),
                "last_rejection":self.last_rejection,
                "last_valid_at":self.last_valid_at,"last_event_at":self.last_event_at,
                "last_disconnect_reason":self.last_disconnect_reason}

    def snapshot(self, now=None):
        now=time.time() if now is None else now
        q=self.quote
        fresh=bool(self.connected and q and 0<=now-q["received_at"]<=15 and -3<=now-q["timestamp"]<=15)
        return {"source":"Twelve Data spot WebSocket","status":"STREAMING" if fresh else self.status if not self.connected else "STALE",
                "fresh":fresh,"quote":dict(q) if q else None,"bars":{k:dict(v) for k,v in self.bars.items()} if fresh else {}}

    async def run(self,key,symbol,market_open=None):
        import websockets
        delay=2
        while True:
            self.connected=False
            if market_open is not None and not market_open():
                self.status="market closed"
                await asyncio.sleep(30)
                continue
            self.status="connecting"
            try:
                url="wss://ws.twelvedata.com/v1/quotes/price?"+urlencode({"apikey":key})
                async with websockets.connect(url,open_timeout=10,ping_interval=20,close_timeout=5) as ws:
                    self.quote=None
                    self.bars={}
                    self.shadow_current=None
                    await ws.send(json.dumps({"action":"subscribe","params":{"symbols":symbol}}))
                    self.connected=True
                    self.status="waiting for quotes"
                    connected_at=time.monotonic()
                    valid_at=connected_at
                    next_heartbeat=connected_at+10
                    while True:
                        if market_open is not None and not market_open():
                            self.status="market closed"
                            break
                        # A socket can receive heartbeats indefinitely with no usable prices.
                        # Reconnect on missing valid quotes, with backoff; do not relax freshness.
                        if time.monotonic()-valid_at>90:
                            self.stale_reconnects+=1
                            self.last_disconnect_reason="no valid quote for 90 seconds"
                            self.status="stale stream reconnecting"
                            break
                        if time.monotonic()>=next_heartbeat:
                            await ws.send(json.dumps({"action":"heartbeat"}))
                            next_heartbeat=time.monotonic()+10
                        try: message=await asyncio.wait_for(ws.recv(),timeout=max(.1,min(10,next_heartbeat-time.monotonic())))
                        except asyncio.TimeoutError:
                            continue
                        self.last_event_at=time.time()
                        event=json.loads(message)
                        if event.get("event")=="subscribe-status" and event.get("status") in ("error","failed"):
                            self.status="subscription rejected"
                            self.last_disconnect_reason="subscription rejected"
                            break
                        if self.ingest(event,symbol):
                            valid_at=time.monotonic()
                            delay=2
            except asyncio.CancelledError:
                self.connected=False; self.status="stopped"; raise
            except Exception:
                # Never log exceptions containing API-key query strings.
                self.status="stream disconnected"
                self.last_disconnect_reason="socket disconnected"
            self.connected=False
            self.reconnects+=1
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
