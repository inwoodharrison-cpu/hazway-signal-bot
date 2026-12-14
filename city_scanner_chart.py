"""Read-only chart: exact scanner candles, separate fresh quote, no fallback provider."""
import math,time
from fastapi import Request
from fastapi.responses import JSONResponse

def snapshot(cache,quote,forming,scan,now,private_ok=False,market_open=True):
    provider=cache.get("provider")
    label=cache.get("provider_label") or {"oanda":"OANDA","dukascopy":"Dukascopy spot XAU/USD","twelve_data":"Twelve Data spot"}.get(provider,"Scanner unavailable")
    result={"ok":False,"scanner":True,"provider":provider,"feed_id":provider,"feed":label,"tf":5,"candles":[],"quote":None,"bars":{},"server_at":now,"scan_at":scan.get("at"),"scan_ms":scan.get("strategy_ms"),"closed_at":None,"state":"WAITING FOR SCANNER"}
    if provider=="oanda" and not private_ok:
        result.update(state="PRIVATE SCANNER FEED — SIGN IN",scan_at=None,scan_ms=None)
        return result
    if provider not in ("oanda","dukascopy","twelve_data") or cache.get("source")!="spot" or cache.get("err") or not cache.get("c"):
        return result
    def valid(b):
        return isinstance(b,dict) and all(isinstance(b.get(k),(int,float)) and math.isfinite(b[k]) for k in ("time","open","high","low","close")) and 0<b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"]
    candles=[{k:b[k] for k in ("time","open","high","low","close")} for b in cache["c"][-100:] if valid(b) and b["time"]+300<=now]
    if not candles:return result
    closed=candles[-1]["time"]+300
    result.update(ok=True,candles=candles,closed_at=closed,cache_at=cache.get("at"),state="MARKET CLOSED" if not market_open else "SCANNER HISTORY")
    if not market_open:return result
    if now-cache.get("at",0)>180 or now-closed>375:
        result.update(state="STALE SCANNER HISTORY")
        return result
    stamp=quote.get("timestamp") if quote else None
    price=quote.get("price") if quote else None
    if quote and quote.get("provider")==provider and quote.get("streaming") is True and quote.get("status")=="STREAMING" and isinstance(stamp,(int,float)) and -3<=now-stamp<=15 and isinstance(price,(int,float)) and math.isfinite(price) and price>0:
        result.update(quote={k:quote.get(k) for k in ("price","timestamp","status","streaming","provider","source","seq")},state="LIVE SCANNER FEED")
        b=forming.get("5") if forming else None
        if valid(b) and b["time"]==int(stamp//300)*300 and b["time"]==candles[-1]["time"]+300:
            result["bars"]["5"]={k:b[k] for k in ("time","open","high","low","close")}
    return result

def install(S):
    @S.app.get("/api/desk/scanner-chart")
    async def chart(request:Request):
        # No network/provider calls per viewer. Read the in-process scanner state.
        cache=dict(S.agents.LAST)
        provider=cache.get("provider")
        private_ok=provider!="oanda" or (S.broker_display_enabled() and S.broker_authorized(request))
        quote=S.shared_quote() if private_ok else {}
        forming=(S.STREAM.snapshot()["bars"] if provider=="twelve_data" else S.FEED.bars(provider)) if private_ok and quote.get("streaming") else {}
        data=snapshot(cache,quote,forming,S.agents.SCAN_TIMING.get("last") or {},time.time(),private_ok,S.agents.market_status()[0])
        return JSONResponse(data,headers={"Cache-Control":"private, no-store","Vary":"Cookie"})
