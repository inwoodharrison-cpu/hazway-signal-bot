"""Causal liquidity-sweep entry guard for closed candles, never future bars."""
LOOKBACK = 12

def sweep_at(rows, i):
    """Failed breakout beyond a recent high/low, then close back inside."""
    if i < LOOKBACK: return None
    prior=rows[i-LOOKBACK:i]
    _,o,h,l,c=rows[i][:5]
    high=max(r[2] for r in prior); low=min(r[3] for r in prior)
    margin=max(.1,.05*sum(r[2]-r[3] for r in prior)/LOOKBACK)
    up=h>=high+margin and c<high
    down=l<=low-margin and c>low
    if not up and not down: return None
    return dict(side=None if up and down else "SELL" if up else "BUY",
                high=h,low=l,level=None if up and down else high if up else low,
                time=rows[i][0])

def state(bars, side, now, tf=5):
    """Only a recent sweep affects entry. Opposite-side reversal must have
    a subsequent closed follow-through; a restored breakout clears the hold."""
    rows=[r for r in bars if r[0]+60*tf<=now]
    if len(rows)<=LOOKBACK or now-rows[-1][0]-tf*60>tf*60: return None,None
    end=len(rows)-1
    for i in range(end,max(LOOKBACK-1,end-2),-1):
        sw=sweep_at(rows,i)
        if not sw: continue
        if not sw["side"]: return "Two-sided liquidity sweep; wait for direction",None
        after=rows[i+1:]
        reversal=sw["side"]
        # For a failed upward breakout, a later actual close back above the
        # swept level clears the old event (vice versa for a downward sweep).
        if after and (after[-1][4]>sw["level"] if reversal=="SELL" else after[-1][4]<sw["level"]):
            return None,None
        if side!=reversal: return "Failed breakout / liquidity sweep; avoid chasing wick",None
        if after and (after[-1][4]<sw["low"] if reversal=="SELL" else after[-1][4]>sw["high"]):
            return None,sw
        return "Liquidity sweep; wait for opposite closed follow-through",None
    return None,None

def hold(bars,side,now,mid=None):
    history=bars.get(5,[])
    reason,_=state(history,side,now,5)
    # A closed sweep/reclaim is already a valid opposite-side context for an
    # independently confirmed gold strategy. Do not impose the experimental
    # next-candle research rule on every existing entry (it blocked winners).
    if reason and not reason.startswith("Liquidity sweep; wait for opposite"): return reason
    closed=[r for r in history if r[0]+300<=now]
    if mid is None or len(closed)<LOOKBACK+1 or now-closed[-1][0]-300>300: return None
    last=closed[-1]
    prior=closed[-LOOKBACK:]
    high=max(r[2] for r in prior); low=min(r[3] for r in prior)
    # An intrabar first poke beyond recent liquidity is not yet a breakout.
    # Do not chase it until a candle closes through.
    if side=="BUY" and mid>high+.1 and last[4]<=max(r[2] for r in closed[-LOOKBACK-1:-1]): return "Unconfirmed high break; possible liquidity sweep"
    if side=="SELL" and mid<low-.1 and last[4]>=min(r[3] for r in closed[-LOOKBACK-1:-1]): return "Unconfirmed low break; possible liquidity sweep"
    return None
