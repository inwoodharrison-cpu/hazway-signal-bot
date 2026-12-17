import asyncio, datetime as dt, os, sys, tempfile
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gap_fill as GF
import signal_tracking as T
U = dt.timezone.utc
def ts(*a): return int(dt.datetime(*a, tzinfo=U).timestamp())
def bar(t, p): return dict(time=t, open=p, high=p+.5, low=p-.5, close=p)
def sig(start):
    return dict(received=dt.datetime.fromtimestamp(start+10, U).isoformat(), side="BUY", entry=4000., sl=3991.,
                tp1=4018., tp2=4027., status="OPEN", tracking_version=T.VERSION, upd_bar=None)

@pytest.mark.parametrize("start,close,reopen", [
    (ts(2027,1,12,20), ts(2027,1,12,22), ts(2027,1,12,23)),   # winter nightly break
    (ts(2027,7,13,19), ts(2027,7,13,21), ts(2027,7,13,22)),   # summer nightly break
    (ts(2027,1,15,20), ts(2027,1,15,22), ts(2027,1,17,23)),   # weekend
])
def test_tracks_through_market_closure(start, close, reopen):
    bars = [bar(t, 4000) for t in range(start-600, close, 60)]
    bars += [bar(t, 4000) for t in range(reopen, reopen+3600, 60)] + [bar(reopen+3600, 4040)]
    out = T.evaluate(sig(start), bars, reopen+3800)
    assert out == {"state": "modelled_transition", "status": "TP2", "bar": reopen+3600}

def test_ticks_while_closed_cannot_close_a_trade():
    start, close = ts(2027,1,15,20), ts(2027,1,15,22)
    bars = [bar(t, 4000) for t in range(start-600, close, 60)] + [bar(close+7200, 3900)]
    assert T.evaluate(sig(start), bars, close+7500)["state"] == "monitoring"

def test_real_gap_waits_until_filled():
    GF._bars.clear(); GF._settled.clear(); GF._last_try = 0
    start = ts(2027,1,12,10); hole = start+1800
    truth = [bar(t, 4000) for t in range(start-600, start+7200, 60)]
    truth[[b["time"] for b in truth].index(hole)] = bar(hole, 3980)   # stop was hit in the missing minute
    live = [b for b in truth if b["time"] != hole]; now = start+7300
    assert T.evaluate(sig(start), live, now) == {"state": "data_gap", "missing_minute": hole}
    assert asyncio.run(GF.fill(hole, now, fetch=lambda a, b: truth))
    out = T.evaluate(sig(start), GF.merged(live), now, GF.settled())
    assert out["status"] == "SL" and out["bar"] == hole
    GF._bars.clear(); GF._settled.clear(); GF._last_try = 0

def test_failed_fill_changes_nothing():
    GF._bars.clear(); GF._settled.clear(); GF._last_try = 0
    def boom(a, b): raise OSError
    assert not asyncio.run(GF.fill(ts(2027,1,12,10), ts(2027,1,12,12), fetch=boom))
    assert not GF._bars and not GF.settled()
    GF._last_try = 0

def test_only_old_empty_minutes_are_settled():
    GF._bars.clear(); GF._settled.clear(); GF._last_try = 0
    start = ts(2027,1,12,10); now = start+7200; old, recent = start+600, now-600
    truth = [bar(t, 4000) for t in range(start, now, 60) if t not in (old, recent)]
    assert asyncio.run(GF.fill(old, now, fetch=lambda a, b: truth))
    assert old in GF.settled() and recent not in GF.settled()
    GF._bars.clear(); GF._settled.clear(); GF._last_try = 0

@pytest.mark.parametrize("statuses,blocked", [
    ([], False), (["SL","SL"], False), (["SL","SL","SL"], True), (["SL","SL","SL","BE"], False), (["SL"]*5, True),
])
def test_daily_loss_limit(monkeypatch, tmp_path, statuses, blocked):
    import server, sqlite3
    path = tmp_path/"t.db"
    def db():
        c = sqlite3.connect(path); c.row_factory = sqlite3.Row; return c
    now = int(dt.datetime.now(U).timestamp())
    with db() as con:
        con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, received TEXT, status TEXT, setup TEXT, upd_bar INTEGER)")
        for s in statuses:
            con.execute("INSERT INTO signals(received,status,setup,upd_bar) VALUES(?,?,?,?)", ("2020-01-01T00:00:00+00:00", s, "x", now-60))
        con.execute("INSERT INTO signals(received,status,setup,upd_bar) VALUES('2020-01-01T00:00:00+00:00','SL','old',1600000000)")
    monkeypatch.setattr(server, "db", db)
    monkeypatch.delenv("HAZWAY_CITY_DAY_LIMIT_R", raising=False)
    assert bool(server.daily_loss_block()) is blocked

@pytest.mark.parametrize("age_s,alerts", [(120, True), (5*3600, False)])
def test_catch_up_is_recorded_without_alerting(monkeypatch, tmp_path, age_s, alerts):
    import server, sqlite3, hazway_push, trade_quality, skipped
    path = tmp_path/"t.db"
    def db():
        c = sqlite3.connect(path); c.row_factory = sqlite3.Row; return c
    with db() as con:
        con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, status TEXT, upd_bar INTEGER, tracking_version TEXT, tracking_state TEXT, be80_bar INTEGER, side TEXT, entry REAL, tp1 REAL, tp2 REAL, risk_pips REAL)")
        con.execute("INSERT INTO signals VALUES(1,'OPEN',NULL,NULL,NULL,NULL,'BUY',4000,4018,4027,90)")
    now = int(dt.datetime.now(U).timestamp())
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server, "_spot_snapshot", lambda: {"source": "spot", "c1": []})
    monkeypatch.setattr(server, "mark", lambda *a, **k: None)
    monkeypatch.setattr(server, "TG_TOKEN", None)
    monkeypatch.setattr(trade_quality, "advance", lambda *a: None)
    monkeypatch.setattr(skipped, "advance", lambda *a: None)
    monkeypatch.setattr(T, "evaluate", lambda *a: {"state": "modelled_transition", "status": "TP2", "bar": now-age_s})
    sent = []
    async def publish(*a, **k): sent.append(a)
    monkeypatch.setattr(hazway_push, "publish", publish)
    asyncio.run(server.check_trades([]))
    with db() as con: assert con.execute("SELECT status FROM signals").fetchone()[0] == "TP2"
    assert bool(sent) is alerts
