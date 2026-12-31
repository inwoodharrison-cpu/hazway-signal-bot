"""Conservative live publication guard; scores are not win probabilities."""
import math

TECHNICAL = {'structure', 'liquidity', 'smc', 'atlas', 'confluence'}
LOCATION = {'liquidity', 'smc', 'atlas'}
MAX_SIGNAL_AGE = 150
# How far past the entry (as a share of the stop distance) a paper setup may still be taken.
# Tested on nine months of 1m spot gold: about twice the trades, better after spread in both periods.
CHASE_PCT = 0.30

def chase_limit(sig, pct=CHASE_PCT):
    e, sl = float(sig['entry']), float(sig['sl'])
    return round(e + (1 if sig['side']=='BUY' else -1) * abs(e-sl) * pct, 2)

def rebase_to_market(sig, quote):
    """If price has run past the entry but is inside the allowance, take it from the real price:
    same stop, targets at the same R multiples. Otherwise return the signal unchanged."""
    try:
        px=float(quote['price']); e,sl,t1,t2=(float(sig[k]) for k in ('entry','sl','tp1','tp2')); lim=float(sig['chase_limit'])
    except (KeyError,TypeError,ValueError): return sig
    s=1 if sig['side']=='BUY' else -1
    if not (math.isfinite(px) and 0 < s*(px-e) <= s*(lim-e)): return sig
    old=s*(e-sl); new=s*(px-sl); px=round(px,2)
    return {**sig,'entry':px,'tp1':round(px+s*(s*(t1-e)/old)*new,2),'tp2':round(px+s*(s*(t2-e)/old)*new,2),
            'risk_pips':round(new/.1,1),'chased_from':e}

def confirmed_at(sig):
    return int(sig['time']) + (60 if str(sig['tf']) == '1' else 300)

def closed_minutes(candles, now):
    """Canonical closed OHLC; conflicting completed observations are a gap, not a choice."""
    out, conflicts = {}, set()
    for b in candles or []:
        try:
            if not isinstance(b,dict) or b.get('complete') is False: continue
            if isinstance(b['time'],bool): continue
            raw = float(b['time'])
            if not math.isfinite(raw) or raw % 60: continue
            t = int(raw)
            o,h,l,c = (float(b[k]) for k in ('open','high','low','close'))
            if t+60 > now or not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h: continue
            row = dict(time=t,open=o,high=h,low=l,close=c)
            if t in out and out[t] != row:
                conflicts.add(t)
            out[t] = row
        except (KeyError, TypeError, ValueError, OverflowError): continue
    return [out[t] for t in sorted(out) if t not in conflicts]

