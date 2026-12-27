"""Paper-to-live branches from the silent-fallback audit (G25). Never sets production SCANNER_LIVE."""
import os
import types
import unittest
from pathlib import Path
from unittest import mock

from scanner import book as B
from scanner import lab as L
from tests.test_scanner import Base, NOW
import strategy_direct as SD

FY = {"ok": True, "r": 12.0, "n": 200, "years": 5, "why": None}
EA = Path(__file__).resolve().parent.parent / "mt5" / "Hazway_Bridge_EA.mq5"


class PaperToLive(Base):
    def tearDown(self):
        for k in ("SCANNER_LIVE", "SCANNER_AUTO_LIVE"):
            os.environ.pop(k, None)
        super().tearDown()

    def test_yahoo_delayed_stops_at_gate_2_even_with_the_live_switch(self):
        os.environ["SCANNER_LIVE"] = "1"
        c = self.card(source="yahoo", held="delayed price only", live=True)
        v = B.run_gates(c, self.ctx(proof={"PULLBACK": {"proven": True, "five_year": FY}}))
        self.assertEqual((v["gate"], v["pass"]), (2, False))
        self.assertIn("delayed", v["why"])
        self.assertNotEqual(v.get("kind"), "live")

    def test_gold_group_live_does_not_turn_scanner_live(self):
        with mock.patch.dict(os.environ, {"HAZWAY_SIGNAL_MODE": "live", "SCANNER_LIVE": "0", "SCANNER_AUTO_LIVE": "0"}):
            self.assertFalse(B.rules()["live"])
            self.assertFalse(B.rules()["auto_live"])
            self.assertFalse(SD.enabled("live"))
            self.assertTrue(SD.enabled("paper"))
            v = B.run_gates(self.card(), self.ctx(proof={"PULLBACK": {"proven": True, "five_year": FY}}))
            self.assertEqual(v.get("kind"), "demo")

    def test_held_stretch_fade_stays_blocked_with_the_live_switch(self):
        os.environ["SCANNER_LIVE"] = "1"
        why = L.HELD[("INDICES", "Stretch fade")]
        c = self.card(origin="lab", strategy_ok=True, passed=False, held=why, five_year=FY,
                      plan={**self.PLAN, "tag": "Stretch fade"})
        v = B.run_gates(c, self.ctx(bridge=self.bridge(demo=False)))
        self.assertFalse(v["pass"])
        self.assertNotEqual(v.get("kind"), "live")
        trial = self.card(origin="lab", strategy_ok=True, passed=False, five_year=FY)
        v = B.run_gates(trial, self.ctx(bridge=self.bridge(demo=False)))
        self.assertEqual((v["gate"], v["pass"]), (4, False))

    def test_proven_scanner_owner_yes_marks_live_and_ea_still_defaults_to_block(self):
        os.environ["SCANNER_LIVE"] = "1"
        real = self.bridge(demo=False)
        v = B.run_gates(self.card(), self.ctx(bridge=real, proof={"PULLBACK": {"proven": True, "five_year": FY}}))
        self.assertEqual(v["kind"], "live")
        iid = B.queue(self.db, self.card(), v, NOW)
        ok, _ = B.decide(self.db, iid, True, "web", self.ctx(bridge=real), self.Q, NOW + 5)
        self.assertTrue(ok)
        line = B.take_orders(self.db, NOW + 8, self.ctx(bridge=real))[0]
        f = line.split("|")
        self.assertEqual(f[9], "0")
        src = EA.read_text()
        self.assertRegex(src, r"InpAllowRealAccount\s*=\s*false")
        self.assertIn('f[9] != "0" || !InpAllowRealAccount', src)
        self.assertRegex(src, r"InpMaxRiskPct\s*=\s*1\.0")
        self.assertIn("MathMin(1.0, InpMaxRiskPct)", src)
        self.assertIn("offered", src)
        self.assertIn('\\"offered\\":[', src)
        self.assertRegex(src, r"InpDailyStopPct\s*=\s*2\.0")
        self.assertIn("MathMin(4, InpMaxOpen)", src)

    def test_auto_live_end_to_end_on_a_real_account(self):
        from scanner.service import Scanner
        real = self.bridge(demo=False)
        os.environ.update(SCANNER_LIVE="1", SCANNER_AUTO_LIVE="1")
        v = B.run_gates(self.card(), self.ctx(bridge=real, auto=True,
                                              proof={"PULLBACK": {"proven": True, "five_year": FY}}))
        self.assertEqual(v["kind"], "live")
        iid = B.queue(self.db, self.card(), v, NOW)
        sc = types.SimpleNamespace(auto=True, paused=False, S=types.SimpleNamespace(db=self.db),
                                   live_bridge=lambda now: real,
                                   decide=lambda i, yes, who: B.decide(self.db, i, yes, who,
                                                                       self.ctx(bridge=real, auto=True),
                                                                       self.Q, NOW + 5))
        self.assertTrue(Scanner.run_auto(sc, iid, NOW + 5))
        self.assertEqual(B.ideas(self.db)[0]["decided_by"], "auto")
        line = B.take_orders(self.db, NOW + 8, self.ctx(bridge=real))[0]
        self.assertEqual(line.split("|")[9], "0")
        os.environ["SCANNER_AUTO_LIVE"] = "0"
        with self.db() as con:
            con.execute("DELETE FROM scanner_ideas")
        iid = B.queue(self.db, self.card(), v, NOW)
        with self.db() as con:
            con.execute("UPDATE scanner_ideas SET kind='live', state='APPROVED', decided=?, decided_by='auto', account=?",
                        (NOW + 5, B.account_of(real)))
        self.assertEqual(B.take_orders(self.db, NOW + 8, self.ctx(bridge=real)), [])
        self.assertIn("real account is not cleared", B.ideas(self.db)[0]["reason"])

    def test_five_year_fail_closed_even_with_the_live_switch(self):
        os.environ["SCANNER_LIVE"] = "1"
        real = self.bridge(demo=False)
        v = B.run_gates(self.card(origin="lab", strategy_ok=True, passed=True), self.ctx(bridge=real))
        self.assertEqual((v["gate"], v["pass"]), (4, False))
        self.assertIn("five years", v["why"])
        lose = {"ok": False, "r": -4.0, "n": 200, "years": 5, "why": "not profitable over the last five years"}
        v = B.run_gates(self.card(origin="lab", strategy_ok=True, passed=True, five_year=lose),
                        self.ctx(bridge=real))
        self.assertFalse(v["pass"])


class ProcessSignalMode(unittest.TestCase):
    def test_import_time_signal_mode_stays_until_restart(self):
        import go_live
        host = types.SimpleNamespace(SIGNAL_MODE="paper", SCANNER=None, db=None)
        with mock.patch.dict(os.environ, {"HAZWAY_SIGNAL_MODE": "live"}):
            m = go_live.signal_modes(host)
            self.assertEqual(m, {"process": "paper", "env": "live", "stale": True})


if __name__ == "__main__":
    unittest.main()
