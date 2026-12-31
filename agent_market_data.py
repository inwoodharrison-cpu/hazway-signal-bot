"""Private shared market observations. Never publishes trade calls or mutates the ledger."""
import time
import math
import datetime as dt
from zoneinfo import ZoneInfo
from functools import lru_cache
from strong_policy import closed_minutes,complete_fives

STATE={"mode":"paper observation only","state":"initializing","source":None}
# Private in-process snapshot, not returned by public endpoints.
CURRENT=None
# OANDA XAU/USD regular trading hours, New York time:
# https://www.oanda.com/uk-en/trading/hours-of-operation/
OANDA_GOLD_OPEN=dt.time(18,5)
OANDA_GOLD_CLOSE=dt.time(16,59)
# Announced exceptions, New York time; do not assume the same hours in later years.
# https://www.oanda.com/uk-en/trading/holiday-trading-hours/
OANDA_GOLD_EARLY_CLOSES={
    dt.date(2026,12,24):dt.time(13,44),
    dt.date(2026,12,31):dt.time(16,59),
}

@lru_cache(maxsize=366)
def gold_holiday(d):
    """Days gold doesn't trade: Christmas Day, New Year's Day and Good Friday."""
    if (d.month, d.day) in ((12, 25), (1, 1)): return True
    y = d.year; g = y % 19; c = y // 100; h = (c - c // 4 - (8 * c + 13) // 25 + 19 * g + 15) % 30
    i = h - h // 28 * (1 - 29 // (h + 1) * ((21 - g) // 11)); j = (y + y // 4 + i + 2 - c + c // 4) % 7; k = i - j       # Easter Sunday
    m = 3 + (k + 40) // 44; easter = dt.date(y, m, k + 28 - 31 * (m // 4)); return d == easter - dt.timedelta(days=2)

def scheduled_closed(ts, source=''):
    ny=dt.datetime.fromtimestamp(ts,ZoneInfo("America/New_York"))
    wd,h=ny.weekday(),ny.hour
    if source.lower().startswith("oanda"):
        day, clock=ny.date(),ny.time()
        if wd==5 or (wd==6 and clock<OANDA_GOLD_OPEN) or (wd==4 and clock>=OANDA_GOLD_CLOSE):
            return True
        if wd<4 and OANDA_GOLD_EARLY_CLOSES.get(day,OANDA_GOLD_CLOSE)<=clock<OANDA_GOLD_OPEN:
            return True
        # Preserve established full-day holidays, including the preceding evening.
        return ((gold_holiday(day) and clock<OANDA_GOLD_OPEN) or
                (gold_holiday(day+dt.timedelta(days=1)) and clock>=OANDA_GOLD_EARLY_CLOSES.get(day,OANDA_GOLD_CLOSE)))
    # Do not apply OANDA-specific closures to other providers.
    return wd==5 or (wd==6 and h<18) or (wd==4 and h>=17) or (wd<4 and h==17)

def validated_snapshot(source,quote,minutes,daily,now):
    if not quote or not quote.get("streaming") or quote.get("status")!="STREAMING":
        return None
    try:
        ts=float(quote["timestamp"]); px=float(quote["price"])
        if not (math.isfinite(ts) and math.isfinite(px) and px>0 and -3<=now-ts<=15):
            return None
    except (KeyError,TypeError,ValueError,OverflowError):
        return None
    c1=closed_minutes(minutes,now)
    if len(c1)<1000 or not 0<=now-(c1[-1]["time"]+60)<=75:
        return None
    end=c1[-1]["time"]
    recent=[b["time"] for b in c1[-60:]]
    # Only scheduled closure minutes may be absent; all trading minutes must exist.
    observed=set(recent)
    # Every missing open minute in the recent window matters, including across a scheduled closure.
    if end-recent[0]>4*86400 or any(t not in observed and not scheduled_closed(t,source)
            for t in range(recent[0],end+60,60)):
        return None
    c5=complete_fives(c1)
    if len(c5)<200:
        return None
    return {"source":source,"quote":dict(quote),"minutes":c1,"fives":c5,
            "daily":list(daily or []),"observed_at":now,"bar_close":end+60}

def select_snapshot(broker,primary,now):
    """OANDA-only paper observation, native stream or explicitly proven same-source cache."""
    b=broker.snapshot(now)
    if b["fresh"]:
        q={**b["quote"],"status":"STREAMING","streaming":True}
        result=validated_snapshot("OANDA practice",q,
            [x for x in broker.history.get(1,[]) if x.get("complete") is True],
            [x for x in broker.history.get(1440,[]) if x.get("complete") is True],now)
        if result:
            return result
    # The same provider's scanner cache may be used if its provenance is
    # explicit. Never label an OANDA cache as Twelve Data, or substitute a
    # different provider during an OANDA interruption.
    if isinstance(primary,dict) and primary.get("provider")=="oanda" and (primary.get("quote") or {}).get("provider")=="oanda":
        return validated_snapshot("OANDA practice",primary.get("quote"),primary.get("minutes"),
                                  primary.get("daily") or [],now)
    return None

def public_status():
    return dict(STATE)

