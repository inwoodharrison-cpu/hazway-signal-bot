"""Conservative live publication guard; scores are not win probabilities."""
import math

TECHNICAL = {'structure', 'liquidity', 'smc', 'atlas'}
LOCATION = {'liquidity', 'smc', 'atlas'}
MAX_SIGNAL_AGE = 150

def confirmed_at(sig):
    return int(sig['time']) + (60 if str(sig['tf']) == '1' else 300)

def closed_minutes(candles, now):
    out = {}
    for b in candles or []:
        try:
            t = int(b['time'])
            o,h,l,c = (float(b[k]) for k in ('open','high','low','close'))
            if t % 60 or t+60 > now or not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h: continue
            out[t] = dict(time=t,open=o,high=h,low=l,close=c)
        except (KeyError, TypeError, ValueError, OverflowError): continue
    return [out[t] for t in sorted(out)]

def complete_fives(minutes):
    groups = {}
    for b in minutes:
        groups.setdefault(b['time']//300*300,[]).append(b)
    return [dict(time=t,open=xs[0]['open'],high=max(b['high'] for b in xs),low=min(b['low'] for b in xs),close=xs[-1]['close']) for t,xs in sorted(groups.items()) if [b['time'] for b in xs]==list(range(t,t+300,60))]

def timing_block(sig, minutes, now, quote, zone_pct):
    t=confirmed_at(sig)
    if not 0<=now-t<=MAX_SIGNAL_AGE: return 'confirmation unclosed or expired'
    if quote.get('status')!='STREAMING' or not quote.get('streaming'): return 'live spot quote unavailable'
    ts=float(quote.get('timestamp',0)); px=float(quote.get('price') or 0)
    if not math.isfinite(px) or px<=0 or not -3<=now-ts<=15 or ts<t: return 'live spot quote stale or predates confirmation'
    rows=closed_minutes(minutes,now)
    if not rows or rows[-1]['time']+60<t: return 'confirmed spot history unavailable'
    end=rows[-1]['time']+60
    post=[b for b in rows if b['time']>=t]
    if [b['time'] for b in post]!=list(range(t,end,60)) or now-end>75: return 'post-confirmation candle data incomplete'
    buy=sig['side']=='BUY'; e,sl,tp=(float(sig[k]) for k in ('entry','sl','tp1'))
    if any((b['low']<=sl or b['high']>=tp) if buy else (b['high']>=sl or b['low']<=tp) for b in post): return 'stop or TP1 already touched'
    width=abs(e-sl)*min(.25,max(0,float(zone_pct)))
    lo,hi=(e-width,e) if buy else (e,e+width)
    if not lo<=px<=hi: return 'price outside original entry zone'
    return None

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
