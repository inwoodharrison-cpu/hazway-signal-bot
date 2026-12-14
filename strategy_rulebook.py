"""Candidate shared strategy rulebook. Not a validated trading edge."""
RULES = {
    "liquidity reversal": "Sweep a known level, reclaim and confirm a directional structure shift.",
    "order block rejection": "Valid zone, touch, rejection and renewed structure; a touch alone is insufficient.",
    "trend continuation": "Trend alignment, pullback and renewed directional momentum; no mandatory sweep.",
    "breakout": "Decisive close beyond a known level, no chase.",
    "breakout and retest": "Confirmed break, retest holds, then directional resumption.",
    "FVG continuation": "Valid imbalance reaction and directional confirmation.",
    "support/resistance bounce": "Meaningful level, rejection and supporting structure.",
    "mean reversion": "Overextension, directional reaction and room to target.",
}
FAMILIES = (
    ("Hazway SDP","liquidity reversal"), ("Prev-day high/low sweep","liquidity reversal"),
    ("Liquidity sweep","liquidity reversal"), ("Sweep into S/D zone","liquidity reversal"),
    ("S/D zone rejection","order block rejection"), ("OB reaction","order block rejection"),
    ("MACD trend","trend continuation"), ("EMA pullback","trend continuation"),
    ("Donchian breakout","breakout"), ("Bollinger squeeze","breakout"),
    ("Asia breakout","breakout"), ("NY opening range","breakout"),
    ("Key zone bounce","support/resistance bounce"), ("RSI(2) reversion","mean reversion"),
)
def family_of(name):
    return next((v for k,v in FAMILIES if name.startswith(k)),None)

def review(strat,sig,bars,now):
    """Additional confirmation gate, not a substitute for the originating detector.
    bars are closed entry-timeframe bars; do not infer a sweep from MACD.
    """
    family=family_of(strat)
    report={"family":family,"required":RULES.get(family),"evidence":[],"reason":None}
    def block(reason):
        report["reason"]=reason
        return report
    if family is None:return block("unclassified setup")
    if sig.get("side") not in ("BUY","SELL"):return block("invalid side")
    tf=int(sig["tf"]); interval=60 if tf==1 else 300
    # The higher-TF detector stamps the final underlying 5m candle open.
    t=int(sig["time"])
    rows=[x for x in bars if x["time"]<=t and x["time"]+interval<=now]
    if len(rows)<15 or rows[-1]["time"]!=t:return block("missing closed confirmation candle")
    b=rows[-1]; prev=rows[-4:-1]; mean=sum(x["high"]-x["low"] for x in rows[-15:-1])/14
    sign=1 if sig["side"]=="BUY" else -1
    if mean<=0:return block("insufficient directional range")
    directional=sign*(b["close"]-b["open"])>=.25*mean
    level=max(x["high"] for x in prev) if sign==1 else min(x["low"] for x in prev)
    structure=sign*(b["close"]-level)>0
    if family in ("trend continuation","breakout"):
        if not directional or not structure:return block("no decisive fresh directional break; possible consolidation")
        report["evidence"].append("closed directional break of recent 3-bar range")
    else:
        # Detector-specific conditions remain authoritative; this is an extra
        # directional-candle check, not independent proof of a sweep or zone.
        if not directional:return block("no directional confirmation candle")
        report["evidence"].append("closed directional reaction")
    report["evidence"].append("originating strategy candidate; source-specific evidence still required")
    return report
