"""External XAUUSD signal research. Never publishes or executes trades.

Input CSV: channel,message_id,published_utc,side,entry,sl,tp1,order_type,evidence
Optional: source_url,reported_r,entry_high.
Only evidence=original_verified is accepted (original message and timestamp checked).
Market orders are replayed at the next full minute's opening quote, not advertised entry.
Limit/stop orders use a single entry price. Range orders require separate modelling.
Dukascopy BID candles + fixed illustrative spread, not historical ask ticks.
"""
import argparse, csv, datetime as dt, json, math
from collections import Counter, defaultdict

UTC = dt.timezone.utc

def load_rows(rows):
    accepted, excluded, seen = [], Counter(), set()
    for row in rows:
        try:
            if row.get("evidence","").strip().lower()!="original_verified":
                excluded["original unverified/edited"]+=1; continue
            if row.get("symbol","XAUUSD").upper().replace("/","").replace("-","")!="XAUUSD":
                excluded["other symbol"]+=1; continue
            channel=row["channel"].strip().lower().lstrip("@")
            message_id=row["message_id"].strip()
            if not channel or not message_id: raise ValueError("missing identity")
            stamp=dt.datetime.fromisoformat(row["published_utc"].replace("Z","+00:00"))
            if stamp.tzinfo is None: raise ValueError("timezone required")
            t=int(stamp.timestamp())
            side=row["side"].strip().upper()
            kind=row["order_type"].strip().lower()
            e,sl,tp=(float(row[k]) for k in ("entry","sl","tp1"))
            if not all(math.isfinite(v) and v>0 for v in (e,sl,tp)): raise ValueError("price")
            if side not in ("BUY","SELL") or not (sl<e<tp if side=="BUY" else tp<e<sl): raise ValueError("geometry")
            if kind not in ("market","limit","stop"): raise ValueError("order type")
            if row.get("entry_high") and float(row["entry_high"])!=e:
                excluded["range order unsupported"]+=1; continue
            key=(channel,message_id)
            if key in seen: excluded["duplicate message"]+=1; continue
            seen.add(key)
            accepted.append(dict(channel=channel,message_id=message_id,time=t,side=side,
                entry=e,sl=sl,tp1=tp,order_type=kind,source_url=row.get("source_url",""),
                reported_r=row.get("reported_r","")))
        except (KeyError,ValueError,TypeError,OverflowError):
            excluded["invalid row"]+=1
    return accepted,dict(excluded)

def replay(signal,candles,spread=.25,expiry_minutes=60,hold_minutes=1440):
    """TP1-only research comparison; ambiguous OHLC order is never credited."""
    from bisect import bisect_left
    if not math.isfinite(spread) or spread<0: raise ValueError("spread")
    t=signal["time"]; start=(t//60+1)*60
    buy=signal["side"]=="BUY"; entry=signal["entry"]; stop=signal["sl"]; target=signal["tp1"]
    kind=signal["order_type"]; fill=None; fill_time=None; last=None
    def done(status,r=None): return {"status":status,"R":r,"fill":fill,"fill_time":fill_time}
    for i in range(bisect_left(candles,start,key=lambda b:b["time"]),len(candles)):
        b=candles[i]
        ts=b["time"]
        if ts<start: continue
        if last is None and ts!=start:return done("missing data")
        if last is not None and ts-last!=60:return done("missing data")
        last=ts
        if fill is None and ts>=start+60*expiry_minutes:return done("unfilled")
        if fill_time is not None and ts>=fill_time+60*hold_minutes:return done("timeout")
        o,h,l,c=(float(b[k]) for k in ("open","high","low","close"))
        if not all(math.isfinite(v) for v in (o,h,l,c)) or not 0<l<=min(o,c)<=max(o,c)<=h:return done("invalid candle")
        new=False; at_open=False
        if fill is None:
            eo,eh,el=(o+spread,h+spread,l+spread) if buy else (o,h,l)
            if kind=="market":fill=eo;at_open=True
            elif (kind=="limit" and buy) or (kind=="stop" and not buy):
                if eo<=entry:fill=eo;at_open=True
                elif el<=entry:fill=entry
            else:
                if eo>=entry:fill=eo;at_open=True
                elif eh>=entry:fill=entry
            if fill is None:continue
            fill_time=ts;new=True
            if not (stop<fill<target if buy else target<fill<stop):return done("invalid fill")
        # Close longs on bid; close shorts on synthetic ask.
        xo,xh,xl=(o,h,l) if buy else (o+spread,h+spread,l+spread)
        hit_sl=xl<=stop if buy else xh>=stop
        hit_tp=xh>=target if buy else xl<=target
        risk=abs(fill-stop)
        if new and not at_open and (hit_sl or hit_tp):return done("ambiguous fill bar")
        if hit_sl and hit_tp:return done("ambiguous exit bar")
        if hit_sl:
            exit_px=min(xo,stop) if buy else max(xo,stop)
            return done("SL",-abs(fill-exit_px)/risk)
        if hit_tp:return done("TP1",abs(target-fill)/risk)
    return done("pending" if fill is None else "open")

def compare(rows,candles,spread=.25):
    """Research report grouped by channel; no live ranking or strategy selection."""
    accepted,excluded=load_rows(rows)
    candles=sorted(candles,key=lambda b:b["time"])
    trades=[{**s,**replay(s,candles,spread)} for s in accepted]
    grouped=defaultdict(list)
    for t in trades:grouped[t["channel"]].append(t)
    report={}
    for ch,ts in grouped.items():
        rs=[t["R"] for t in ts if t["R"] is not None]
        gp=sum(r for r in rs if r>0);gl=-sum(r for r in rs if r<0)
        report[ch]={"signals":len(ts),"closed":len(rs),"wins":sum(r>0 for r in rs),
                    "net_R":round(sum(rs),3),"win_rate":sum(r>0 for r in rs)/len(rs) if rs else None,
                    "profit_factor":gp/gl if gl else None,"outcomes":dict(Counter(t["status"] for t in ts))}
    return {"mode":"research only; TP1; BID + fixed spread; not broker execution","spread":spread,
            "excluded":excluded,"channels":report,"trades":trades}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv");p.add_argument("--candles",help="JSON list of 1m bid OHLC, UTC epoch seconds")
    p.add_argument("--cache-dir",default=".research-cache");p.add_argument("--spread",type=float,default=.25)
    p.add_argument("--out",default="external_research.json");a=p.parse_args()
    with open(a.csv,newline="",encoding="utf-8-sig") as f:rows=list(csv.DictReader(f))
    valid,_=load_rows(rows)
    if a.candles:
        with open(a.candles) as f:candles=json.load(f)
    elif valid:
        import feeds
        start=dt.datetime.fromtimestamp(min(r["time"] for r in valid),UTC)
        end=min(dt.datetime.now(UTC),dt.datetime.fromtimestamp(max(r["time"] for r in valid)+91000,UTC))
        candles=feeds.spot_range(start,end,1,a.cache_dir)
    else:candles=[]
    # Never use an unfinished minute.
    now=int(dt.datetime.now(UTC).timestamp())
    candles=[b for b in candles if b["time"]+60<=now]
    with open(a.out,"w") as f:json.dump(compare(rows,candles,a.spread),f,indent=2,allow_nan=False)

if __name__=="__main__":main()