async def loop(S):
    """Use the actual agent algorithms with one immutable per-cycle observation.
    Paper results never affect live votes, outcomes, strategy selection or alerts.
    """
    import asyncio, agents as A, smc as SM, intel as IN, council as CO
    from desk_accountability import usable_intel,calendar_block
    from strong_policy import timing_block,strong_review
    from signal_tracking import evaluate
    global CURRENT
    last_key=None; last_report=0
    while True:
        try:
            now=time.time()
            if not A.market_status()[0]:
                CURRENT=None
                STATE.update(state="market closed",source=None)
            else:
                primary=None
                if A.LAST.get("source")=="spot" and not A.LAST.get("err") and now-A.LAST.get("at",0)<=180:
                    primary={"provider":A.LAST.get("provider"),"quote":S.shared_quote(),
                             "minutes":A.LAST.get("c1") or [],"daily":A.LAST.get("daily") or []}
                # Snapshot refresh is lightweight; strategy analysis only runs on a new closed minute.
                CURRENT=select_snapshot(S.BROKER,primary,now)
                if CURRENT is None:
                    STATE.update(state="waiting for fresh quote and closed same-source history",source=None,
                                 quote_age_s=None)
                    last_key=None
                else:
                    snap=CURRENT
                    key=(snap["source"],snap["bar_close"])
                    STATE.update(state="fresh shared observation",source=snap["source"],
                        quote_age_s=round(now-snap["quote"]["timestamp"],2),
                        closed_minute_age_s=round(now-snap["bar_close"],2),
                        history_minutes=len(snap["minutes"]))
                    if key!=last_key:
                        c,c1=snap["fives"],snap["minutes"]
                        st=A.get_settings(S)
                        context=usable_intel(A.INTEL,A.EVIDENCE_STAMPS,now)
                        # Never inherit technical observations from a different provider.
                        for k in ("structure","liquidity","smc","atlas","regime"):
                            context.pop(k,None)
                        structure,liquidity,smc,regime=await asyncio.to_thread(
                            lambda:(SM.structure(c,getattr(S.BROKER,"history",None)),SM.liquidity(c),SM.smc(c),CO.regime(c)))
                        context.update(structure=structure,liquidity=liquidity,smc=smc,regime=regime)
                        if len(snap["daily"])>=201:
                            context["atlas"]=await asyncio.to_thread(IN.atlas_scan,c,snap["daily"])
                            closes=[x["close"] for x in snap["daily"][-200:]]
                            daily_above=closes[-1]>sum(closes)/len(closes)
                        else:
                            daily_above=None
                        candidates=await asyncio.to_thread(A.scan_candidates,c,c1,st.get("by_session") or {},
                            st.get("dropped") or {},st.get("entry_mode") or {},set(),now)
                        # Recheck the live observation after asynchronous calculations.
                        stamp=time.time()
                        current=select_snapshot(S.BROKER,primary,stamp)
                        if not current or current["source"]!=snap["source"] or current["bar_close"]!=snap["bar_close"]:
                            await asyncio.sleep(1)
                            continue
                        CURRENT=current
                        news_block=calendar_block(A.NEWS,stamp)
                        fresh_news=A.NEWS if not news_block else {}
                        approved=0; rejected=0
                        for sig in candidates:
                            reason=A.hedge(S,sig,st) or news_block or timing_block(sig,c1,stamp,current["quote"],S.ZONE_PCT)
                            score,parts=A.quant_score(sig,c,daily_above,context,fresh_news)
                            votes=CO.collect(sig,{"intel":context,"news":fresh_news,"risk_block":reason,
                                "score":score,"parts":parts,"reg":regime,"vault_ok":A.vault_ok(sig["strat"]),
                                "row":next((x for x in ((st.get("leaderboard") or {}).get("rows") or []) if x["strategy"]==sig["strat"]),None)})
                            verdict=CO.decide(sig,votes,regime,st.get("agent_accuracy") or {})
                            review=strong_review(sig,votes,verdict,score,st["min_score"])
                            approved+=int(review["approved"])
                            rejected+=int(not review["approved"])
                        # Compare existing open paper calls without modifying their source-pinned outcomes.
                        with S.db() as con:
                            rows=[dict(x) for x in con.execute("SELECT * FROM signals WHERE status IN ('OPEN','TP1')")]
                        outcomes=[evaluate(x,c1,stamp) for x in rows]
                        roles=["listener","structure","liquidity","smc","regime","manager"]
                        if candidates: roles.extend(("analyst","risk","head"))
                        if "atlas" in context: roles.append("atlas")
                        STATE.pop("error_type",None)
                        STATE.update(last_analysis_at=stamp,source=snap["source"],evaluated_roles=roles,
                            candidates=len(candidates),paper_gate_passes=approved,paper_gate_rejections=rejected,
                            open_calls_observed=len(outcomes),hypothetical_transitions=sum(bool(x.get("status")) for x in outcomes),
                            calendar="clear" if not news_block else "blocked or unavailable",
                            min_score=st["min_score"],publication="disabled for alternative observation")
                        for role in ("structure","liquidity","smc","regime"):
                            S.record_transfer("listener",role,"Shared paper observation: fresh same-source closed candles analyzed","paper_market_data")
                        if "atlas" in context:
                            S.record_transfer("listener","atlas","Shared paper observation: broker daily and intraday levels evaluated","paper_market_data")
                        if candidates:
                            S.record_transfer("analyst","head",f"Paper-only candidate review: {len(candidates)} evaluated; no alerts published","paper_market_data")
                        last_key=key
            if time.time()-last_report>=30:
                import json
                print("HAZWAY_SHARED_MARKET_DATA",json.dumps(public_status()),flush=True)
                last_report=time.time()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            CURRENT=None
            STATE.update(state="observation error",source=None,error_type=type(exc).__name__)
            print("HAZWAY_SHARED_MARKET_DATA",__import__("json").dumps(public_status()),flush=True)
        await asyncio.sleep(1 if STATE.get("state")!="observation error" else 10)
