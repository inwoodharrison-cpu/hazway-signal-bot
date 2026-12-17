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

if __name__ == "__main__": unittest.main()
