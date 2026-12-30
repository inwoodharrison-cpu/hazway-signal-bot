import sqlite3, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import group_board as G

T0 = 1_800_000_000 // 60 * 60
always = lambda t: True
def bars(*ohl):
    return [dict(time=T0 + 60 * (i + 1), open=o, high=h, low=l) for i, (o, h, l) in enumerate(ohl)]
def sig(kind="market", side="BUY", entry=4000., sl=3990., tp=4010.):
    return dict(published=T0, side=side, kind=kind, entry=entry, sl=sl, tp1=tp)
def run(s, c): return G.replay(s, c, always, T0 + 10**6)

class Replay(unittest.TestCase):
    def test_market_win_pays_spread(self):
        status, r = run(sig(), bars((4000, 4001, 3999), (4001, 4011, 4000)))
        self.assertEqual(status, "TP1"); self.assertLess(r, 1)
    def test_both_in_one_minute_is_loss(self):
        self.assertEqual(run(sig(), bars((4000, 4011, 3989)))[0], "SL")
    def test_target_without_fill_is_not_a_win(self):
        c = bars(*[(4005, 4012, 4004)] * 61)
        self.assertEqual(run(sig("limit"), c), ("never filled", None))
    def test_target_in_fill_minute_not_credited(self):
        self.assertEqual(run(sig("limit"), bars((4005, 4011, 3999))), (None, None))
    def test_sell_stop_uses_ask(self):
        s = sig(side="SELL", sl=4010., tp=3990.)
        self.assertEqual(run(s, bars((4000, 4001, 3999), (4005, 4009.9, 4004)))[0], "SL")
    def test_gap_through_stop_is_worse_than_1R(self):
        self.assertLess(run(sig(), bars((4000, 4001, 3999), (3980, 3982, 3978)))[1], -1)
    def test_floating_loser_closed_after_24h(self):
        status, r = run(sig(), bars(*[(3995, 3997, 3993)] * 1500))
        self.assertEqual(status, "24h close"); self.assertLess(r, 0)
    def test_missing_prices(self):
        c = bars((4000, 4001, 3999)); c.append(dict(time=T0 + 3600, open=4000, high=4020, low=4000))
        self.assertEqual(run(sig(), c), ("no data", None))
    def test_closed_market_gap_is_fine(self):
        c = bars((4000, 4001, 3999)); c.append(dict(time=T0 + 3600, open=4005, high=4020, low=4004))
        t = lambda x: x <= T0 + 60 or x >= T0 + 3600
        self.assertEqual(G.replay(sig(), c, t, T0 + 10**6)[0], "TP1")

class Capture(unittest.TestCase):
    CALL = "BUY GOLD NOW 4000\nSL 3990\nTP1 4010"
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        G.ingest(self.con, "chan", [dict(id=1, time=T0 - 90, text=self.CALL)], T0)
    def poll(self, posts, now): G.ingest(self.con, "chan", posts, now)
    def b(self): return G.board(self.con)[0]
    def test_history_not_scored(self):
        self.assertEqual(self.b()["calls"], 0)
    def test_live_call_counted(self):
        self.poll([dict(id=2, time=T0 + 100, text=self.CALL)], T0 + 200)
        self.assertEqual(self.b()["calls"], 1)
    def test_seen_late_not_counted(self):
        self.poll([dict(id=2, time=T0 + 100, text=self.CALL)], T0 + 5000)
        self.assertEqual(self.b()["calls"], 0)
    def test_edit_flagged_original_kept(self):
        p = dict(id=2, time=T0 + 100, text=self.CALL)
        self.poll([p], T0 + 200); self.poll([{**p, "text": self.CALL.replace("4010", "4002")}], T0 + 300)
        t = self.b()["trades"][0]; self.assertTrue(t["edited"]); self.assertEqual(t["tp1"], 4010)
    def test_delete_flagged_after_two_polls(self):
        ps = [dict(id=i, time=T0 + 100 + i, text=self.CALL) for i in (2, 3, 4)]
        self.poll(ps, T0 + 200)
        for n in (300, 400): self.poll([ps[0], ps[2]], T0 + n)
        self.assertEqual(self.b()["deleted"], 1); self.assertEqual(self.b()["calls"], 3)

class Parse(unittest.TestCase):
    def test_reply_quote_ignored(self):
        page = '''<div data-post="chan/9"><div class="tgme_widget_message_text js-message_reply_text">BUY GOLD 4000</div>
        <div class="tgme_widget_message_text js-message_text" dir="auto">TP hit<br/>nice</div>
        <time datetime="2026-12-16T10:00:00+00:00"></time></div>'''
        self.assertEqual(G.parse_page(page)[0]["text"], "TP hit\nnice")
    def test_order_kind(self):
        self.assertEqual(G.order_kind("BUY LIMIT 4000"), "limit")
        self.assertEqual(G.order_kind("SELL GOLD 4000 stop loss 4010"), "market")

