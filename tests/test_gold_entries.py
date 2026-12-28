import datetime as dt
import unittest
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
        lead = [(T0 - 900, 3605, 3606, 3599, 3600)]
        return {240: [(T0 - 14400, 3640, 3645, 3598, 3600)], 60: [], 1440: [],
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


if __name__ == "__main__":
    unittest.main()
