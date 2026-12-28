import datetime as dt
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scanner import book as B
from scanner import goldrules as R

UK = lambda ts: dt.datetime.fromtimestamp(float(ts), ZoneInfo("Europe/London"))
T0 = 1_000 * 86400


class RetestEntryTests(unittest.TestCase):
    """A signal is not chased: price retests, is rejected, and only then is there an entry."""

    def setUp(self):
        self.real = R.signals
        self.sig = {"rule": "gold-pull4", "core": True, "side": "SELL", "risk": 40.0, "rr": 10.0, "trail": 60.0, "bar": T0 - 14400}
        R.signals = lambda bars, at, london, price=None: [dict(self.sig)] if at == T0 else []
        self.addCleanup(setattr, R, "signals", self.real)

    def bars(self, *m15):
        lead = [(T0 - 900, 3605, 3606, 3599, 3600)]                     # the signal closed through 3610, the last candle's low
        return {240: [(T0 - 28800, 3630, 3650, 3610, 3640), (T0 - 14400, 3640, 3645, 3598, 3600)], 60: [], 1440: [],
                15: [(T0 - 1800, 3606, 3607, 3604, 3605)] + lead + [(T0 + 900 * i, *x) for i, x in enumerate(m15)]}

    def test_no_entry_at_the_low(self):
        bars = self.bars((3600, 3601, 3590, 3592))
        self.assertEqual(R.entries(bars, T0 + 900, UK), [])
        self.assertEqual([fill for _, fill in R._setups(bars, T0 + 900, UK)], [None])

    def test_entry_after_retest_and_rejection(self):
        bars = self.bars((3600, 3608, 3598, 3607), (3607, 3612, 3606, 3611), (3611, 3613, 3601, 3602))
        got = R.entries(bars, T0 + 2700, UK)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["stop"], 3640.0)
        self.assertEqual(R.entries(bars, T0 + 2700 + R.FRESH + 900, UK), [])      # an old rejection is not chased either

    def test_broken_before_the_retest_is_dropped(self):
        bars = self.bars((3600, 3645, 3598, 3642), (3642, 3643, 3610, 3612))
        self.assertEqual(R.entries(bars, T0 + 1800, UK), [])


class OwnerExitTests(unittest.TestCase):
    def test_owner_exits_are_off_until_he_says(self):
        self.assertFalse(B.GOLD_OWNER_EXITS)

    @patch.object(B, "GOLD_OWNER_EXITS", True)
    def test_target_is_capped_and_the_stop_follows_after_80_pips(self):
        p = B.cap_gold({"entry": 3600.0, "stop": 3640.0, "target": 3200.0, "rr": 10.0}, "SELL")
        self.assertEqual((p["target"], p["lock"]), (3565.0, 3.0))
        self.assertFalse(B.open_ended(p))
        t = {"side": "SELL", "entry": 3600.0, "stop": 3640.0, "lock": 3.0, "trail": 0}
        self.assertEqual(B.stop_now({**t, "best": 3593.0}), 3640.0)       # 70 pips up: the stop has not moved
        self.assertEqual(B.stop_now({**t, "best": 3590.0}), 3593.0)       # 100 pips up: 30 pips behind


class OpenEndedTests(unittest.TestCase):
    def test_placeholder_targets_are_not_real_targets(self):
        self.assertTrue(B.open_ended({"rr": 10.0}))
        self.assertTrue(B.open_ended({"rr": 3, "trail": 12.0}))
        self.assertFalse(B.open_ended({"rr": 3, "trail": 0}))


class PaperResetTests(unittest.TestCase):
    def test_runs_once_and_sets_the_old_rows_aside(self):
        import os, sqlite3, tempfile
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        db = lambda: sqlite3.connect(path)
        with db() as con: con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT)")
        B.init(db)
        add = lambda: db().execute("INSERT INTO scanner_paper(opened,sym,side,setup,status,r) VALUES(1,'XAUUSD','SELL','x','STOP',-1)").connection.commit()
        count = lambda t: db().execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        add()
        self.assertTrue(B.reset_paper_once(db))
        self.assertEqual((count("scanner_paper"), count("scanner_paper_before_20261228")), (0, 1))
        add()
        self.assertFalse(B.reset_paper_once(db))
        self.assertEqual(count("scanner_paper"), 1)


class FreshEntryLifecycleTests(RetestEntryTests):
    def test_stop_hit_after_confirmation_cannot_be_reentered(self):
        rows = self.bars((3600, 3612, 3599, 3609), (3610, 3612, 3599, 3602),
                         (3602, 3645, 3600, 3601))
        self.assertEqual(R.entries(rows, T0+2700, UK, (3600,3601)), [])

    def test_no_chasing_then_new_retest_is_eligible(self):
        first = [(3600,3611,3598,3609),(3609,3612,3599,3602)]
        rows = self.bars(*first)
        self.assertEqual(R.entries(rows,T0+1800,UK,(3585,3585.2)),[])
        # Initial rejection is stale, but the original setup is not invalid.
        rows = self.bars(*first,(3602,3603,3599,3600),(3600,3605,3598,3601),
                         (3601,3611,3600,3608),(3608,3612,3601,3604))
        shadow=[]
        got=R.entries(rows,T0+5400,UK,(3604,3604.2),shadow)
        self.assertEqual(got,[])   # re-arm is research until evidence clears it
        rearm=[g for g in shadow if g["variant"]=="rearm_retest"]
        self.assertEqual(len(rearm),1)
        self.assertEqual(rearm[0]["confirmation_at"],T0+5400)

    def test_research_variants_do_not_become_production_calls(self):
        rows = self.bars((3600,3613,3598,3609),(3609,3613,3597,3601))
        shadow=[]
        main=R.entries(rows,T0+1800,UK,(3601,3601.2),shadow)
        self.assertEqual(len(main),1)
        self.assertEqual(main[0]["variant"],"current_retest")
        self.assertIn("zone_reclaim", [g["variant"] for g in shadow])
        self.assertNotIn("reclaim_second_touch", [g["variant"] for g in shadow])

    def test_next_candle_close_confirms_before_shadow_entry(self):
        rows=self.bars((3600,3613,3598,3609),(3609,3613,3597,3601),(3601,3602,3590,3592))
        early=[]; R.entries(rows,T0+2699,UK,(3592,3592.2),early)
        self.assertNotIn("next_candle_break", [g["variant"] for g in early])
        shadow=[]; R.entries(rows,T0+2700,UK,(3592,3592.2),shadow)
        cand=[g for g in shadow if g["variant"]=="next_candle_break"]
        self.assertEqual(len(cand),1)
        self.assertEqual(cand[0]["confirmation_at"],T0+2700)

    def test_quote_already_through_stop_is_not_executable(self):
        rows = self.bars((3600,3612,3598,3609),(3609,3612,3598,3602))
        self.assertEqual(R.entries(rows,T0+1800,UK,(3639.9,3640.1)),[])

    def test_unfinished_retest_never_qualifies(self):
        rows=self.bars((3600,3612,3598,3609),(3609,3612,3598,3602))
        self.assertEqual(R.entries(rows,T0+1799,UK,(3602,3602.2)),[])


if __name__ == "__main__":
    unittest.main()
