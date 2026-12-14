"""Deterministic paper-mode checks of the live pipeline pieces.

Runs in CI and once per deploy inside production. Never touches the trade
ledger, Telegram or any provider: all prices here are synthetic.
"""
import datetime as dt


def _minutes(end, n, px, step=0.0):
    out = []
    for i in range(n):
        t = end - (n - i) * 60
        p = px + step * i
        out.append(dict(time=t, open=p, high=p + .05, low=p - .05, close=p, complete=True))
    return out


class _Fake:
    def __init__(self, now, px, fresh=True, env="practice"):
        self.environment = env
        self.history = {1: _minutes(now - now % 60, 1100, px), 1440: [], 5: []}
        self._fresh, self._px, self._now = fresh, px, now

    def snapshot(self, now=None):
        q = {"price": self._px, "timestamp": self._now, "received_at": self._now, "seq": 1}
        return {"fresh": self._fresh, "quote": q if self._fresh else None, "state": "x", "bars": {}}

    def forming_bars(self, now=None):
        return {}


def failover(now=1_800_000_000.0):
    from market_feed import FeedManager
    oanda, dukas = _Fake(now, 2600.0), _Fake(now, 2600.4)
    fm = FeedManager(oanda, dukas)
    a = fm.select(now)
    assert a and a["provider"] == "oanda" and a["minutes"][-1]["close"] == 2600.0
    oanda._fresh = False
    b = fm.select(now)
    assert b and b["provider"] == "dukascopy" and b["minutes"][-1]["close"] == 2600.4   # no splicing
    assert fm.failovers == 1 and fm.events[0]["to"] == "dukascopy"
    dukas._fresh = False
    assert fm.select(now) is None
    fm.td_refused("You have run out of API credits for the day.", now)
    assert not fm.td_allowed(now) and fm.td_allowed((int(now) // 86400 + 1) * 86400 + 61)
    oanda._fresh = True
    c = fm.select(now)
    assert c["provider"] == "oanda" and fm.failovers == 2
    return 6


def score_floor():
    from strong_policy import strong_review
    votes = [{"agent": "risk", "dir": "BUY", "conf": 70, "veto": False},
             {"agent": "liquidity", "dir": "BUY", "conf": 70, "veto": False},
             {"agent": "structure", "dir": "BUY", "conf": 70, "veto": False}]
    take = {"verdict": "TAKE", "support": 90}
    sig = {"side": "BUY"}
    assert strong_review(sig, votes, take, 8, 8)["approved"]
    assert not strong_review(sig, votes, take, 7, 8)["approved"]
    import agents
    assert agents.DEFAULTS["min_score"] == 8
    return 2


def lifecycle():
    """A paper BUY: publication minute, TP1, then TP2, and a SELL that stops out."""
    from signal_tracking import evaluate, VERSION
    t0 = 1_800_000_000 - 1_800_000_000 % 60
    recv = dt.datetime.fromtimestamp(t0 + 10, dt.timezone.utc).isoformat()
    buy = {"received": recv, "side": "BUY", "entry": 2600.0, "sl": 2596.0, "tp1": 2608.0, "tp2": 2612.0,
           "status": "OPEN", "tracking_version": VERSION, "upd_bar": None}
    bars = [dict(time=t0, open=2600, high=2600.5, low=2599.5, close=2600),
            dict(time=t0 + 60, open=2600, high=2608.2, low=2599.8, close=2607),
            dict(time=t0 + 120, open=2607, high=2612.5, low=2606.5, close=2612)]
    r = evaluate(buy, bars[:2], t0 + 121)
    assert r["status"] == "TP1", r
    buy.update(status="TP1", upd_bar=r["bar"])
    r = evaluate(buy, bars, t0 + 181)
    assert r["status"] == "TP2", r
    sell = {**buy, "side": "SELL", "sl": 2604.0, "tp1": 2592.0, "tp2": 2588.0, "status": "OPEN", "upd_bar": None}
    bars2 = [dict(time=t0, open=2600, high=2600.5, low=2599.5, close=2600),
             dict(time=t0 + 60, open=2600, high=2604.5, low=2599.8, close=2604)]
    assert evaluate(sell, bars2, t0 + 121)["status"] == "SL"
    return 3


def timing():
    from strong_policy import timing_block
    conf = 1_800_000_000 - 1_800_000_000 % 300     # 5m candle closed at `conf`
    now = conf + 80
    end = now - now % 60
    mins = _minutes(end, 30, 2600.0)
    t = conf - 300
    sig = {"tf": "5", "side": "BUY", "time": t, "entry": 2600.0, "sl": 2596.0, "tp1": 2608.0, "tp2": 2612.0}
    q = {"status": "STREAMING", "streaming": True, "timestamp": now - 1, "price": 2599.8}
    assert timing_block(sig, mins, now, q, .25) is None
    assert timing_block(sig, mins, now, {**q, "timestamp": now - 30}, .25) == "live spot quote stale or predates confirmation"
    assert timing_block(sig, mins, now, {**q, "price": 2603}, .25) == "price outside original entry zone"
    return 3


def dukascopy_parse():
    from dukascopy_feed import DukascopyFeed
    d = DukascopyFeed()
    assert d.ingest_tick(1000, 2600.0, 2600.4, 1001) and d.snapshot(1001)["quote"]["price"] == 2600.2
    assert not d.ingest_tick(980, 2600.0, 2600.4, 1001)            # stale
    assert not d.ingest_tick(1002, 2600.0, 2590.0, 1002)           # crossed
    bids = [(600, 1, 2, .5, 1.5), (660, 1.5, 2, 1, 1.8)]
    asks = [(600, 1.2, 2.2, .7, 1.7), (660, 1.7, 2.2, 1.2, 2.0)]
    assert d.merge(1, bids, asks, 700)
    h = d.history[1]
    assert h[0]["complete"] and not h[1]["complete"] and abs(h[0]["close"] - 1.6) < 1e-9
    return 4


def run():
    return {"failover": failover(), "score_floor": score_floor(), "lifecycle": lifecycle(),
            "timing": timing(), "dukascopy": dukascopy_parse()}
