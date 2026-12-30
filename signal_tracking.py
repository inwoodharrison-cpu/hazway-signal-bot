"""Conservative, versioned paper-call price tracking; not broker fills."""
import datetime as dt
import math
import time
from strong_policy import closed_minutes
LEGACY_VERSION="post-publication-minute-v1"
VERSION="post-publication-minute-mid-v2"
CONTINUATION_VERSION="post-publication-minute-mid-v2-legacy-prefix"
FOLLOW_VERSIONS=(VERSION,LEGACY_VERSION,CONTINUATION_VERSION)
# Owner rule: once a call is 80 pips (8.00 on XAUUSD) in profit, its stop moves to entry.
BE_TRIGGER=8.0
# Only minutes from deployment onward can arm the rule, so nothing is closed retroactively.
BE_ACTIVE_FROM=1797533400
import json as _json, os as _os

def be80_on():
    """The 80-pip rule is off by default: the tested plans don't use it. Set HAZWAY_BE80=1 to restore it."""
    return _os.getenv("HAZWAY_BE80","0")=="1"

def _plan(signal):
    try: return (_json.loads(signal.get("raw") or "{}").get("paper_v2")) or {}
    except (ValueError, TypeError, AttributeError): return {}

def transition_version(signal):
    """MID-only version for freshly verified paths, not carried legacy prefixes.

    Continue an existing verified TP1/cursor/BE, but distinguish the outcome of
    a partly legacy path from a fully current MID tracking record. An existing
    limit fill lacking the contiguous MID admission version is also a legacy
    prefix. No historical row is rewritten or re-certified.
    """
    v=signal.get("tracking_version")
    if v==CONTINUATION_VERSION:
        return v
    if v!=VERSION and (signal.get("be80_bar") is not None or
                       (v==LEGACY_VERSION and (signal.get("status")=="TP1" or signal.get("upd_bar") is not None))):
        return CONTINUATION_VERSION
    try:
        raw=_json.loads(signal.get("raw") or "{}")
        if raw.get("paper_v2",{}).get("pending"):
            from paper_v2 import FILL_VERSION
            if raw.get("pending_fill_version")!=FILL_VERSION:
                return CONTINUATION_VERSION
    except (TypeError,ValueError,AttributeError):
        return CONTINUATION_VERSION
    return VERSION


