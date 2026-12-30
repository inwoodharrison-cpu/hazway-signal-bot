import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
import asyncio
from scanner import sources as SRC

from scanner import book as B, gold_guard as G, live_zone_watch as W, sdp_entry_research as SDP
from scanner.hazview_markers import projection

class WatchOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.db=lambda:sqlite3.connect(os.path.join(self.temp.name,"o.db"))
        B.init(self.db);G.init(self.db);W.init(self.db)
        self.t=dt.datetime(2026,12,28,8,tzinfo=dt.timezone.utc).timestamp()
    def touch(self,side,entry,top,bottom):
        with self.db() as con:
            con.execute("INSERT INTO gold_zone_watch(zone_key,side,color,top,bottom,born,opened,entry,quote_at,last_seen) VALUES('k',?,?,?,?,?,?,?,?,?)",(side,"orange",top,bottom,self.t-600,self.t,entry,self.t,self.t))
            wid=con.execute("SELECT last_insert_rowid()").fetchone()[0]
        W.record_outcome(self.db,wid);return wid
    def test_buy_target_then_summary(self):
        self.touch("BUY",100.,101.,99.)            # stop 98.0 (1.0 past 99), risk 2, target 104
        bars={1:[(self.t+60,100,102,99.5,101,1),(self.t+120,101,104.2,100.5,104,1)]}
        W.settle_outcomes(self.db,bars,self.t+200)
        o=B.rows(self.db,"SELECT * FROM gold_zone_watch_outcome")[0]
        self.assertEqual((o["status"],o["r"]),("TARGET",2.0))
        s=W.outcome_summary(self.db);self.assertEqual(s["all_touches"]["win_rate"],1.0)
    def test_sell_stop_wins_a_tie_candle(self):
        self.touch("SELL",100.,101.,99.)           # stop 102.0, risk 2, target 96
        bars={1:[(self.t+60,100,102.5,95.5,100,1)]}
        W.settle_outcomes(self.db,bars,self.t+200)
        o=B.rows(self.db,"SELECT * FROM gold_zone_watch_outcome")[0]
        self.assertEqual((o["status"],o["r"]),("STOP",-1.0))
    def test_open_trade_tracks_excursion_and_ignores_candles_before_the_touch(self):
        self.touch("BUY",100.,101.,99.)
        bars={1:[(self.t-120,100,150,50,100,1),(self.t+60,100,101,99.0,100.5,1)]}
        W.settle_outcomes(self.db,bars,self.t+200)
        o=B.rows(self.db,"SELECT * FROM gold_zone_watch_outcome")[0]
        self.assertEqual(o["status"],"OPEN");self.assertAlmostEqual(o["mfe_r"],.5);self.assertAlmostEqual(o["mae_r"],.5)

class ZoneWatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.db=lambda:sqlite3.connect(os.path.join(self.temp.name,"zones.db"))
        B.init(self.db);G.init(self.db);self.w=W.Watch(self.db)
        self.t=dt.datetime(2026,12,28,8,tzinfo=dt.timezone.utc).timestamp()
        self.z=dict(key="orange:1:old:101:99",born=self.t-600,color="orange",side=1,top=101.,bottom=99.)
        self.m=SimpleNamespace(source="oanda",quote={},bars={1:[(self.t-60*i,102,103,99.8,102,10) for i in range(20,0,-1)],5:[],15:[]})
    def quote(self,now,mid):
        self.m.quote={"bid":mid-.1,"ask":mid+.1,"ts":now,"tradeable":True,"streaming":True,"received_at":now}
    def rows(self): return B.rows(self.db,"SELECT * FROM gold_zone_watch")
    def test_forward_touch_and_closed_reclaim_with_no_backdate(self):
        with patch.object(W,"active_zones",return_value=[self.z]):
            self.quote(self.t+2,102);self.w.step(self.m,self.t+2)
            self.quote(self.t+10,100.5);self.w.step(self.m,self.t+10)
            self.assertEqual(len(self.rows()),1)
            self.assertEqual(self.rows()[0]["opened"],self.t+10)
            self.assertEqual(self.rows()[0]["status"],"WATCH")
            self.m.bars[1].append((self.t,101.4,103,99.8,102.5,10))
            self.quote(self.t+59,102.5);self.assertEqual(self.w.step(self.m,self.t+59),0)
            self.quote(self.t+66,102.5)
            self.m.quote["ts"]=self.t+59
            self.assertEqual(self.w.step(self.m,self.t+66),0)
            self.quote(self.t+66,102.5);self.assertGreater(self.w.step(self.m,self.t+66),0)
            observed=B.rows(self.db,"SELECT * FROM gold_entry_research")
            self.assertTrue(observed)
            self.assertTrue(all(r["opened"]==self.t+66 and r["confirmation_at"]==self.t+60 for r in observed))
            self.assertTrue(all(r["stop"]<99 for r in observed))
            self.assertEqual(self.w.step(self.m,self.t+67),0)
            self.assertEqual(len(self.rows()),1)
            markers=projection(self.db)
            self.assertEqual({r["kind"] for r in markers},{"zone_watch","zone_entry"})
            entry=next(r for r in markers if r["kind"]=="zone_entry")
            self.assertEqual(entry["latency_s"],6)
            self.assertEqual(entry["zone_color"],"orange")
            self.assertEqual(entry["quote_at"],self.t+66)
            self.assertEqual(entry["plot_at"],self.t+66)
            self.assertAlmostEqual(entry["plot_price"],102.5)
            self.assertEqual(entry["watch_id"],self.rows()[0]["id"])
            with self.db() as con:
                con.execute("UPDATE gold_zone_watch SET top=top+5")
            markers=projection(self.db)
            self.assertFalse(any(m["kind"]=="zone_entry" for m in markers))
            self.assertTrue(any(m["kind"]=="research" and "linkage" in m["reason"] for m in markers))
            self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_paper"),[])
            self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_ideas"),[])
    def test_projection_never_upgrades_missing_or_wrong_quote(self):
        with patch.object(W,"active_zones",return_value=[self.z]):
            self.quote(self.t+2,102);self.w.step(self.m,self.t+2)
            self.quote(self.t+10,100.5);self.w.step(self.m,self.t+10)
            self.m.bars[1].append((self.t,101.4,103,99.8,102.5,10))
            self.quote(self.t+66,102.5)
            self.assertGreater(self.w.step(self.m,self.t+66),0)
        observed=B.rows(self.db,"SELECT * FROM gold_entry_research")[0]
        valid=projection(self.db,as_of=self.t+66)
        self.assertTrue(any(r["kind"]=="zone_entry" for r in valid))
        self.assertFalse(any(r["kind"]=="zone_entry" for r in projection(self.db,as_of=self.t+65)))
        for column,bad in (("quote_at",None),("quote_at",self.t+59),("quote_at",self.t+69),
                           ("quote_mid",None),("quote_mid",120),("spread",None),("spread",-1),
                           ("entry",105),("confirmation_price",100),("rule","other")):
            with self.subTest(column=column,bad=bad):
                with self.db() as con:
                    con.execute(f"UPDATE gold_entry_research SET {column}=?",(bad,))
                projected=projection(self.db,as_of=self.t+66)
                self.assertFalse(any(m["kind"]=="zone_entry" for m in projected))
                diagnostic=next(m for m in projected if m["kind"]=="research")
                self.assertIn("linkage",diagnostic["reason"])
                self.assertNotIn("plot_at",diagnostic)
                with self.db() as con:
                    con.execute(f"UPDATE gold_entry_research SET {column}=?",(observed[column],))
        self.assertTrue(any(r["kind"]=="zone_entry" for r in projection(self.db,as_of=self.t+66)))
        with self.db() as con:
            con.execute("UPDATE gold_zone_watch SET quote_at=?",(self.t-40,))
        self.assertFalse(any(r["kind"] in ("zone_watch","zone_entry") for r in projection(self.db,as_of=self.t+66)))
        self.assertTrue(B.rows(self.db,"SELECT * FROM gold_entry_research"))
        self.assertFalse(B.rows(self.db,"SELECT * FROM scanner_paper"))

    def test_sweep_watch_waits_for_opposite_follow_through(self):
        with patch.object(W,"active_zones",return_value=[self.z]):
            self.quote(self.t+2,102);self.w.step(self.m,self.t+2)
            self.quote(self.t+10,100.5);self.w.step(self.m,self.t+10)
            self.m.bars[1].append((self.t,101.4,103,99.2,102.5,10))
            self.quote(self.t+66,102.5);self.assertEqual(self.w.step(self.m,self.t+66),0)
            self.assertIn("follow-through",self.rows()[0]["reason"])
            self.m.bars[1].append((self.t+60,102.5,104.4,102.3,104.1,10))
            self.quote(self.t+126,104.1);self.assertGreater(self.w.step(self.m,self.t+126),0)
            entry=B.rows(self.db,"SELECT * FROM gold_entry_research")[0]
            self.assertTrue(entry["variant"].endswith("_sweep"))
            self.assertLess(entry["stop"],99)
            self.assertEqual(entry["opened"],self.t+126)

    def test_late_confirmation_and_stale_quote_do_not_create_entry(self):
        with patch.object(W,"active_zones",return_value=[self.z]):
            self.quote(self.t+2,102);self.w.step(self.m,self.t+2)
            self.quote(self.t+10,100.5);self.w.step(self.m,self.t+10)
            self.m.bars[1].append((self.t,101.4,103,99.8,102.5,10))
            self.quote(self.t+86,102.5);self.assertEqual(self.w.step(self.m,self.t+86),0)
            self.assertEqual(B.rows(self.db,"SELECT * FROM gold_entry_research"),[])
            self.m.quote["streaming"]=False;self.assertEqual(self.w.step(self.m,self.t+87),0)
    def test_startup_in_zone_does_not_invent_historical_touch(self):
        with patch.object(W,"active_zones",return_value=[self.z]):
            self.quote(self.t+2,100.5);self.w.step(self.m,self.t+2)
            self.quote(self.t+5,100.6);self.w.step(self.m,self.t+5)
            self.assertEqual(self.rows(),[])
    def test_sell_reclaim_and_stop_beyond_supply(self):
        w={"id":1,"side":"SELL","color":"blue","top":105.,"bottom":103.,"born":self.t-600,"opened":self.t+5}
        g=W.candidate(w,(self.t,103.5,105.2,101.5,101.7,30),1,
                      {"bid":101.6,"ask":101.8},self.t+66,2)
        self.assertIsNotNone(g);self.assertGreater(g["structural_stop"],105.2)
        self.assertIsNone(W.candidate(w,(self.t,103.5,105.2,101.5,101.7,30),1,
                                      {"bid":91.6,"ask":91.8},self.t+66,2))
    def test_targeted_close_refresh_only_oanda_gold_and_no_duplicate_requests(self):
        src=SRC.Sources(lambda:("unused","unused","unused"))
        src.mode="oanda";self.m.sym="XAUUSD";self.m.fetched={}
        src.markets={"XAUUSD":self.m,"EURUSD":SimpleNamespace(sym="EURUSD")}
        self.quote(self.t+7,102)
        with patch.object(src,"_oanda_candles",new_callable=AsyncMock) as fetch:
            asyncio.run(src.refresh_gold_candles(None,self.t+7))
            self.assertEqual({call.args[3] for call in fetch.await_args_list},{1,5,15})
            self.assertTrue(all(call.args[2] is self.m for call in fetch.await_args_list))
            asyncio.run(src.refresh_gold_candles(None,self.t+8))
            self.assertEqual(fetch.await_count,3)
            self.m.quote["streaming"]=False
            asyncio.run(src.refresh_gold_candles(None,self.t+20))
            self.assertEqual(fetch.await_count,3)

    def test_holiday_week_profile_not_discarded(self):
        first=dt.datetime(2026,12,21,0,tzinfo=SDP.NY).timestamp()
        rows=[(first+i*600,100,101,99,100,20) for i in range(3*144+13*6)]
        next_week=dt.date(2026,12,28)
        self.assertTrue(SDP.completed_profile(rows,dt.date(2026,12,21),next_week))
        self.assertFalse(SDP.completed_profile(rows,dt.date(2026,12,14),dt.date(2026,12,21)))

if __name__=="__main__":unittest.main()
