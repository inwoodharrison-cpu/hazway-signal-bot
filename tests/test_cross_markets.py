import json, math, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cross_markets as CM, paper_lineup as PL, strategies as SG

def _bars(t0, n, drop=()):
    return {k: {t0 + 300 * i: (100.0 + i, 10.0 + i) for i in range(n) if i not in drop} for k in CM.SYMBOLS}

def _c(t0, n):
    return [{"time": t0 + 300 * i, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5} for i in range(n)]

def test_enrich_aligns_by_bar_start():
    t0 = 1_700_000_000 // 300 * 300
    e = CM.enrich(_c(t0, 5), _bars(t0, 5))
    assert e[3]["dxy"] == 103.0 and e[3]["vol"] == 13.0 and e[3]["xag"] == 103.0

def test_gap_is_filled_briefly_then_nan_and_never_from_the_future():
    t0 = 1_700_000_000 // 300 * 300
    bars = _bars(t0, 12, drop=(5, 6, 7, 8, 9))
    e = CM.enrich(_c(t0, 12), bars)
    assert e[5]["dxy"] == 104.0 and e[7]["dxy"] == 104.0       # last known value, up to 3 bars
    assert math.isnan(e[8]["dxy"]) and math.isnan(e[9]["dxy"])                              # longer gap: unknown
    assert e[10]["dxy"] == 110.0

def test_enrich_never_raises_and_input_untouched():
    c = _c(1_700_000_000, 3)
    assert all(math.isnan(x["dxy"]) for x in CM.enrich(c, {}))
    assert "dxy" not in c[0]
    assert CM.enrich(None, {}) == []

def test_refresh_failure_is_quiet():
    def boom(now): raise RuntimeError("down")
    assert CM.refresh(now=10 ** 10, force=True, fetcher=boom) is False

def test_proven_extra_excludes_focus_and_fails_closed(tmp_path):
    lineup = {n: 1 for n in PL.FOCUS + ["Donchian breakout 15m (20)"]}
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"strategies": {
        "Donchian breakout 15m (20)": {"proven": True, "armed_sessions": ["ASIA"]},
        PL.FOCUS[0]: {"proven": True, "armed_sessions": ["ASIA"]},
        "Liquidity sweep 5m": {"proven": False, "armed_sessions": ["ASIA"]}}}))
    assert PL.proven_extra(lineup, str(p)) == {"Donchian breakout 15m (20)": ["ASIA"]}
    assert PL.proven_extra(lineup, str(tmp_path / "missing.json")) == {}

def test_repo_proven_json_is_armed_in_focus():
    ex = PL.proven_extra(SG.LINEUP)
    assert ex and all(n in SG.LINEUP and n not in PL.FOCUS for n in ex)
    from unittest import mock
    with mock.patch.dict("os.environ", {"HAZWAY_CORE": "0"}):     # the wider line-up, kept for switching back
        s = PL.focus({"by_session": {}}, SG, "paper")
    assert all(set(PL.FOCUS) <= set(v) for v in s["by_session"].values())
    assert any(n in s["by_session"]["ASIA"] for n in ex)


def test_every_armed_strategy_has_direct_rules_and_trades_as_tested():
    import strategy_direct as SD, paper_v2 as V2
    SG.register_tuned([("donchian", (50,), 15)])
    extra = PL.proven_extra(SG.LINEUP)
    for n in PL.FOCUS + list(extra):
        fn, kw, tf = SG.ALL[n]
        assert SD.requirements(fn.__name__, kw), f"{n} has no Strategy Direct rules, so it could never publish"
        sig = {"strat": n, "side": "BUY", "entry": 4000.0, "sl": 3950.0, "tp1": 4100.0, "tp2": 4150.0, "risk_pips": 500}
        assert PL.as_tested(sig, "paper"), f"{n} would be re-stopped by the quality filter"
        assert V2.apply(dict(sig)) is None, f"{n} would be rejected by the tested-plan step"


def test_fetch_rejects_forming_or_future_rows(monkeypatch):
    import oanda_data as OD
    now=1806
    calls=[]
    def candles(pair, tf, start, end, price):
        calls.append((pair,tf,end,price))
        return [{"time":900,"close":100,"volume":5,"complete":True},
                {"time":1200,"close":101,"volume":8,"complete":False},
                {"time":1500,"close":102,"volume":9,"complete":True},
                {"time":1800,"close":103,"volume":10,"complete":True}]
    monkeypatch.setattr(OD,"candles",candles)
    bars=CM.fetch(now)
    assert all(set(s)=={900,1500} for s in bars.values())
    assert calls and all(end==now and tf==5 and side=="B" for _,tf,end,side in calls)


def test_volume_never_reused_for_missing_bar():
    t0=1_700_000_000//300*300
    e=CM.enrich(_c(t0,5),_bars(t0,5,drop=(2,)))
    assert e[2]["xag"]==101 and e[2]["dxy"]==101
    assert math.isnan(e[2]["vol"])
    assert e[3]["vol"]==13


def test_refresh_once_per_settled_m5_close(monkeypatch):
    monkeypatch.setattr(CM,"STATE",{"at":0.,"ok":False,"err":None,"bars":{},"attempt":0.})
    calls=[]
    def fetcher(now):
        calls.append(now)
        return _bars(0,2)
    # An arbitrary startup late in a bucket must not defer the next settled
    # candle by the former fixed 240-second refresh interval. Initial retry
    # throttle may defer a fetch up to 30 seconds, preserving provider limits.
    for t in (1450,1490,1500,1505,1506,1510,1790,1806,1820,2106):
        assert CM.refresh(now=t,fetcher=fetcher)
    assert calls==[1450,1506,1806,2106]


def test_agents_timeout_keeps_missing_cross_market_columns(monkeypatch):
    import asyncio, agents
    async def noop(): pass
    async def timed_out(coro, timeout):
        coro.close()
        raise asyncio.TimeoutError
    monkeypatch.setattr(agents,"_refresh_intermarket",noop)
    monkeypatch.setattr(asyncio,"wait_for",timed_out)
    data=_c(0,3)
    rows=asyncio.run(agents._with_cross_markets(data))
    assert all(all(math.isnan(r[k]) for k in CM.SYMBOLS) for r in rows)
    assert "vol" not in data[0]
