"""Cross-surface synthetic read-only Auto ledger, no broker/API execution."""
import datetime as dt
import json
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.test_scanner import Base
from scanner import book as B, history as H, service as SV, universe as U, collab
from scanner import jarvis_brain as J
import mainframe as F

class CrossSurface(Base):
    def setUp(self):
        super().setUp()
        self.now=time.time()
        assert self.now>H.FRESH+3600
        with self.db() as c:
            c.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            c.execute("""CREATE TABLE signals(id INTEGER PRIMARY KEY,received TEXT,symbol TEXT,side TEXT,
                         entry REAL,sl REAL,tp1 REAL,tp2 REAL,score REAL,setup TEXT,status TEXT,upd_bar INTEGER,r_out REAL,raw TEXT)""")
            c.execute("INSERT INTO signals VALUES(999,?,'XAUUSD','BUY',2400,2390,2420,2430,9,'SIGNAL-ONLY sentinel','TP2',?,2.5,'{}')",
                      (F.iso(self.now-900),int(self.now-300)))
        self.S=types.SimpleNamespace(app=FastAPI(),db=self.db,agents=types.SimpleNamespace(NEWS={}),
            TG_TOKEN="",TG_CHAT="",TG_API="",HERE=Path(__file__).resolve().parents[1],
            broker_authorized=lambda req:req.cookies.get("ok")=="1",hazway_brand=types.SimpleNamespace(page=lambda h,a:h))
        self.sc=SV.install(self.S)
        self.sc.src.mode="oanda"
        for sym,mid,digits in (("XAUUSD",3183.975,3),("EURUSD",1.102,5),("GBPUSD",1.25,5)):
            m=U.Market(sym,"METALS" if sym=="XAUUSD" else "FX MAJORS","oanda",
                       sym[:3]+"_"+sym[3:],sym,("USD",),digits=digits)
            half=.15 if sym=="XAUUSD" else .0001
            m.quote={"bid":mid-half,"ask":mid+half,"mid":mid,"ts":self.now,"tradeable":True,
                     "streaming":True,"received_at":self.now}
            m.bars={tf:[] for tf in (1,5,15,60,240,1440)}
            self.sc.src.markets[sym]=m
        # Ready synthetic scan metadata, never call compute/entry/mark/order loops.
        self.sc.state={"now":self.now,"ms":0,"session":"fixture","rank":{"order":[],"longs":[],"shorts":[],"dropped":{}},
                       "markets":{},"score":{},"paths":{},"groups":{},"avg":{},"cards":[],"rest":[],"missing":[]}
        self.sc.gold_mode=False
        self.gold_id=self.paper("XAUUSD","SELL","Aged Auto Gold","OPEN",H.FRESH-3600,
                               3199.125,3209.125,None,1.375,"gold")
        with self.db() as c:
            c.execute("""UPDATE scanner_paper SET partial_at=?,partial_profile=?,partial_tiers=1,partial_realized=.25,
                      partial_be=1,trail=8,best=3184.125,mark_at=?,valuation_at=? WHERE id=?""",
                      (H.FRESH-3000,B.GOLD_PARTIAL_PROFILE,self.now-1,self.now-1,self.gold_id))
        self.fx_id=self.paper("EURUSD","BUY","Open Auto FX","OPEN",self.now-600,1.1,1.09,None,.2)
        self.manual_id=self.paper("XAUUSD","BUY","Auto Manual","MANUAL",self.now-1200,3000,2990,1.25,None)
        self.time_id=self.paper("XAUUSD","SELL","Auto Time","TIME",self.now-1600,3000,3010,-.5,None)
        self.unknown_id=self.paper("XAUUSD","SELL","Unknown settlement","TIME",self.now-1800,3000,3010,None,None)
        self.public_client=TestClient(self.S.app)
        self.owner_client=TestClient(self.S.app,cookies={"ok":"1"})
        token=collab.accept(self.db,collab.invite(self.db,"fixture")["code"])["token"]
        self.collab_client=TestClient(self.S.app,cookies={collab.COOKIE:token})
        self.before=self.ledger()

    def paper(self,sym,side,setup,status,opened,entry,stop,r,live,origin="scanner"):
        target=entry+2*(entry-stop)
        with self.db() as c:
            cur=c.execute("""INSERT INTO scanner_paper(opened,sym,side,setup,score,entry,stop,target,rr,level,spread,
              source,origin,status,closed,exit,r,live_r,last_bar) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (opened,sym,side,setup,80,entry,stop,target,2,entry,.3,"oanda",origin,status,
               None if status=="OPEN" else self.now-200,None if status=="OPEN" else entry,r,live,int(opened)))
            return cur.lastrowid

    def ledger(self):
        return (B.rows(self.db,"SELECT * FROM scanner_paper ORDER BY id"),B.rows(self.db,"SELECT * FROM scanner_ideas ORDER BY id"))

    def test_actual_scanner_and_jarvis_read_context(self):
        canonical=B.paper_account(self.db,B.rules()["risk_pct"])
        self.assertEqual(canonical["balance"],10100.)
        self.assertEqual(canonical["equity"],10232.5)
        for role,client in (("owner",self.owner_client),("public",self.public_client),("collab",self.collab_client)):
            response=client.get("/api/scanner/state")
            self.assertEqual(response.status_code,200,response.text)
            view=response.json();self.assertEqual(view["role"],role)
            self.assertEqual({k:view["paper"][k] for k in ("balance","equity","open_realized_r","remaining_float_r")},
                             {k:canonical[k] for k in ("balance","equity","open_realized_r","remaining_float_r")})
            self.assertEqual(view["today_r"],.75)
            self.assertEqual(len(view["paper_open"]),2)
            self.assertIsNone(next(t["r"] for t in view["paper_closed"] if t["setup"]=="Unknown settlement"))
            self.assertEqual({t["status"] for t in view["paper_closed"]},{"MANUAL","TIME"})
            gold=next(t for t in view["paper_open"] if t["s"]=="XAUUSD")
            live=next(t for t in view["live"]["trades"] if t["sym"]=="XAUUSD")
            self.assertEqual(live["r"],1.375);self.assertEqual(live["cash"],137.5);self.assertEqual(live["c"],"GBP")
            if role=="owner":
                self.assertEqual(float(gold["px"][1]),3192.125)
                self.assertEqual(live["sl"],3192.125)
                self.assertTrue(gold["exit_plan"]["partial"]["be_after_tp1"])
                self.assertEqual(gold["exit_plan"]["partial"]["remaining"],.75)
            else:
                self.assertNotIn("px",gold);self.assertNotIn("exit_plan",gold)
                self.assertNotIn("entry",live);self.assertNotIn("sl",live);self.assertNotIn("exit_plan",live)
            with patch.object(J,"repo_index",return_value={"summary":"fixture"}),patch("city_trade_events.snapshot",return_value=[]):
                ctx=J.build_context(self.sc,role,active_symbol="XAUUSD")
            self.assertEqual(ctx["paper"]["balance"],canonical["balance"])
            self.assertEqual(len(ctx["paper_open"]),2)
            self.assertEqual(ctx["city"]["risk"]["today_r"],.75)
            self.assertTrue(any(t["status"]=="OPEN" for t in ctx["city"]["trades"]))
            if role!="owner":
                self.assertEqual(ctx["quotes"],[]);self.assertIsNone(ctx["mt5"])
                private_values=("3199.125","3192.125","3189.125")
                for v in private_values:self.assertNotIn(v,json.dumps(ctx))
        self.assertEqual(self.ledger(),self.before)

    def test_real_server_chart_city_and_auto_routes(self):
        import server,agents
        # Only unrelated Gold desk pieces are stubbed; actual distinct Gold
        # ledger account/record and recent signal query still run on fixture DB.
        def gold_base():
            return {"strategy_direct":{"recent":[]},"events":[],"signals":server.recent(30),
                    "record":agents.track_record(self.S),"paper":agents.paper_account(self.S,1.25)}
        with patch.object(server,"db",self.db),patch.object(server,"SCANNER",self.sc),             patch.object(server,"broker_authorized",self.S.broker_authorized),             patch.object(server,"broker_display_enabled",return_value=True),patch.object(server,"state",side_effect=gold_base),             patch.object(server,"spread_summary",return_value={}),patch.object(server,"_spot_snapshot",return_value=None):
            owner=TestClient(server.app,cookies={"ok":"1"});public=TestClient(server.app)
            for private,client in ((True,owner),(False,public)):
                auto=client.get("/api/state").json();gold=client.get("/api/state?book=gold").json()
                self.assertEqual(auto["trade_source"],"Hazway Auto")
                self.assertEqual(auto["record"]["open"],2);self.assertEqual(auto["record"]["closed"],2)
                self.assertEqual(auto["record"]["unresolved_closed"],1)
                self.assertEqual(auto["paper"]["balance"],10100.)
                self.assertEqual(auto["paper"]["open_realized_gbp"],25.)
                self.assertEqual(auto["paper"]["closed_balance"],10075.)
                self.assertNotIn("SIGNAL-ONLY sentinel",json.dumps(auto["signals"]))
                self.assertEqual(gold["signals"][0]["id"],999)
                self.assertNotEqual(gold["paper"]["balance"],auto["paper"]["balance"])
                chart=client.get("/api/chart-trades?sym=XAUUSD").json()
                self.assertEqual(chart["book"]["per"],100.)
                self.assertEqual(chart["book"]["total_r"],.75);self.assertEqual(chart["book"]["closed"],2)
                row=next(t for t in chart["trades"] if t["id"]==self.gold_id)
                self.assertNotIn(self.fx_id,{t["id"] for t in chart["trades"]})
                self.assertEqual(row["status"],"OPEN")
                self.assertEqual(row["mark_status"],"recorded")
                self.assertEqual(row["mark_source"],"recorded_auto_paper")
                self.assertEqual(row["quote_basis"],"ask" if private else None)
                self.assertEqual(row["quote_status"],"available" if private else "private")
                city=client.get("/api/city/desk").json()
                self.assertEqual(city["source"],"Hazway Auto")
                self.assertEqual(city["game"]["closed"],2);self.assertEqual(city["game"]["r"],.75)
                self.assertEqual(city["game"]["unresolved_closed"],1)
                self.assertEqual(city["risk"]["today_r"],.75)
                by={t["id"]:t for t in city["game"]["trades"]}
                self.assertEqual(by[self.manual_id]["status"],"MANUAL")
                self.assertEqual(by[self.time_id]["status"],"EOD")
                self.assertNotIn(self.unknown_id,by)
                self.assertIn(self.gold_id,{t["id"] for t in city["trades"]})
                projected=by[self.gold_id]
                self.assertEqual(projected["quote_basis"],row["quote_basis"])
                self.assertEqual(projected["mark_status"],row["mark_status"])
                if private:
                    self.assertEqual((row["sl"],row["trail_stop"]),(3209.125,3192.125))
                    self.assertEqual(row["exit_plan"],projected["exit_plan"])
                    self.assertEqual(projected["trail_stop"],3192.125)
                    self.assertEqual(projected["open_realized_r"],.25)
                else:
                    for k in ("entry","sl","tp1","trail_stop","exit_plan"):
                        self.assertIsNone(row[k])
                        self.assertIsNone(projected[k])
                    for sentinel in ("3199.125","3209.125","3192.125","3189.125"):
                        self.assertNotIn(sentinel,json.dumps([auto["signals"],city["game"]["trades"],chart["trades"]]))
        self.assertEqual(self.ledger(),self.before)

    def test_gbp_owner_broker_display_fixture_separate_from_auto_paper(self):
        # Synthetic reported account snapshot, not an MT5 connection/sync.
        self.sc.bridge={"at":self.now,"demo":True,"algo":False,"currency":"USD","balance":1000.,"equity":1020.,
                        "day_start":1000.,"week_start":1000.,"positions":[{"ticket":"fixture","sym":"XAUUSD","side":"BUY",
                        "open":3150.,"sl":3140.,"tp":3170.,"lots":.01,"profit":20.,"opened":self.now-60,"magic":0}],
                        "symbols":{},"bots":{},"offered":[],"login_hash":"fixture","server":"fixture"}
        with patch.object(J,"repo_index",return_value={"summary":"fixture"}),patch("city_trade_events.snapshot",return_value=[]):
            owner=J.build_context(self.sc,"owner",active_symbol="XAUUSD")
            public=J.build_context(self.sc,"public",active_symbol="XAUUSD")
        self.assertEqual(owner["mt5"]["currency"],"GBP")
        self.assertAlmostEqual(owner["mt5"]["balance"],800.,places=2)
        self.assertAlmostEqual(owner["mt5"]["positions"][0]["profit"],16.,places=2)
        self.assertTrue(owner["mt5"]["gbp_estimated"])
        self.assertIsNone(public["mt5"])
        self.assertEqual(owner["paper"]["balance"],10100.)
        from scanner import chart_positions
        broker=chart_positions.snapshot(self.sc,"XAUUSD",self.now,True)
        self.assertEqual(broker["positions"][0]["profit_gbp"],16.)
        self.assertEqual(broker["positions"][0]["currency"],"USD")
        self.assertEqual(chart_positions.snapshot(self.sc,"XAUUSD",self.now,False)["positions"],[])
        self.assertEqual(self.ledger(),self.before)

    def test_unknown_open_mark_and_terminal_not_reconstructed(self):
        with self.db() as c:c.execute("UPDATE scanner_paper SET live_r=NULL WHERE id=?",(self.fx_id,))
        view=self.owner_client.get("/api/scanner/state").json()
        self.assertIsNone(next(t["r"] for t in view["paper_open"] if t["s"]=="EURUSD"))
        self.assertIsNone(next(t["r"] for t in view["live"]["trades"] if t["sym"]=="EURUSD"))
        self.assertIsNone(next(t["live_r"] for t in F.state(self.S,True,self.now)["signals"] if t["id"]==self.fx_id))
        league=next(t for t in F.league(self.S) if t["name"]=="Unknown settlement")
        self.assertEqual((league["open"],league["unresolved_closed"]),(0,1))
    def test_aged_position_settlement_stays_in_fresh_closed_cohort(self):
        # Synthetic persisted settlement only, not the trade manager or action.
        with self.db() as c:c.execute("UPDATE scanner_paper SET status='MANUAL',closed=?,r=.8 WHERE id=?",(self.now-1,self.gold_id))
        canonical=B.paper_account(self.db,B.rules()["risk_pct"])
        state=F.state(self.S,True,self.now)
        self.assertEqual(state["record"]["open"],1)
        self.assertEqual(state["record"]["closed"],3)
        self.assertEqual(state["paper"]["balance"],canonical["balance"])
        self.assertEqual(state["paper"]["open_realized_gbp"],0.)
        self.assertEqual(state["paper"]["balance"],10155.)
        city=F.desk(self.S,{},True,dt.datetime.fromtimestamp(self.now,dt.timezone.utc))
        self.assertEqual(city["game"]["closed"],3)
        self.assertEqual(city["game"]["r"],1.55)
        import server
        with patch.object(server,"db",self.db),patch.object(server,"SCANNER",self.sc),patch.object(server,"broker_authorized",return_value=True):
            chart=TestClient(server.app).get("/api/chart-trades?sym=XAUUSD").json()
        self.assertEqual(chart["book"]["closed"],3)
        self.assertEqual(chart["book"]["total_r"],1.55)
        row=next(t for t in chart["trades"] if t["id"]==self.gold_id)
        self.assertEqual((row["status"],row["auto_r"]),("MANUAL",.8))

    def test_gold_filter_is_view_only_not_a_separate_signal_book(self):
        self.sc.gold_mode=True
        v=self.owner_client.get("/api/scanner/state").json()
        self.assertEqual(v["paper"]["balance"],10100.)
        self.assertEqual(v["other_open"],1)
        self.assertEqual([t["s"] for t in v["paper_open"]],["XAUUSD"])
        self.assertEqual(self.ledger(),self.before)

    def test_active_position_not_lost_behind_2000_closed_history(self):
        with self.db() as c:
            c.executemany("""INSERT INTO scanner_paper(opened,sym,side,setup,entry,stop,target,rr,status,closed,r)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                          [(self.now-1200,"GBPUSD","BUY",f"History {i}",1.25,1.24,1.27,2,"TIME",self.now-300,0.) for i in range(2001)])
        st=F.state(self.S,True,self.now)
        self.assertEqual(st["record"]["open"],2)
        self.assertEqual(st["record"]["closed"]+st["record"]["unresolved_closed"],2000)
        self.assertIn(self.gold_id,{r["id"] for r in st["signals"]})
        self.assertIn(self.fx_id,{r["id"] for r in st["signals"]})
        # A newly settled aged ID belongs to recent closed history by
        # settlement clock, not ID alone, even when the history cap is full.
        with self.db() as c:c.execute("UPDATE scanner_paper SET status='MANUAL',closed=?,r=.8 WHERE id=?",(self.now-1,self.gold_id))
        st=F.state(self.S,True,self.now)
        self.assertEqual(st["record"]["closed"]+st["record"]["unresolved_closed"],2000)
        self.assertEqual(st["record"]["open"],1)
        row=next(r for r in st["signals"] if r["id"]==self.gold_id)
        self.assertEqual((row["status"],row["auto_r"]),("MANUAL",.8))

if __name__=="__main__": unittest.main()
