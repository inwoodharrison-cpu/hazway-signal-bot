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


# ── OANDA as the first source ──────────────────────────────────
def _iso(t):
    import datetime as dt
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace("+00:00", ".000000000Z")

def _candles(t0, closes, complete=True):
    return {"candles": [{"time": _iso(t0 + 300 * i), "complete": complete if i < len(closes) - 1 or complete else False,
                         "mid": {"o": c, "h": c * 1.0001, "l": c * .9999, "c": c}} for i, c in enumerate(closes)]}

PAIR0 = {"XAG_USD": 42.0, "XPT_USD": 1300.0, "EUR_USD": 1.0664, "USD_JPY": 161.87, "GBP_USD": 1.2764, "USD_CAD": 1.4428, "USD_SEK": 10.55, "USD_CHF": .8695}

def fake_oanda(n=80, drop=()):
    calls = []
    def getter(path, params):
        calls.append(path)
        pair = path.split("/")[2]
        if pair in drop: return {"candles": []}
        return _candles(T0, [PAIR0[pair] * (1 + .0001 * i) for i in range(n)])
    return getter, calls

def test_dxy_formula_matches_the_real_index_closely():
    px = {"EUR_USD": 1.066415, "USD_JPY": 161.8725, "GBP_USD": 1.27636, "USD_CAD": 1.44281, "USD_SEK": 10.55152, "USD_CHF": .869535}
    assert abs(IM.dxy_value(px) - 106.1465) < 0.5
    assert IM.dxy_value({"EUR_USD": 1.0}) is None
    px2 = dict(px, EUR_USD=px["EUR_USD"] * 1.01)
    assert IM.dxy_value(px2) < IM.dxy_value(px)                                # a stronger euro means a weaker dollar

def test_oanda_candles_only_complete_sane_bars():
    p = _candles(T0, [100, 101, 102], complete=True); p["candles"][-1]["complete"] = False
    p["candles"][0]["mid"]["h"] = 90                                            # impossible bar
    assert IM._oanda_closes(p) == {T0 + 300: 101}

def test_oanda_fetch_builds_all_five_markets_including_the_dollar():
    g, calls = fake_oanda()
    out = IM.oanda_fetch(T0, {k: 80 for k in IM.MARKETS}, g)
    assert set(out) == set(IM.MARKETS) and all(len(v) == 80 for v in out.values())
    assert len(calls) == len(set(calls)) == 8                                   # eight instruments, each asked once
    assert out["dxy"][T0] > 0

def test_refresh_prefers_oanda_and_labels_the_source():
    IM.STATE.update(at=0, attempt=0, ok=False, maps={}, series={}, src={}, oanda_bad_until=0)
    g, _ = fake_oanda()
    IM.refresh(now=T0 + 80 * 300, force=True, fetcher=lambda n, hours=None: IM.fetch(n, hours=hours, oanda_getter=g, duka=lambda *a, **k: (_ for _ in ()).throw(AssertionError("Dukascopy used"))))
    assert IM.STATE["ok"] and set(IM.STATE["src"].values()) == {"OANDA"} and set(IM.STATE["series"]) == set(IM.MARKETS)

def test_a_market_oanda_lacks_falls_back_to_dukascopy_alone():
    IM.STATE.update(at=0, attempt=0, ok=False, maps={}, series={}, src={}, oanda_bad_until=0)
    g, _ = fake_oanda(drop=("XPT_USD",))
    duka = lambda keys, now, days=None, hours=None: {k: {T0 + 300 * i: 1300.0 + i for i in range(80)} for k in keys}
    IM.refresh(now=T0 + 80 * 300, force=True, fetcher=lambda n, hours=None: IM.fetch(n, hours=hours, oanda_getter=g, duka=duka))
    assert IM.STATE["src"]["platinum"] == "Dukascopy" and IM.STATE["src"]["silver"] == "OANDA"

