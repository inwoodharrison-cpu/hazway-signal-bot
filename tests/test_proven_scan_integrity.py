import json
import tempfile
import unittest
from pathlib import Path

from tools import proven_scan as P


class ProvenScreenIntegrity(unittest.TestCase):
    def test_earlier_candles_do_not_change_with_future_prices(self):
        with tempfile.TemporaryDirectory() as d:
            paths = [Path(d) / n for n in ("gold", "silver", "dxy")]
            rows = [[300, 100, 102, 99, 101, 10], [600, 101, 103, 100, 102, 10]]
            for p in paths:
                p.write_text(json.dumps(rows[:1]))
            before = P.load(*paths)
            for p in paths:
                p.write_text(json.dumps(rows))
            after = P.load(*paths)
            self.assertEqual(before, after[:1])
            self.assertEqual(after[1]["close"], 102)

    def test_rejects_bad_market_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "data"
            row = [300, 100, 102, 99, 101, 10]
            for rows in ([row, row], [[301, *row[1:]]],
                         [[300, 100, 98, 99, 101, 10]], [[300, 100, 102, 99, 101, float("nan")]]):
                p.write_text(json.dumps(rows))
                with self.assertRaises(ValueError):
                    P._rows(p)

    def test_research_cannot_replace_approved_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "proven.json"
            p.write_text("approved")
            alias = Path(d) / "alias.json"
            alias.symlink_to(p)
            for target in (p, alias):
                with self.assertRaises(ValueError):
                    P.write_report(target, {})
            self.assertEqual(p.read_text(), "approved")
            report = Path(d) / "research_candidates.json"
            P.write_report(report, {"meta": {"validation_state": "research_only"}})
            self.assertEqual(json.loads(report.read_text())["meta"]["validation_state"], "research_only")

    def test_bad_outcomes_and_thin_holdout_fail(self):
        for result in ([(float("nan"), 100)], [(1, -1)], [(1, 1001)]):
            with self.assertRaises(ValueError):
                P.summarise(result, 0, 1000)
        st = P.summarise([(1, 100)] * 20 + [(1, 400)] * 20 + [(1, 900)], 0, 1000)
        passed, why = P.verdict(st)
        self.assertFalse(passed)
        self.assertIn("fewer than 12 trades in a time split", why)

    def test_sufficient_screen_evidence_is_not_independent_validation(self):
        st = P.screen_result([(1, t) for t in range(10, 1000, 20)], 0, 1000)
        self.assertTrue(st["screen_pass"])
        self.assertFalse(st["proven"])
        self.assertEqual(st["armed_sessions"], [])
        self.assertEqual(st["first8m_trades"] + st["last4m_trades"], st["trades"])
