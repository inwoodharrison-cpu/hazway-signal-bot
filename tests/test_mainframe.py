"""The City, Command, League, review and Took vs Skipped show Hazway Auto's trades and nothing else."""
import datetime as dt
import json
import types
import unittest

from tests.test_scanner import Base, B
import mainframe as F
from scanner import history as H

T0 = H.FRESH + 86400 * 2.2
AT = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc)


class Main(Base):
    def setUp(self):
        super().setUp()
        with self.db() as con:
            con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,received TEXT,symbol TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,score REAL,setup TEXT,status TEXT,upd_bar INTEGER,r_out REAL,raw TEXT)")
            con.execute("INSERT INTO signals VALUES(1,?,'XAUUSD','BUY',1,1,1,1,9,'Donchian breakout 15m (50)','TP2',?,3.5,'{}')", (AT(T0).isoformat(), int(T0)))      # an old gold bot win: must never show
        self.S = types.SimpleNamespace(db=self.db, SCANNER=types.SimpleNamespace(src=types.SimpleNamespace(markets={"NAS100": types.SimpleNamespace(quote={"mid": 21010.0})}), live_bridge=lambda now: None, expected=lambda: [("Stretch fade 2.5", "INDICES|x", .25)]))

    def paper(self, sym="GER40", side="BUY", setup="Stretch fade 2.5", status="TARGET", r=1.2, at=T0, origin="lab", live=None):
        with self.db() as con:
            con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,score,entry,stop,target,rr,level,spread,source,origin,status,closed,exit,r,live_r) VALUES(?,?,?,?,80,100,98,104,2,99,.1,'oanda',?,?,?,?,?,?)", (at, sym, side, setup, origin, status, None if status == "OPEN" else at + 7200, None if status == "OPEN" else 101, None if status == "OPEN" else r, live))

    def idea(self, i, state, sym="GER40", setup="Stretch fade 2.5", reason="", at=T0):
        with self.db() as con:
            con.execute("INSERT INTO scanner_ideas(id,created,expires,origin,sym,side,setup,score,plan,kind,state,reason,ref,ticket) VALUES(?,?,?,'lab',?,'BUY',?,80,?,'demo',?,?,?,?)", (i, at, at + 9, sym, setup, json.dumps({"entry": 100, "stop": 98, "target": 104}), state, reason, i, "7" if state in F.SENT else None))

    def deal(self, i, entry, exit_):
        with self.db() as con:
            for k, (e, side, px) in enumerate(((0, "BUY", entry), (1, "SELL", exit_))):
                con.execute("INSERT INTO scanner_deals VALUES('a',?,?,?,?,'GER40',?,1,?,0,20270202,0,?)", (f"{i}{k}", i, e, T0 + k * 60, side, px, "HZS" + i))

    def test_took_uses_the_real_result_and_skipped_says_why(self):
        self.paper(r=1.2); self.idea("aaaaaaaaaa", "CLOSED"); self.deal("aaaaaaaaaa", 100, 99)
        self.paper(sym="UK100", r=-1.0); self.idea("bbbbbbbbbb", "EXPIRED", sym="UK100", reason="price moved on")
        self.paper(sym="EURUSD", setup="PULLBACK", origin="scanner", r=2.0); self.paper(sym="NAS100", status="OPEN", live=.4)
        self.paper(sym="US30", r=9, at=H.FRESH - 9999)                                                        # before the fresh start
        d = F.split(self.S); by = {x["market"]: x for x in d["rows"]}
        self.assertEqual((by["GER40"]["taken"], by["GER40"]["r"], by["GER40"]["from"]), (True, -.5, "MT5")); self.assertEqual(by["UK100"]["reason"], "price moved on"); self.assertIn("paper only", by["EURUSD"]["reason"])
        self.assertEqual(by["NAS100"]["status"], "watching"); self.assertNotIn("US30", by); self.assertNotIn("XAUUSD", by)
        self.assertEqual((d["taken"]["r"], d["taken"]["finished"], d["skipped"]["r"], d["skipped"]["finished"], d["skipped"]["setups"]), (-.5, 1, 1.0, 2, 3))

    def test_city_matches_hazway_auto(self):
        self.paper(r=1.2); self.paper(sym="UK100", status="STOP", r=-1.0, at=T0 + 60); self.paper(sym="NAS100", status="OPEN", live=.4, at=T0 + 120); now = T0 + 9000
        s, a = F.state(self.S, True, now), B.paper_account(self.db, B.rules()["risk_pct"]); self.assertEqual((s["paper"]["balance"], s["record"]["closed"], s["record"]["open"]), (a["balance"], a["n"], 1))
        d = F.desk(self.S, {}, True, AT(now)); self.assertEqual((d["game"]["closed"], d["game"]["r"], d["risk"]["today_r"]), (2, .2, .2)); self.assertEqual([t["status"] for t in d["game"]["trades"]], ["OPEN", "SL", "TP2"])
        t = d["game"]["trades"][0]; self.assertEqual((t["symbol"], t["live_r"], t["now"], t["entry"]), ("NAS100", .4, 21010.0, 100.0)); self.assertEqual(d["trades"], []); self.assertNotIn("wlimit", [g["id"] for g in d["game"]["goals"]["weekly"]])
        self.assertIsNone(F.desk(self.S, {}, False, AT(now))["game"]["trades"][0]["entry"]); self.assertEqual(F.state(self.S, False, now)["auto_log"], [])            # a stranger never sees an open trade's levels
        self.assertEqual((d["risk"]["limit_r"], d["risk"]["state"]), (2.0, "calm")); json.dumps([s, d])

    def test_banked_partial_visible_without_double_count_when_closed(self):
        self.paper(sym="XAUUSD", origin="gold", status="OPEN", live=.5)
        self.paper(sym="GER40", r=1.2)
        with self.db() as con:
            con.execute("UPDATE scanner_paper SET partial_realized=.25,partial_tiers=1 WHERE sym='XAUUSD'")
        now=T0+9000
        st=F.state(self.S,True,now)
        canonical=B.paper_account(self.db,B.rules()["risk_pct"])
        self.assertEqual(st["paper"]["balance"],canonical["balance"])
        self.assertEqual(st["paper"]["open_realized_gbp"],25)
        self.assertEqual(st["paper"]["closed_balance"],10120)
        self.assertEqual(len(st["paper"]["trades"]),1)
        self.assertEqual(st["paper"]["by_id"],{2:120})
        self.assertEqual(st["record"]["closed"],1)
        with self.db() as con:
            con.execute("UPDATE scanner_paper SET status='MANUAL',closed=?,r=.6 WHERE sym='XAUUSD'",(now,))
        st=F.state(self.S,True,now)
        self.assertEqual(st["paper"]["balance"],B.paper_account(self.db,B.rules()["risk_pct"])["balance"])
        self.assertEqual(st["paper"]["open_realized_gbp"],0)
        self.assertEqual(st["paper"]["balance"],10180)
        self.assertEqual(st["record"]["closed"],2)

    def test_future_and_unknown_marks_do_not_become_settled(self):
        self.paper(sym="NAS100", status="OPEN", live=None)
        self.paper(sym="GER40", status="TARGET", r=4, at=T0+60)
        st=F.state(self.S,True,T0+100)
        self.assertEqual(st["record"]["closed"],0)
        self.assertEqual(st["paper"]["balance"],10000)
        self.assertIsNone(st["signals"][0]["live_r"])

    def test_empty_start_league_and_review(self):
        for x in (F.split(self.S), F.state(self.S), F.desk(self.S, {})): json.dumps(x)
        self.assertEqual(F.state(self.S)["paper"]["balance"], B.PAPER_BALANCE); L = F.league(self.S); self.assertEqual([(b["name"], b["R"], b["rank"], b["best"]) for b in L], [("Stretch fade 2.5", 0, 1, None)])
        self.paper(r=1.2); self.paper(sym="EURUSD", setup="PULLBACK", origin="scanner", status="STOP", r=-1.0); L = F.league(self.S); self.assertEqual([(b["name"], b["R"], b["rank"], b["joint"]) for b in L], [("Stretch fade 2.5", 1.2, 1, False), ("Pullback", -1.0, 2, False)])
        r = F.review(self.S, AT(T0 + 9000)); self.assertEqual(r["rows"][0]["state"], "wait"); self.assertEqual([x["name"] for x in r["losses"]], ["EURUSD Pullback"])

    def test_paper_readout_reflects_pause_and_persisted_latches(self):
        import go_live
        self.S.SCANNER.paused=True
        risk=F.risk(self.S,[],AT(T0))
        self.assertEqual(risk["state"],"locked")
        self.assertIn("Scanner paused",risk["risk_flags"])
        self.S.SCANNER.paused=False
        go_live.save(self.db,{"killed":True,"weekly_until":T0+3600})
        risk=F.risk(self.S,[],AT(T0))
        self.assertIn("Kill switch on",risk["risk_flags"])
        self.assertIn("Weekly stop latched",risk["risk_flags"])
        self.assertEqual(risk["pause_until"],F.iso(T0+3600))
        self.assertFalse(risk["bridge_connected"])
        self.assertTrue(go_live.load(self.db)["killed"])
        self.assertTrue(risk["weekly_latched"])

    def test_weekly_latch_expires_without_mutating_persisted_history(self):
        import go_live
        go_live.save(self.db,{"weekly_until":T0-1})
        risk=F.risk(self.S,[],AT(T0))
        self.assertFalse(risk["weekly_latched"])
        self.assertIsNone(risk["pause_until"])
        self.assertEqual(risk["state"],"calm")
        self.assertEqual(go_live.load(self.db)["weekly_until"],T0-1)

    def test_bridge_weekly_stop_is_independent_of_daily_stop(self):
        self.S.SCANNER.live_bridge=lambda now: {**self.bridge(equity=995.0),"week_stop_latched":True}
        risk=F.risk(self.S,[],AT(T0))
        self.assertEqual(risk["state"],"locked")
        self.assertIn("Bridge weekly stop",risk["risk_flags"])
        self.assertNotIn("Bridge daily stop",risk["risk_flags"])

    def test_future_closed_rows_are_not_current_risk(self):
        result=F.risk(self.S,[{"closed_at":T0+60,"auto_r":-10}],AT(T0))
        self.assertEqual(result["today_r"],0)
        self.assertEqual(result["state"],"calm")

    def test_locked_only_when_auto_really_stopped(self):
        self.S.SCANNER.live_bridge = lambda now: self.bridge(equity=979.0); self.assertEqual(F.risk(self.S, [], AT(T0))["state"], "locked")
        self.S.SCANNER.live_bridge = lambda now: self.bridge(equity=995.0); self.assertEqual(F.risk(self.S, [], AT(T0))["state"], "calm")


if __name__ == "__main__": unittest.main()
