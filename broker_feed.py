"""Independent broker price observation. Never publishes signals or places orders."""
import asyncio
import datetime as dt
import json
import math
import time
from collections import deque

HOSTS={"practice":("https://api-fxpractice.oanda.com/v3","https://stream-fxpractice.oanda.com/v3"),
       "live":("https://api-fxtrade.oanda.com/v3","https://stream-fxtrade.oanda.com/v3")}

def clean_token(raw):
    """Railway values are often pasted with quotes, spaces or a Bearer prefix."""
    t=(raw or "").strip().strip("\"'").strip()
    if t.lower().startswith("bearer "):
        t=t[7:].strip()
    return t

def clean_account(raw):
    return (raw or "").strip().strip("\"'").strip()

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
        self.bars = {}
        self.history = {}
        self.history_at = {}
        self.history_state = "not loaded"
        self.auth_status = None
        self.stream_http_status = None
        self.history_http_status = None
        self.account_match = None
        self.gold_entitled = None
        # OANDA has separate practice and live (fxTrade) hosts. A token only
        # authenticates on its own environment; the wrong host returns 401.
        self.environment = None
        self.auth_by_env = {}
        self.auth_checked_at = None
        self.history_loaded_at = {}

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
        for tf in (1,5,15,60,240):
            bucket=int(ts)//(60*tf)*(60*tf)
            b=self.bars.get(str(tf))
            px=self.quote["price"]
            if not b or b["time"]<bucket:
                self.bars[str(tf)]={"time":bucket,"open":px,"high":px,"low":px,"close":px}
            elif b["time"]==bucket:
                b.update(high=max(b["high"],px),low=min(b["low"],px),close=px)
        # Optional research observer: bounded enqueue only; never affect acceptance.
        capture=getattr(self,"audit_capture",None)
        if capture is not None:
            try: capture(self.quote,self.received)
            except Exception: pass
        return True

    def chart_snapshot(self,tf,now=None):
        now=time.time() if now is None else now
        q=self.snapshot(now)
        rows=self.history.get(tf,[])
        # History and moving bars must be from the same broker, not spliced
        # onto another venue's candles or used as confirmed strategy evidence.
        if not rows:
            return None
        return {"ok":True,"feed":q["source"],"feed_id":"oanda_"+(self.environment or "practice"),
                "display_only":True,"candles":[dict(x) for x in rows],
                "feed_status":q["state"],"history_age_s":max(0,now-self.history_at.get(tf,0)),
                "streaming":q["fresh"]}

    def ingest_history(self,tf,payload,now=None):
        now=time.time() if now is None else now
        rows={}
        for x in payload.get("candles",[]):
            try:
                t=int(dt.datetime.fromisoformat(x["time"].replace("Z","+00:00")).timestamp())
                o,h,l,c=(float(x["mid"][k]) for k in ("o","h","l","c"))
                if not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
                    continue
                if t%(tf*60) or t>now+3:
                    continue
                rows[t]=dict(time=t,open=o,high=h,low=l,close=c,complete=x.get("complete") is True)
            except (KeyError,TypeError,ValueError,OverflowError):
                continue
        if not rows:
            return False
        # Preserve the same-provider closed history across incremental refreshes.
        merged={x["time"]:x for x in self.history.get(tf,[])}
        merged.update(rows)
        self.history[tf]=[merged[t] for t in sorted(merged)][-5000:]
        self.history_at[tf]=now
        return True

    async def history_loop(self,token,market_open):
        import httpx
        intervals={1:"M1",5:"M5",15:"M15",60:"H1",240:"H4",1440:"D"}
        while True:
            if self.environment is None:
                await asyncio.sleep(5)
                continue
            endpoint=HOSTS[self.environment][0]+"/instruments/XAU_USD/candles"
            try:
                async with httpx.AsyncClient(timeout=15,headers={"Authorization":"Bearer "+token}) as client:
                    while self.environment is not None:
                        for tf,granularity in intervals.items():
                            if time.time()-self.history_at.get(tf,0)<(15 if tf==1 else 30 if tf==5 else 300 if tf==1440 else 90):
                                continue
                            try:
                                deep=not self.history.get(tf)
                                r=await client.get(endpoint,params={"price":"M","granularity":granularity,"count":(5000 if deep and tf in (1,5) else 400 if tf==1440 else 300 if deep else 20),"alignmentTimezone":"UTC","dailyAlignment":0})
                                self.history_http_status=r.status_code
                                if r.status_code in (401,403):
                                    self.environment=None
                                    self.history_state="credentials rejected"
                                    break
                                r.raise_for_status()
                                self.history_state="loaded" if self.ingest_history(tf,r.json()) else "no valid candles"
                            except asyncio.CancelledError:
                                raise
                            except Exception:
                                self.history_state="history request failed"
                        await asyncio.sleep(3 if market_open() else 60)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.history_state="history client failed"
                await asyncio.sleep(10)

    def snapshot(self, now=None):
        now=time.time() if now is None else now
        q=self.quote
        age=now-q["timestamp"] if q else None
        fresh=bool(self.state=="connected" and q and -3<=age<=15 and 0<=now-q["received_at"]<=15)
        delays=sorted(self.delays)
        diffs=sorted(self.comparisons)
        return {"mode":"failover provider (paper until approved)","source":"OANDA "+(self.environment or "practice")+" XAU_USD",
                "environment":self.environment,"auth_by_environment":dict(self.auth_by_env),
                "auth_checked_at":self.auth_checked_at,"auth_hint":self.auth_hint(),
                "state":("STREAMING" if fresh else "STALE") if self.state=="connected" else self.state,
                "fresh":fresh,"quote":dict(q) if q else None,"age_s":round(age,3) if age is not None else None,
                "valid":self.received,"rejected":self.rejected,"reconnects":self.reconnects,
                "p95_latency_s":round(delays[int(.95*(len(delays)-1))],3) if delays else None,
                "bars":{k:dict(v) for k,v in self.bars.items()} if fresh else {},
                "history_state":self.history_state,"history_timeframes":sorted(self.history),
                "auth_http_status":self.auth_status,"stream_http_status":self.stream_http_status,
                "history_http_status":self.history_http_status,"account_match":self.account_match,
                "gold_entitled":self.gold_entitled,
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

    async def account_check(self, token, account):
        """Read-only entitlement check on both OANDA environments.
        Never disclose IDs, credentials or response bodies."""
        import httpx
        self.auth_by_env={}
        self.environment=None
        self.auth_checked_at=time.time()
        for env,(root,_) in HOSTS.items():
            try:
                async with httpx.AsyncClient(timeout=15,headers={"Authorization":"Bearer "+token}) as client:
                    r=await client.get(root+"/accounts")
                    self.auth_by_env[env]=r.status_code
                    if r.status_code!=200:
                        continue
                    self.auth_status=200
                    self.account_match=any(str(a.get("id"))==account for a in r.json().get("accounts",[]))
                    if not self.account_match:
                        continue
                    r=await client.get(root+"/accounts/"+account+"/instruments",params={"instruments":"XAU_USD"})
                    self.gold_entitled=(any(x.get("name")=="XAU_USD" for x in r.json().get("instruments",[]))
                                        if r.status_code==200 else None)
                    if self.gold_entitled is not False:
                        self.environment=env
                        return env
            except asyncio.CancelledError:
                raise
            except Exception:
                self.auth_by_env[env]="unreachable"
        statuses=[v for v in self.auth_by_env.values() if isinstance(v,int)]
        self.auth_status=200 if 200 in statuses else (statuses[0] if statuses else None)
        return None

    def auth_hint(self):
        if self.environment:
            return f"authenticated on OANDA {self.environment}"
        codes=self.auth_by_env
        if codes and all(v in (401,403) for v in codes.values()):
            return "token rejected by both OANDA practice and live: regenerate the API token in OANDA (Manage API Access) and update OANDA_PRACTICE_TOKEN in Railway"
        if 200 in codes.values() and self.account_match is False:
            return "token valid but OANDA_PRACTICE_ACCOUNT_ID does not belong to it: copy the v20 account ID (format 101-004-xxxxxxx-001)"
        if self.gold_entitled is False:
            return "account has no XAU_USD access (some regions block metals CFDs)"
        return "OANDA not reachable yet"

    async def run(self, token, account, market_open, reference):
        import httpx
        token=clean_token(token); account=clean_account(account)
        delay=2
        while True:
            if self.environment is None:
                self.state="authenticating"
                env=await self.account_check(token,account)
                if env is None:
                    # Do not give up for the life of the process: a corrected
                    # Railway variable redeploys, and transient 5xx recover here.
                    self.state="credentials or instrument unavailable"
                    await asyncio.sleep(600)
                    continue
            if not market_open():
                self.state="market closed"
                await asyncio.sleep(30)
                continue
            # GET pricing stream only; no order API is used.
            url=HOSTS[self.environment][1]+"/accounts/"+account+"/pricing/stream"
            self.state="connecting"
            self.quote=None
            self.bars={}
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(15,connect=10)) as client:
                    async with client.stream("GET",url,params={"instruments":"XAU_USD"},
                                             headers={"Authorization":"Bearer "+token}) as response:
                        self.stream_http_status=response.status_code
                        if response.status_code in (401,403,404):
                            self.environment=None
                            self.state="credentials or instrument unavailable"
                            continue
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
                                if reference:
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
