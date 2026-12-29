import os, sqlite3, tempfile, unittest
import playbook, playbook_alerts as PA
from test_playbook_parity import candles

def rows_of(d, end):
    return {d["t"][i]: (d["o"][i], d["h"][i], d["l"][i], d["c"][i], 0, i < end - 1) for i in range(end)}

class Alerts(unittest.TestCase):
    def setUp(self):
        self.f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); self.f.close()
        def db():
            c = sqlite3.connect(self.f.name); c.row_factory = sqlite3.Row; return c
        self.db = db; PA.init(db)
    def tearDown(self): os.unlink(self.f.name)
    def find(self):
        for seed in range(30):
            d = candles(seed)
            for end in range(300, 900):
                a = playbook.analyse({k: v[:end] for k, v in d.items()}, 60, "swing")
                if a["alert"]: return d, end, a
        self.fail("no alert-grade setup in the generated candles")
    def test_one_alert_then_quiet_then_settles(self):
        d, end, a = self.find(); rows = rows_of(d, end); now = d["t"][end - 1] + 60
        got = PA.decide(self.db, rows, now)
        self.assertIsNotNone(got); side, plan, bar_t, _ = got
        title, body = PA.message(side, plan)
        self.assertTrue(title.startswith(side + " NOW")); self.assertIn("Entry", body); self.assertIn("SL", body); self.assertIn("TP1", body)
        self.assertIsNone(PA.decide(self.db, rows, now + 120), "same candle must not alert twice")
        self.assertIsNone(PA.decide(self.db, rows, now + 3600), "cooldown holds the same side back")
        # price runs to TP1 after the alert -> settled as tp1
        t = d["t"][end - 1] + 3600; hi = plan["tp1"] + 1 if side == "BUY" else plan["tp1"] - 1
        later = dict(rows); later[t] = (plan["entry"], max(hi, plan["entry"]), min(hi, plan["entry"]), hi, 0, True)
        PA.settle(self.db, later, now + 7200)
        with self.db() as con: self.assertEqual(con.execute("SELECT outcome FROM playbook_alerts").fetchone()[0], "tp1")
    def test_stale_or_looking_never_alerts(self):
        d, end, a = self.find(); rows = rows_of(d, end)
        self.assertIsNone(PA.decide(self.db, rows, d["t"][end - 1] + 5 * 3600), "stale candles (market shut) stay quiet")
        for e in range(300, 420):
            r = rows_of(d, e)
            if not playbook.analyse({k: v[:e] for k, v in d.items()}, 60, "swing")["alert"]:
                self.assertIsNone(PA.decide(self.db, r, d["t"][e - 1] + 60))
if __name__ == "__main__": unittest.main()
