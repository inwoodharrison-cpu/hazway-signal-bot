import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intermarket as IM

T0 = 1_700_000_000 // 300 * 300

def ser(slope, n=400, noise=0.0004, start=100.0, t0=T0):
    c, p = [], start
    for i in range(n):
        p *= 1 + slope + noise * (1 if i % 2 else -1)
        c.append(p)
    return IM.Series([t0 + 300 * i for i in range(n)], c)

def now_of(s): return s.t[-1] + 300 + 20

def world(silver, dxy, plat=0.0, eur=0.0, jpy=0.0):
    return {"silver": ser(silver), "dxy": ser(dxy), "platinum": ser(plat), "eurusd": ser(eur), "usdjpy": ser(jpy)}

def test_buy_confirmed_when_silver_up_and_dollar_down():
    w = world(.0006, -.0006, .0006, .0006, -.0006); now = now_of(w["silver"])
    a = IM.evaluate("BUY", IM.read_all(w, now))
    assert a["grade"] == "CONFIRMED" and a["support"] == 9 and a["oppose"] == 0

def test_sell_is_not_confirmed_by_the_same_world():
    w = world(.0006, -.0006, .0006, .0006, -.0006); now = now_of(w["silver"])
    a = IM.evaluate("SELL", IM.read_all(w, now))
    assert a["grade"] == "DIVERGENT" and a["support"] == 0

def test_silver_must_agree():
    w = world(0.0, -.0006, .0006, .0006, -.0006); now = now_of(w["silver"])
    assert IM.evaluate("BUY", IM.read_all(w, now))["grade"] != "CONFIRMED"

def test_one_market_against_is_allowed_two_big_ones_are_not():
    w = world(.0006, -.0006, -.0006, .0006, -.0006); now = now_of(w["silver"])
    assert IM.evaluate("BUY", IM.read_all(w, now))["grade"] == "CONFIRMED"      # only platinum (1 point) disagrees
    w = world(.0006, .0006, .0006, .0006, -.0006); now = now_of(w["silver"])
    assert IM.evaluate("BUY", IM.read_all(w, now))["grade"] == "MIXED"           # dollar (3 points) disagrees

def test_stale_or_missing_data_is_unknown_never_guessed():
    s = ser(.0006); late = s.t[-1] + 300 + 20 * 60
    assert IM.direction(s, late)["dir"] is None and IM.direction(None, late)["dir"] is None
    a = IM.evaluate("BUY", IM.read_all({"silver": s}, now_of(s)))
    assert a["status"]["dxy"] == "unknown" and a["grade"] != "CONFIRMED"

def test_bar_in_progress_is_never_read():
    s = ser(.0006); now = s.t[-1] + 10              # last bar has not closed yet
    full = IM.direction(s, now)
    cut = IM.Series(s.t[:-1], s.c[:-1])
    assert full == IM.direction(cut, now)

def test_vote_and_assess_use_only_what_is_given():
    w = world(.0006, -.0006, .0006, .0006, -.0006); now = now_of(w["silver"])
    v = IM.vote({"side": "BUY"}, None, now, w)
    assert v and v["agent"] == "intermarket" and v["dir"] == "BUY" and v["veto"] is False
    assert IM.vote({"side": "SELL"}, None, now, w) is None
    assert IM.assess("BUY", None, now, {}) is None

def test_gold_silver_divergence_is_flagged():
    w = world(-.0006, 0.0); now = now_of(w["silver"])
    reads = IM.read_all(w, now)
    assert IM.evaluate("BUY", reads, {"dir": 1})["divergence"]

def test_board_is_side_neutral_and_never_raises():
    w = world(.0006, -.0006, .0006, .0006, -.0006); now = now_of(w["silver"])
    b = IM.board(now, w)
    assert b["lean"] == "BUY" and {m["key"] for m in b["markets"]} == set(IM.MARKETS)
    assert IM.board(now, None)["markets"] is not None

def test_refresh_survives_a_failed_download():
    IM.STATE.update(at=0, attempt=0, ok=False)
    def boom(now): raise RuntimeError("x")
    assert IM.refresh(now=1e9, force=True, fetcher=boom) is False
    ok = IM.refresh(now=1e9 + 5000, force=True, fetcher=lambda n: {"silver": {T0: 1.0, T0 + 300: 1.1}, "dxy": {}})
    assert ok and IM.STATE["missing"] and "silver" in IM.STATE["series"]


class _TS:
    def __init__(self, ts): self.ts = ts
    def timestamp(self): return self.ts

class _T:
    def __init__(self, ts, bid, ask): self.timestamp, self.bid, self.ask = _TS(ts), bid, ask

def test_live_tick_is_used_only_when_fresh_and_sane():
    IM.LIVE.clear()
    s = ser(.0006); now = now_of(s)
    assert IM.ingest_tick("silver", now - 5, 100.0, 100.02, now)
    assert not IM.ingest_tick("silver", now + 60, 100.0, 100.02, now)        # from the future
    assert not IM.ingest_tick("silver", now - 1, 100.0, 105.0, now)          # absurd spread
    assert not IM.ingest_tick("silver", now - 20, 100.0, 100.02, now)        # older than what we hold
    live = IM.LIVE["silver"]
    assert IM.direction(s, now, live)["basis"] == "live tick"
    assert IM.direction(s, now + 200, live)["basis"] == "closed 5m bar"      # quote has aged out: back to closed bars
    assert IM.feed_status("silver", now, True)["state"] == "LIVE"
    assert IM.feed_status("silver", now + 120, True)["state"] == "RECENT"
    assert IM.feed_status("silver", now + 900, True)["state"] == "STALE"
    assert IM.feed_status("silver", now + 900, False)["state"] == "CLOSED"
    assert IM.feed_status("dxy", now)["state"] == "NO DATA"
    IM.LIVE.clear()

def test_live_price_moves_the_read_ahead_of_the_bar():
    IM.LIVE.clear()
    s = ser(0.0, noise=0.0002); now = now_of(s)
    assert IM.direction(s, now)["dir"] == 0
    IM.ingest_tick("silver", now - 2, s.c[-1] * 1.01, s.c[-1] * 1.0101, now)      # +1% in the forming bar
    assert IM.direction(s, now, IM.LIVE["silver"])["dir"] == 1
    IM.LIVE.clear()

def test_poll_ticks_keeps_going_when_one_market_fails():
    IM.LIVE.clear(); now = 1_800_000_000
    def getter(sym, n):
        if sym == "XAG-USD": raise RuntimeError("down")
        return _T(now - 3, 10.0, 10.01)
    assert IM.poll_ticks(now, getter) == len(IM.MARKETS) - 1 and "silver" not in IM.LIVE and "dxy" in IM.LIVE
    IM.LIVE.clear()

def test_refresh_tops_up_instead_of_redownloading():
    IM.STATE.update(at=0, attempt=0, ok=False, maps={}, series={})
    calls = []
    def f(n, hours=None):
        calls.append(hours); return {"silver": {T0 + 300 * (len(calls) + i): 1.0 + i for i in range(3)}}
    IM.refresh(now=T0 + 10000, force=True, fetcher=f); IM.refresh(now=T0 + 10100, force=True, fetcher=f)
    assert calls == [None, IM.TOP_UP_HOURS] and len(IM.STATE["maps"]["silver"]) > 3
