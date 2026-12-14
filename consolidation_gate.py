"""Closed-candle consolidation gate, candidate thresholds for replay testing."""
import math


def evaluate(bars, side):
    """Use 20 bars before the decision candle; optionally recognize a recent break/retest."""
    if side not in ('BUY', 'SELL') or len(bars) < 24:
        return {'allow': False, 'reason': 'insufficient evidence'}
    rows = bars[-24:]
    for i, b in enumerate(rows):
        try:
            o,h,l,c = (float(b[k]) for k in ('open','high','low','close'))
            if not all(math.isfinite(v) for v in (o,h,l,c)) or not l <= min(o,c) <= max(o,c) <= h:
                return {'allow': False, 'reason': 'invalid candles'}
            if i and b['time']-rows[i-1]['time'] != rows[1]['time']-rows[0]['time']:
                return {'allow': False, 'reason': 'missing candles'}
            if i and b['time'] <= rows[i-1]['time']:
                return {'allow': False, 'reason': 'unordered candles'}
        except (ValueError,TypeError,KeyError):
            return {'allow': False, 'reason': 'invalid candles'}
    def range_of(xs):
        hi=max(b['high'] for b in xs); lo=min(b['low'] for b in xs)
        atr=sum(b['high']-b['low'] for b in xs)/len(xs)
        travel=sum(abs(b['close']-a['close']) for a,b in zip(xs,xs[1:]))
        eff=abs(xs[-1]['close']-xs[0]['close'])/travel if travel else 0
        return lo,hi,atr,atr>0 and hi-lo<=6*atr and eff<=.30
    sign=1 if side=='BUY' else -1
    current=rows[-1]
    def directional(b,atr):
        return sign*(b['close']-b['open'])>=.30*atr
    def broke(b,lo,hi,atr):
        return directional(b,atr) and sign*(b['close']-(hi if sign==1 else lo))>=.10*atr
    for j in range(20,23):
        lo,hi,atr,ranging=range_of(rows[j-20:j])
        if not ranging or not broke(rows[j],lo,hi,atr): continue
        level=hi if sign==1 else lo
        since=rows[j+1:]
        held=all(sign*(b['close']-level)>=0 for b in since)
        touched=any((b['low']<=level+.15*atr if sign==1 else b['high']>=level-.15*atr) for b in since)
        if held and touched and directional(current,atr) and sign*(current['close']-level)>=.10*atr:
            return {'allow':True,'reason':'confirmed breakout retest','low':lo,'high':hi}
    lo,hi,atr,ranging=range_of(rows[-21:-1]); width=hi-lo
    if atr<=0 or width<=0:return {'allow':False,'reason':'flat or invalid range'}
    if not ranging:return {'allow':True,'reason':'not classified as consolidation'}
    if broke(current,lo,hi,atr):return {'allow':True,'reason':'confirmed directional breakout','low':lo,'high':hi}
    edge=lo if sign==1 else hi
    near=current['low']<=lo+.20*width if sign==1 else current['high']>=hi-.20*width
    reclaim=sign*(current['close']-edge)>=.15*width
    inside=lo<=current['close']<=hi
    if near and reclaim and inside and directional(current,atr):
        return {'allow':True,'reason':'confirmed range-edge reaction','low':lo,'high':hi}
    return {'allow':False,'reason':'unconfirmed entry inside/around consolidation','low':lo,'high':hi}
