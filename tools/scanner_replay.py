"""Run the scanner on saved real candles as if it were an earlier moment. For checking the page and the rules; never used live.

Spreads are ASSUMED here (a typical share of each market's hourly range) because history has no bid/ask. Live scans never do this.
"""
import copy
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import engine as E

SPREAD_ATR = {"FX MAJORS": .03, "FX CROSSES": .06, "METALS": .04, "INDICES": .03, "CRYPTO": .02, "ENERGY": .05, "BONDS & SOFTS": .09}


def as_of(markets, t):
    out = {}
    for s, m in markets.items():
        m = copy.copy(m)
        m.bars = {tf: [b for b in rows if b[0] + tf * 60 <= t] for tf, rows in m.bars.items()}
        if not m.bars.get(15) or len(m.bars.get(60) or []) < 20: continue
        px, h = m.bars[15][-1][4], E.atr(m.bars[60]) * SPREAD_ATR[m.group] / 2
        stale = t - m.bars[15][-1][0] > 3 * 3600
        m.quote = {"bid": px - h, "ask": px + h, "mid": px, "ts": t, "tradeable": not stale}
        m.source = "replay" if m.source == "yahoo" else m.source
        out[s] = m
    return out


def load(path):
    with open(path, "rb") as f: return pickle.load(f)