def complete_fives(minutes):
    groups = {}
    for b in minutes:
        groups.setdefault(b['time']//300*300,[]).append(b)
    return [dict(time=t,open=xs[0]['open'],high=max(b['high'] for b in xs),low=min(b['low'] for b in xs),close=xs[-1]['close']) for t,xs in sorted(groups.items()) if [b['time'] for b in xs]==list(range(t,t+300,60))]

def timing_block(sig, minutes, now, quote, zone_pct, *, max_signal_age=MAX_SIGNAL_AGE):
    """Original entry gate: strict 2-target geometry and original confirmation."""
    return _timing_block(sig, minutes, now, quote, zone_pct, max_signal_age=max_signal_age)


def _timing_block(sig, minutes, now, quote, zone_pct, *, max_signal_age=MAX_SIGNAL_AGE, allow_single=False, fill_bar=None):
    # Signal timestamps use the start of the final constituent bar (1m or 5m).
    # Do not confuse a higher-timeframe bucket start with this timestamp.
    try:
        tf = int(str(sig['tf']))
        if tf not in (1, 5, 15, 60) or sig['side'] not in ('BUY', 'SELL'):
            return 'invalid candidate timeframe or direction'
        raw_time = float(sig['time'])
        t = confirmed_at(sig)
        e, sl, tp, tp2 = (float(sig[k]) for k in ('entry','sl','tp1','tp2'))
        now, zone_pct = float(now), float(zone_pct)
        if not all(math.isfinite(x) for x in (raw_time, now, zone_pct, e, sl, tp, tp2)):
            return 'invalid candidate or clock'
        if raw_time != int(raw_time) or t % (tf*60):
            return 'misaligned confirmation candle'
        buy = sig['side'] == 'BUY'
        valid = (0 < sl < e < tp < tp2 if buy else 0 < tp2 < tp < e < sl)
        if allow_single and tp == tp2:
            valid = (0 < sl < e < tp if buy else 0 < tp < e < sl)
        if not valid:
            return 'invalid stop or target geometry'
        if fill_bar is not None:
            from paper_v2 import PULLBACK_WINDOW
            if not isinstance(fill_bar,int) or fill_bar%60 or not t<=fill_bar<t+PULLBACK_WINDOW:
                return 'invalid committed limit fill'
            t,tf=fill_bar+60,1
    except (KeyError, TypeError, ValueError, OverflowError):
        return 'invalid candidate or clock'
    if not 0<=now-t<=max_signal_age: return 'confirmation unclosed or expired'
    if not isinstance(quote, dict) or quote.get('status')!='STREAMING' or not quote.get('streaming'):
        return 'live spot quote unavailable'
    try:
        ts=float(quote.get('timestamp',0)); px=float(quote.get('price') or 0)
    except (TypeError, ValueError, OverflowError):
        return 'live spot quote malformed'
    if not math.isfinite(px) or px<=0 or not math.isfinite(ts) or not -3<=now-ts<=15 or ts<t:
        return 'live spot quote stale or predates confirmation'
    rows=closed_minutes(minutes,now)
    if not rows or rows[-1]['time']+60<t: return 'confirmed spot history unavailable'
    confirmation=[b['time'] for b in rows if t-tf*60<=b['time']<t]
    if confirmation!=list(range(t-tf*60,t,60)):
        return 'confirmation candle data incomplete'
    if fill_bar is not None:
        # Revalidate the committed fill minute; do not notify a trade that
        # might already have stopped/targeted in that same OHLC bucket.
        from paper_v2 import FILL_THROUGH
        b=next(b for b in rows if b['time']==fill_bar)
        if not (b['low']<=e-FILL_THROUGH if buy else b['high']>=e+FILL_THROUGH):
            return 'committed limit fill evidence unavailable'
        if ((b['low']<=sl or b['high']>=tp) if buy else (b['high']>=sl or b['low']<=tp)):
            return 'stop or TP1 already touched in fill minute'
    end=rows[-1]['time']+60
    post=[b for b in rows if b['time']>=t]
    if [b['time'] for b in post]!=list(range(t,end,60)) or now-end>75: return 'post-confirmation candle data incomplete'
    if any((b['low']<=sl or b['high']>=tp) if buy else (b['high']>=sl or b['low']<=tp) for b in post): return 'stop or TP1 already touched'
    width=abs(e-sl)*min(.25,max(0,zone_pct))
    lo,hi=(e-width,e) if buy else (e,e+width)
    try: lim=float(sig.get('chase_limit'))
    except (TypeError, ValueError): lim=None
    # Original signal chase allowance is not the committed limit.
    if fill_bar is None and lim is not None and math.isfinite(lim):
        if buy: hi=max(hi,lim)
        else: lo=min(lo,lim)
    if not lo<=px<=hi: return 'price outside original entry zone'
    return None


def published_timing_block(row, minutes, now, quote, zone_pct):
    """Delivery-only guard for a committed OPEN signal, not an entry authority.

    Limit fills use the persisted ledger publication minute and admission
    version. Equal targets are valid only for stored explicit single/eod exits.
    Returns (reason, age) for consistent Telegram/phone delivery diagnostics.
    """
    import json
    import datetime as dt
    try:
        if not row or row["status"]!="OPEN":
            return "committed paper entry no longer open", None
        sig=json.loads(row["raw"])
        plan=sig.get("paper_v2") or {}
        fill=None
        if plan.get("pending"):
            from paper_v2 import FILL_VERSION
            if sig.get("pending_fill_version")!=FILL_VERSION:
                return "committed fill evidence unavailable", None
            stamp=dt.datetime.fromisoformat(row["received"])
            if stamp.tzinfo is None: return "invalid committed fill timestamp",None
            unix=stamp.timestamp()
            fill=int(unix)//60*60
            if unix!=fill+59: return "invalid committed fill timestamp",None
        age=max(0,now-(fill+60 if fill is not None else confirmed_at(sig)))
        allow_single=plan.get("exit") in ("single","eod")
        if allow_single and float(sig["tp1"])!=float(sig["tp2"]):
            return "invalid committed single-exit geometry",age
        return _timing_block(sig,minutes,now,quote,zone_pct,allow_single=allow_single,fill_bar=fill),age
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError):
        return "committed entry evidence unavailable",None

def strong_review(sig,votes,decision,score,min_score):
    side=sig['side']; technical={v['agent'] for v in votes if v['agent'] in TECHNICAL and v['dir']==side and v['conf']>=55 and not v['veto']}
    against={v['agent'] for v in votes if v['agent'] in TECHNICAL and v['dir'] in ('BUY','SELL') and v['dir']!=side and v['conf']>=55}
    reasons=[]
    if decision.get('verdict')!='TAKE' or decision.get('support',0)<80: reasons.append('strong council approval required (80% support)')
    if any(v.get('veto') for v in votes) or not any(v['agent']=='risk' and not v['veto'] for v in votes): reasons.append('risk or specialist veto / missing approval')
    if score<max(6,min_score): reasons.append('quant score below strong threshold')
    if len(technical)<2 or not technical & LOCATION: reasons.append('need two agreeing technical specialists, including entry location')
    if against: reasons.append('opposing technical evidence: '+', '.join(sorted(against)))
    return {'approved':not reasons,'reasons':reasons,'technical':sorted(technical),'opposition':sorted(against),'support':decision.get('support',0),'score':score}


def timing_study(sig, minutes, now, quote, zone_pct):
    """Advisory timing-only comparison; never authorizes publication."""
    return {str(age): {"block": timing_block(sig, minutes, now, quote, zone_pct, max_signal_age=age)} for age in (150, 180, 300)}
