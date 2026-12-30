from unittest import mock
import os, sqlite3, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paper_lineup as PL, skipped as SK, strong_policy as SP, strategies as SG

class Chase(unittest.TestCase):
    T = 1_800_000_000
    def check(self, px, **extra):
        sig = dict(side="BUY", tf="5", time=self.T, entry=4000., sl=3995., tp1=4010., tp2=4015., **extra)
        t = self.T + 300
        mins = [dict(time=x, open=4000., high=4002., low=3999., close=4000.) for x in range(self.T, t + 60, 60)]
        return SP.timing_block(sig, mins, t + 65, dict(status="STREAMING", streaming=True, timestamp=t + 64, price=px), .25)
    def test_without_allowance_unchanged(self):
        self.assertEqual(self.check(4001.), "price outside original entry zone")
    def test_inside_allowance(self):
        self.assertIsNone(self.check(4001., chase_limit=4001.5))
    def test_beyond_allowance(self):
        self.assertEqual(self.check(4001.6, chase_limit=4001.5), "price outside original entry zone")
    def test_limit_both_sides(self):
        self.assertEqual(SP.chase_limit(dict(side="SELL", entry=4000, sl=4005)), 3998.5)
    def test_rebase(self):
        s = dict(side="BUY", entry=4000., sl=3995., tp1=4010., tp2=4015., risk_pips=50, chase_limit=4001.5)
        r = SP.rebase_to_market(s, {"price": 4001.})
        self.assertEqual((r["entry"], r["sl"], r["tp1"], r["tp2"], r["risk_pips"]), (4001., 3995., 4013., 4019., 60.))
        self.assertIs(SP.rebase_to_market(s, {"price": 3999.}), s)
        self.assertIs(SP.rebase_to_market(s, {"price": 4002.}), s)

class Focus(unittest.TestCase):
    def test_paper_only_two(self):
        out = PL.focus({"by_session": {"ASIA": ["x"]}}, SG, "paper")
        self.assertEqual({n for v in out["by_session"].values() for n in v}, set(PL.CORE))
        with mock.patch.dict("os.environ", {"HAZWAY_CORE": "0"}):
            wide = PL.focus({"by_session": {"ASIA": ["x"]}}, SG, "paper")
        self.assertTrue(all(v[:len(PL.FOCUS)] == PL.FOCUS for v in wide["by_session"].values()))
        base = {"by_session": {"ASIA": ["x"]}}
        self.assertIs(PL.focus(base, SG, "live"), base)

class Skipped(unittest.TestCase):
    # Older assumed-entry results remain exactly as stored, but never
    # evaluated under the new observed-entry research contract.
    def test_legacy_report_splits_without_recertification(self):
        con=sqlite3.connect(":memory:"); self.addCleanup(con.close)
        con.execute("CREATE TABLE signals(raw TEXT)")
        SK.schema(con)
        a=dict(strat="A",time=5700,tf="5",side="BUY",entry=4000.,sl=3995.,tp1=4010.,tp2=4015.)
        b={**a,"strat":"B"}
        for sig,why in ((a,None),(b,"team said no")):
            con.execute("""INSERT INTO skipped_setups(key,confirmed_at,strat,tf,side,entry,sl,tp1,tp2,reason,status,r)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (SK.key(sig),6000,sig["strat"],"5","BUY",4000.,3995.,4010.,4015.,why,"SL",-1.05))
        con.execute("INSERT INTO signals VALUES(?)", ('{"strat":"A","time":5700,"side":"BUY"}',))
        SK.advance(con,[],9000)
        r=SK.report(con,now=9000)
        self.assertEqual((r["legacy"]["taken"]["lost"],r["legacy"]["skipped"]["lost"]),(1,1))
        self.assertEqual((r["taken"]["finished"],r["skipped"]["finished"]),(0,0))
        self.assertIn("team said no",[x["reason"] for x in r["rows"]])
        self.assertIsNone(SK.outcome({"confirmed_at":6000},[],9000))

if __name__ == "__main__": unittest.main()