def test_oanda_failure_backs_off_and_dukascopy_covers():
    IM.STATE.update(at=0, attempt=0, ok=False, maps={}, series={}, src={}, oanda_bad_until=0, oanda_err=None)
    def bad(path, params): raise RuntimeError("401")
    duka = lambda keys, now, days=None, hours=None: {k: {T0 + 300 * i: 50.0 + i for i in range(80)} for k in keys}
    IM.refresh(now=T0 + 80 * 300, force=True, fetcher=lambda n, hours=None: IM.fetch(n, hours=hours, oanda_getter=bad, duka=duka))
    assert set(IM.STATE["src"].values()) == {"Dukascopy"} and IM.STATE["oanda_err"] == "RuntimeError" and IM.STATE["oanda_bad_until"] > T0

def test_a_source_switch_rebuilds_that_markets_history_never_splices():
    IM.STATE.update(at=0, attempt=0, ok=True, maps={"silver": {T0 + 300 * i: 40.0 for i in range(100)}}, series={}, src={"silver": "Dukascopy"})
    seen = {}
    def f(n, hours=None):
        IM.STATE["src_new"] = {"silver": "OANDA"}; return {"silver": {T0 + 300 * 200: 42.0}}
    IM.refresh(now=T0 + 90000, force=True, fetcher=f)
    assert list(IM.STATE["maps"]["silver"]) == [T0 + 300 * 200] and IM.STATE["src"]["silver"] == "OANDA"

def test_oanda_quotes_one_call_and_dollar_from_six_pairs():
    now = 1_800_000_000
    prices = [{"instrument": p, "status": "tradeable", "time": _iso(now - 2), "bids": [{"price": str(v)}], "asks": [{"price": str(v * 1.00005)}]} for p, v in PAIR0.items()]
    calls = []
    def g(path, params): calls.append((path, params)); return {"prices": prices}
    q = IM.oanda_quotes(now, g, ("root", "tok", "ACC"))
    assert len(calls) == 1 and set(q) == set(IM.MARKETS) and 100 < q["dxy"][1] < 112
    prices[3]["status"] = "non-tradeable"                                          # USD_JPY halted: the dollar can't be built, yen is dropped
    q = IM.oanda_quotes(now, g, ("root", "tok", "ACC"))
    assert "usdjpy" not in q and "dxy" not in q and "silver" in q

def test_poll_ticks_uses_oanda_for_oanda_markets_and_dukascopy_for_the_rest():
    IM.LIVE.clear(); now = 1_800_000_000
    IM.STATE["src"] = {"silver": "OANDA", "dxy": "OANDA", "eurusd": "OANDA", "usdjpy": "OANDA", "platinum": "Dukascopy"}
    prices = [{"instrument": p, "status": "tradeable", "time": _iso(now - 2), "bids": [{"price": str(v)}], "asks": [{"price": str(v * 1.00005)}]} for p, v in PAIR0.items()]
    n = IM.poll_ticks(now, lambda sym, t: _T(now - 3, 1300.0, 1300.5), oanda_getter=lambda path, params: {"prices": prices})
    assert n == 5 and IM.LIVE["silver"]["src"] == "OANDA" and IM.LIVE["platinum"]["src"] == "Dukascopy"
    IM.LIVE.clear(); IM.STATE["src"] = {}


def test_one_missing_oanda_instrument_does_not_lose_the_rest_but_total_failure_raises():
    def g(path, params):
        if "XPT" in path: raise RuntimeError("400")
        return _candles(T0, [PAIR0[path.split("/")[2]]] * 80)
    out = IM.oanda_fetch(T0, {k: 80 for k in IM.MARKETS}, g)
    assert out["platinum"] == {} and out["silver"]
    try:
        IM.oanda_fetch(T0, {"silver": 80}, lambda p, q: (_ for _ in ()).throw(RuntimeError("401")))
        assert False
    except RuntimeError:
        pass