def _eod(signal):
    if _plan(signal).get("exit")!="eod": return None
    from paper_v2 import eod_for
    try:
        t0=dt.datetime.fromisoformat(signal["received"])
        if t0.tzinfo is None: t0=t0.replace(tzinfo=dt.timezone.utc)
        return eod_for(int(t0.timestamp())//60*60+60)
    except (KeyError, ValueError, TypeError): return None

def evaluate(signal, minutes, now, settled=frozenset()):
    """Return one transition or an explicit unresolved reason. No pre-call extrema.

    Minutes while gold is closed are skipped. `settled` holds minutes the history
    provider has confirmed contain no candle (holidays, tickless minutes)."""
    from agents import trading_bar
    received=dt.datetime.fromisoformat(signal["received"])
    if received.tzinfo is None: received=received.replace(tzinfo=dt.timezone.utc)
    t0=received.timestamp()
    first=(int(t0)//60+1)*60
    old=signal["status"]
    verified=signal.get("tracking_version") in FOLLOW_VERSIONS
    if old=="TP1" and not verified:
        return {"state":"legacy_tp1_unverified"}
    by={b["time"]:b for b in closed_minutes(minutes,now)}
    if not by: return {"state":"waiting_for_spot"}
    last=max(by)
    if last<first: return {"state":"waiting_for_closed_minute"}
    buy=signal["side"]=="BUY"
    stop=signal["entry"] if old=="TP1" else signal["sl"]
    def touched(b):
        return (b["low"]<=stop or b["high"]>=signal["tp1"]) if buy else (b["high"]>=stop or b["low"]<=signal["tp1"])
    start=first
    armed=signal.get("be80_bar")
    if verified and signal.get("upd_bar") is not None:
        start=max(first,int(signal["upd_bar"])+60)
    else:
        initial=by.get(first-60)
        if initial is None:
            if trading_bar(first-60) and first-60 not in settled: return {"state":"missing_publication_minute","missing_minute":first-60}
        elif touched(initial): return {"state":"ambiguous_publication_minute"}
    for ts in range(start,last+1,60):
        if not trading_bar(ts): continue
        b=by.get(ts)
        if b is None:
            if ts in settled: continue
            return {"state":"data_gap","missing_minute":ts}
        hit_sl=b["low"]<=stop if buy else b["high"]>=stop
        hit_tp1=b["high"]>=signal["tp1"] if buy else b["low"]<=signal["tp1"]
        hit_tp2=b["high"]>=signal["tp2"] if buy else b["low"]<=signal["tp2"]
        if old=="OPEN" and armed is not None and ts>armed and (b["low"]<=signal["entry"] if buy else b["high"]>=signal["entry"]):
            return {"state":"modelled_transition","status":"BE0","bar":ts,"be80_bar":armed}
        if hit_sl: new="BE" if old=="TP1" else "SL"
        elif hit_tp2: new="TP2"
        elif hit_tp1 and old=="OPEN": new="TP1"
        else:
            # Armed on this minute, enforced from the next: order inside a candle is unknown.
            eod=_eod(signal)
            if eod and old=="OPEN" and ts+60>=eod:
                risk=abs(signal["entry"]-signal["sl"])
                r=(b["close"]-signal["entry"])/risk*(1 if buy else -1)
                return {"state":"modelled_transition","status":"EOD","bar":ts,"r_out":round(r,4)}
            gain=b["high"]-signal["entry"] if buy else signal["entry"]-b["low"]
            if be80_on() and old=="OPEN" and armed is None and ts>=BE_ACTIVE_FROM and round(gain,6)>=BE_TRIGGER: armed=ts
            continue
        return {"state":"modelled_transition","status":new,"bar":ts}
    return {"state":"monitoring","last_closed_minute":last,"be80_bar":armed}

TERMINAL=("SL","BE","BE0","TP2","EOD")
RESULT_VERSION="signal-stored-plan-result-audit-v2-mid-path"
MODEL_COST=.25

def model_result(row,now):
    """Read-only level-outcome model, not a new settlement or live-fill model.

    Use stored geometry, not today's strategy configuration. Preserve legacy
    rows but do not infer a new outcome from their status. The existing
    tracker models target/stop touches; half-off is the documented distinct
    two-target model, and equal targets are a single full exit.
    """
    if row.get("tracking_version")!=VERSION:return None,"legacy"
    if row.get("tracking_state")!="modelled_transition":return None,"unverified_transition"
    try:
        t=dt.datetime.fromisoformat(row["received"])
        if t.tzinfo is None:t=t.replace(tzinfo=dt.timezone.utc)
        received=t.timestamp()
        bar=row["upd_bar"]; state=row["status"]; side=row["side"]
        if type(bar) is not int or bar%60 or bar+60>now:return None,"invalid_settlement_clock"
        raw=_json.loads(row["raw"] or "{}")
        p=raw.get("paper_v2") or {}
        if not isinstance(p,dict):return None,"invalid_exit_plan"
        # The pre-existing pending-fill path records same-minute stop at the
        # modeled limit fill minute; do not treat other same-minute outcomes
        # as post-publication evidence.
        if bar<(int(received)//60+1)*60:
            if not (state=="SL" and p.get("pending") is True and bar==int(received)//60*60):
                return None,"invalid_settlement_clock"
        if side not in ("BUY","SELL"):return None,"invalid_geometry"
        e,sl,t1,t2,risk_pips=(row[k] for k in ("entry","sl","tp1","tp2","risk_pips"))
        if not all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in (e,sl,t1,t2,risk_pips)):
            return None,"invalid_geometry"
        sign=1 if side=="BUY" else -1
        risk=sign*(e-sl); a=sign*(t1-e); b=sign*(t2-e)
        if not 0<risk or not 0<a<=b or abs(risk*10-risk_pips)>.11:return None,"invalid_geometry"
        if p.get("pending"):
            from paper_v2 import FILL_VERSION
            if raw.get("pending_fill_version")!=FILL_VERSION:return None,"legacy_pending_fill_basis"
        mode=p.get("exit")
        if mode not in (None,"part","single","eod"):return None,"invalid_exit_plan"
        single=(a==b)
        if (mode in ("single","eod") and not single) or (mode=="part" and single):return None,"invalid_exit_plan"
        if state=="SL":gross=-1.
        elif state=="BE0":gross=0.
        elif state=="TP2":gross=b/risk if single else (a+b)/(2*risk)
        elif state=="BE" and not single:gross=a/(2*risk)
        elif state=="EOD" and mode=="eod":
            gross=row.get("r_out")
            if type(gross) not in (int,float) or not math.isfinite(gross):return None,"missing_eod_model_r"
        else:return None,"invalid_exit_state"
        return round(gross-MODEL_COST/risk,6),None
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError):
        return None,"invalid_stored_evidence"

def tp1_audit(rows,now):
    """Recent recorded price-level TP1 evidence; never a broker win guarantee.
    Separate the planned target (varies by strategy) from exact 200-pip plans.
    Open pre-TP1 is pending, not a loss or a resolved win. No legacy recertification.
    """
    from collections import defaultdict
    def bucket():return {"hits":0,"misses":0,"pending":0,"unverified":0}
    all_rows=bucket();exact=bucket();band=bucket();groups=defaultdict(lambda:{"all":bucket(),"exact_200":bucket(),"band_100_130":bucket()})
    for row in rows:
        try:
            raw=_json.loads(row.get("raw") or "{}")
            name=str(raw.get("strat") or row.get("setup") or "Unattributed")[:100]
        except (TypeError,ValueError,AttributeError):name="Unattributed"
        group=groups[name];state=row.get("status");dist=None
        try:
            side=1 if row.get("side")=="BUY" else -1 if row.get("side")=="SELL" else 0
            e,sl,t1,t2=(row[k] for k in ("entry","sl","tp1","tp2"))
            valid=side and all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (e,sl,t1,t2)) and side*(e-sl)>0 and 0<side*(t1-e)<=side*(t2-e)
            if valid:dist=round(side*(t1-e)/.1,5)
        except (KeyError,TypeError,ValueError):valid=False
        key="unverified"
        if valid and row.get("tracking_version")==VERSION:
            if state in TERMINAL:
                value,reason=model_result(row,now)
                if reason is None:
                    key="hits" if state in ("BE","TP2") else "misses"
            elif state=="OPEN":
                key="pending"
            elif state=="TP1":
                # A current verified partial can prove TP1 even while the
                # runner is open; require the same settlement-clock geometry.
                try:
                    received=dt.datetime.fromisoformat(row["received"])
                    if received.tzinfo is None:received=received.replace(tzinfo=dt.timezone.utc)
                    bar=row["upd_bar"]
                    if type(bar) is int and bar%60==0 and (int(received.timestamp())//60+1)*60<=bar and bar+60<=now and row.get("tracking_state") in ("modelled_transition","monitoring"):
                        key="hits"
                except (ValueError,TypeError,KeyError):pass
        all_rows[key]+=1;group["all"][key]+=1
        if dist==200:
            exact[key]+=1;group["exact_200"][key]+=1
        if dist is not None and 100<=dist<=130:
            band[key]+=1;group["band_100_130"][key]+=1
    def stats(x):
        n=x["hits"]+x["misses"];eligible=n+x["pending"]
        return {**x,"resolved_tp1":n,"hit_rate":round(x["hits"]/n,4) if n else None,
                "including_pending_lower_bound":round(x["hits"]/eligible,4) if eligible else None}
    return {"scope":"Recent 200 Gold Signal Bot rows. Current native MID verified level-touch paths only; not actual fills, all-market Auto, or independent strategy validation. Open pre-target, legacy and unverified rows are separate.",
            "target_pips":200,"target_range_pips":[100,130],"all_planned":stats(all_rows),"exact_200":stats(exact),"band_100_130":stats(band),
            "strategies":[{"strategy":k,"all_planned":stats(v["all"]),"exact_200":stats(v["exact_200"]),"band_100_130":stats(v["band_100_130"])} for k,v in sorted(groups.items())]}

def summary(con,now=None):
    stamp=time.time() if now is None else now
    has_setup=any(r[1]=="setup" for r in con.execute("PRAGMA table_info(signals)"))
    rows=[dict(r) for r in con.execute("SELECT id,status,received,side,entry,sl,tp1,tp2,risk_pips,raw,upd_bar,r_out,tracking_version,tracking_state"+(",setup" if has_setup else ",NULL AS setup")+" FROM signals ORDER BY id DESC LIMIT 200")]
    verified=[r for r in rows if r["tracking_version"]==VERSION]
    resolved=[r for r in verified if r["status"] in TERMINAL]
    legacy=sum(r["status"] in TERMINAL and r["tracking_version"]!=VERSION for r in rows)
    values=[]; exclusions={}
    for row in resolved:
        value,reason=model_result(row,stamp)
        if reason:exclusions[reason]=exclusions.get(reason,0)+1
        else:values.append(value)
    audit={"version":RESULT_VERSION,"scope":"Recent 200 Gold Signal Bot calls only. Current native OANDA MID tracking, contiguous MID pending-fill paths, stored levels and fixed illustrative 0.25 price-unit cost; not actual fills, account GBP, portfolio or independent profitability. Old v1 basis and continued legacy prefixes excluded, not rewritten.",
           "recent_rows":len(rows),"current_closed":len(resolved),"legacy_closed":legacy,
           "v1_unknown_basis_closed":sum(r["status"] in TERMINAL and r["tracking_version"]==LEGACY_VERSION for r in rows),
           "legacy_prefix_continuation_closed":sum(r["status"] in TERMINAL and r["tracking_version"]==CONTINUATION_VERSION for r in rows),"classifiable":len(values),
           "unclassified":len(resolved)-len(values),"exclusions":exclusions,
           "modeled_net_R":round(sum(values),4) if values else None,
           "modeled_win_rate":round(sum(v>0 for v in values)/len(values),4) if values else None}
    return {"version":VERSION,"scope":"Paper native OANDA MID price-level outcomes only; assumed entry, stop-first OHLC ordering; not broker execution. Legacy basis and carried partials are not re-certified.",
            "recent_verified_closed":len(resolved),"recent_legacy_closed":legacy,
            "recent_verified_tp2":sum(r["status"]=="TP2" for r in resolved),
            "modeled_result_audit":audit,"tp1_audit":tp1_audit(rows,stamp),
            "open_review":[{k:r[k] for k in ("id","status","tracking_version","tracking_state")} for r in rows if r["status"] in ("OPEN","TP1")]}
