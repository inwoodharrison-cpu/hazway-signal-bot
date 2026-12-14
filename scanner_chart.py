"""Read-only chart of the scanner's actual input. Never polls another data source."""
from fastapi import Request
from fastapi.responses import JSONResponse,FileResponse
import time,math

def payload(cache,quote,scan,now,tf,authorized,market_open):
    provider=cache.get("provider") or "twelve_data"
    label=cache.get("provider_label") or provider.replace("_"," ").title()
    out={"ok":False,"feed":label,"feed_id":provider,"provider":provider,"tf":tf,
         "candles":[],"quote":{"status":"UNAVAILABLE","streaming":False},"bars":{},
         "server_time":now,"scan_at":scan.get("at"),"mode":"scanner input",
         "status":"Waiting for validated scanner candles"}
    if provider=="oanda" and not authorized:
        out["status"]="Private scanner feed — sign in to see the chart"
        out["quote"]["status"]="PRIVATE FEED"
        return out
    if cache.get("source")!="spot" or cache.get("err") or not cache.get("c1") or not cache.get("c"):
        return out
    try:
        scan_age=max(0,now-float(cache["at"]))
    except (KeyError,ValueError,TypeError):
        return out
    out["snapshot_at"]=cache["at"]
    out["snapshot_age_s"]=round(scan_age,2)
    closed=cache["c1"]
    # Use the exact confirmed one- and five-minute inputs. Higher frames
    # aggregate the same snapshot, with no borrowed candles or invented ticks.
    if tf==1: rows=closed[-180:]
    elif tf==5: rows=cache["c"][-180:]
    else:
        period=tf*60
        groups={}
        for r in closed:
            key=int(r["time"])//period*period
            groups.setdefault(key,[]).append(r)
        rows=[]
        for t,g in sorted(groups.items()):
            if len(g)!=tf or any(int(r["time"])!=t+i*60 for i,r in enumerate(g)): continue
            rows.append({"time":t,"open":g[0]["open"],"high":max(r["high"] for r in g),"low":min(r["low"] for r in g),"close":g[-1]["close"]})
        rows=rows[-180:]
    out["candles"]=[{k:r[k] for k in ("time","open","high","low","close")} for r in rows]
    out["ok"]=bool(rows)
    out["last_closed_minute"]=closed[-1]["time"]+60
    out["last_closed_minute_age_s"]=round(max(0,now-out["last_closed_minute"]),2)
    out["status"]="MARKET CLOSED" if not market_open else "STALE SCANNER SNAPSHOT" if scan_age>180 or out["last_closed_minute_age_s"]>75 else "Scanner candles confirmed"
    q=dict(quote or {})
    # Do not splice data when provider switches, or display a delayed tick as live.
    if (market_open and scan_age<=180 and out["last_closed_minute_age_s"]<=75 and
        q.get("provider")==provider and q.get("status")=="STREAMING" and q.get("streaming") and
        isinstance(q.get("timestamp"),(int,float)) and -3<=now-q["timestamp"]<=15 and
        isinstance(q.get("price"),(int,float)) and math.isfinite(q["price"]) and q["price"]>0):
        q["age_s"]=round(max(0,now-q["timestamp"]),2)
        out["quote"]={k:q[k] for k in ("price","status","streaming","provider","timestamp","age_s") if k in q}
        out["status"]="LIVE · scanner source"
        # No fabricated candle from a lone tick: browser displays a separate
        # live-price marker above the confirmed candle history.
    else:
        out["quote"]={"status":"MARKET CLOSED" if not market_open else "STALE","streaming":False}
    return out

def install(S):
    @S.app.get("/api/desk/scanner-chart")
    async def scanner_chart(request:Request,tf:int=5):
        if tf not in (1,5,15,60,240):tf=5
        # Synchronous in-memory reads on the event loop; no await between them.
        result=payload(S.agents.LAST,S.shared_quote(),S.agents.SCAN_TIMING.get("last") or {},
                       time.time(),tf,S.broker_display_enabled() and S.broker_authorized(request),
                       S.agents.market_status()[0])
        return JSONResponse(result,headers={"Cache-Control":"private, no-store","Vary":"Cookie"})
    @S.app.get("/brand/city-chart.js")
    def city_chart_script():
        return FileResponse(S.HERE/"city_scanner_chart.js",media_type="application/javascript",headers={"Cache-Control":"no-cache"})
