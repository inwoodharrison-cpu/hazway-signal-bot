"""Run a bounded XAU/USD historical research check without importing the trading server."""
import argparse,datetime as dt,json
import dukascopy_python as D
from agents import quant_score
from broad_paper_replay import replay
from strong_policy import closed_minutes

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--start",required=True)
    p.add_argument("--end",required=True)
    p.add_argument("--budget",type=int,default=240)
    p.add_argument("--grade-end")
    args=p.parse_args()
    start=dt.datetime.fromisoformat(args.start)
    end=dt.datetime.fromisoformat(args.end)
    grade_end=dt.datetime.fromisoformat(args.grade_end) if args.grade_end else end
    if start.tzinfo is None or end.tzinfo is None or grade_end.tzinfo is None or not start<end<=grade_end<=dt.datetime.now(dt.timezone.utc):
        raise ValueError("Specify a completed UTC window")
    bars=D.fetch_candles("XAU-USD",1,D.TimeUnit.MINUTE,D.OfferSide.BID,start-dt.timedelta(days=7),grade_end)
    rows=closed_minutes([dict(time=int(b.timestamp.timestamp()),open=float(b.open),high=float(b.high),low=float(b.low),close=float(b.close)) for b in bars],grade_end.timestamp())
    a,b=int(start.timestamp()),int(end.timestamp())
    actual=sum(a<=x["time"]<b for x in rows)
    expected=(b-a)//60
    print("HISTORY_COVERAGE",json.dumps({"received":actual,"expected":expected,"warmup":len(rows)-actual}),flush=True)
    if actual!=expected or len(rows)-actual<1000:
        raise RuntimeError("Insufficient XAU/USD history coverage; no performance claim")
    # Historical armed configuration is not available in CI. Study only candidate
    # outcomes and gates, not actual rejected-by-session counts.
    out=replay(rows,a,b,{"before_session":False,"settings":{},"selection_unknown":True},quant_score,budget_s=args.budget,grade_end=int(grade_end.timestamp()))
    summary={k:v for k,v in out.items() if k not in ("cases","groups","strategies_checked")}
    summary["strategies_checked_count"]=len(out["strategies_checked"])
    summary["groups"]={k:v for k,v in out["groups"].items() if k in ("all","technical_gate_held","technical_gate_eligible") or k.startswith(("score:","threshold:","session:","rejection:"))}
    summary["historical_configuration"]="unavailable; no actual armed-selection claim"
    print("HISTORICAL_RESEARCH",json.dumps(summary,allow_nan=False,default=str),flush=True)
    with open("hazway-research-result.json","w") as f: json.dump(out,f,allow_nan=False,default=str)
    if not out["strategies_checked"] or out["errors"] or out["budget_exhausted"]: raise RuntimeError("Historical strategy errors or no scan coverage")

if __name__=="__main__":
    main()