class CaptureTimeReplay(unittest.TestCase):
    def test_no_win_before_observation(self):
        s={**sig(), "first_seen":T0+120}
        c=bars((4000,4011,3999),(4000,4011,3999),(4000,4001,3989))
        self.assertEqual(run(s,c)[0],"SL")
    def test_capture_range_not_chased(self):
        s={**sig(),"first_seen":T0,"text":"BUY GOLD NOW 4000–4002 SL 3990 TP1 4010"}
        self.assertEqual(G.advertised_range(s["text"]),(4000,4002))
        # Price already beyond the range; target hit before a later eligible opening does not count.
        c=bars((4006,4011,4005),(4000,4001,3999),(4003,4011,4002))
        result=run(s,c);self.assertEqual(result[0],"TP1")
        self.assertGreater(result[1],.8)
        self.assertEqual(run(s,bars(*[(4006,4012,4005)]*61)),("never filled",None))
    def test_invalid_advertised_range_is_not_ranked(self):
        s={**sig(),"first_seen":T0,"text":"BUY GOLD 3990-4002 SL 3990 TP1 4010"}
        self.assertEqual(run(s,bars((4000,4011,3999))),("invalid advertised range",None))
    def test_strict_single_missing_minute_invalid(self):
        s={**sig(), "first_seen":T0}
        c=bars((4000,4001,3999))
        c.append(dict(time=T0+180, open=4000,high=4012,low=3999))
        self.assertEqual(run(s,c),("no data",None))
    def test_ambiguous_limit_target_not_credited(self):
        s={**sig("limit"),"first_seen":T0}
        self.assertEqual(run(s,bars((4005,4011,3999))),("ambiguous fill",None))
    def test_invalid_price_not_scored(self):
        self.assertEqual(run({**sig(),"first_seen":T0},bars((4000,float("nan"),3990))),("no data",None))

class BoardV2(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        G.ingest(self.con,"chan",[dict(id=1,time=T0-60,text=Capture.CALL)],T0)
        self.now=T0+120
        G.ingest(self.con,"chan",[dict(id=2,time=T0+60,text=Capture.CALL)],self.now)
    def test_legacy_retained_but_not_in_new_ranking(self):
        self.con.execute("UPDATE gb_posts SET status='TP1',r=2 WHERE msg_id=2")
        b=G.board(self.con,now=self.now)[0]
        self.assertEqual((b["calls"],b["legacy_closed"],b["closed"],b["legacy_net_r"]),(1,1,0,2))
        self.assertEqual(b["trades"][0]["status"],"awaiting replay")
    def test_strict_results_and_poll_data(self):
        self.con.execute("INSERT INTO gb_evaluation VALUES(?,?,?,?,?)",("chan",2,"SL",-1,self.now))
        b=G.board(self.con,now=self.now)[0]
        self.assertEqual((b["wins"],b["losses"],b["net_r"],b["coverage"],b["feed_status"]),(0,1,-1,100,"fresh"))
        G.poll_status(self.con,"chan",self.now+5,False)
        b=G.board(self.con,now=self.now+5)[0]
        self.assertEqual((b["last_success"],b["feed_status"]),(self.now,"unavailable"))
        self.assertEqual(G.board(self.con,days=1,now=self.now+86401)[0]["calls"],0)
    def test_recap_not_a_signal(self):
        G.ingest(self.con,"chan",[dict(id=3,time=T0+180,text=Capture.CALL+" TP1 hit")],T0+240)
        self.assertEqual(G.board(self.con,now=T0+240)[0]["calls"],1)
    def test_missing_not_usable(self):
        self.con.execute("INSERT INTO gb_evaluation VALUES(?,?,?,?,?)",("chan",2,"no data",None,self.now))
        b=G.board(self.con,now=self.now)[0]
        self.assertEqual((b["coverage"],b["closed"],b["outcomes"]),(0,0,{"no data":1}))

class ApiV2(unittest.TestCase):
    def test_api_and_page_contract(self):
        import tempfile
        from types import SimpleNamespace
        from contextlib import closing
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/"test.db")
            with closing(sqlite3.connect(path)) as con:
                G.ingest(con,"chan",[dict(id=1,time=T0-60,text=Capture.CALL)],T0)
                G.ingest(con,"chan",[dict(id=2,time=T0+60,text=Capture.CALL)],T0+120)
                con.commit()
            app=FastAPI()
            G.install(SimpleNamespace(app=app,db=lambda:sqlite3.connect(path)))
            client=TestClient(app)
            response=client.get("/api/groups")
            self.assertEqual(response.status_code,200)
            data=response.json()
            self.assertEqual(data["method"],"capture-time-v2")
            self.assertEqual(data["groups"][0]["calls"],1)
            self.assertEqual(client.get("/api/groups?days=2").status_code,400)
            self.assertIn("Group intelligence.",client.get("/groups").text)
            self.assertEqual(client.get("/api/groups?days=7").json()["days"],7)

if __name__ == "__main__": unittest.main()
