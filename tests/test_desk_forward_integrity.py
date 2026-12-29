"""Offline regression tests for prospective research candle integrity."""
import unittest
from desk_forward import paper_result, COST_PRICE

START=600
PLAN={"entry":100,"sl":94,"tp1":106,"tp2":112}
SIG={"side":"BUY"}
def bar(t,lo=101,hi=103,**extra):
    return {"time":t,"low":lo,"high":hi,**extra}
def run(rows, now=900, sig=SIG):
    return paper_result(sig,PLAN,rows,START-1,now)

class ForwardIntegrity(unittest.TestCase):
    def test_invalid_direction_is_not_a_sell(self):
        self.assertEqual(run([bar(600)],sig={"side":"UNKNOWN"}),{"status":"invalid"})

    def test_conflicting_duplicate_cannot_choose_profitable_bar(self):
        rows=[bar(600,99,101),bar(660,93,102),bar(660,100,113)]
        for ordered in (rows,rows[::-1]):
            self.assertEqual(run(ordered),{"status":"data_gap"})

    def test_identical_duplicate_is_harmless(self):
        rows=[bar(600,99,101),bar(660,100,113),bar(660,100,113)]
        self.assertEqual(run(rows)["status"],"TP2")

    def test_gap_missing_after_entry_not_awarded_target(self):
        self.assertEqual(run([bar(600,99,101),bar(720,101,113)]),{"status":"data_gap"})

    def test_bad_or_incomplete_candle_is_not_price_evidence(self):
        for invalid in (bar(660,101,99),bar(660,float("nan"),113),
                        bar(660,100,113,complete=False),bar(660,100,113,close=200)):
            with self.subTest(invalid=invalid):
                self.assertEqual(run([bar(600,99,101),invalid,bar(720)]),{"status":"data_gap"})

    def test_stop_first_if_same_minute_hits_both(self):
        result=run([bar(600,99,101),bar(660,93,113)])
        self.assertEqual(result["status"],"SL")
        self.assertAlmostEqual(result["R"],round(-1-COST_PRICE/6,4))

    def test_entry_expiry_does_not_require_later_unrelated_candle(self):
        self.assertEqual(run([bar(600),bar(660),bar(720)],780),{"status":"unfilled"})

    def test_missing_minute_before_expiry_is_unknown(self):
        self.assertEqual(run([bar(600),bar(720)],780),{"status":"data_gap"})

    def test_incomplete_latest_minute_not_processed(self):
        self.assertIsNone(run([bar(600,99,101),bar(660,93,113)],690))

if __name__=="__main__":
    unittest.main()
