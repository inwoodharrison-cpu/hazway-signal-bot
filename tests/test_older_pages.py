import datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agents, city_desk
U = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc)


class OlderPages(unittest.TestCase):
    def test_every_strategy_that_can_close_a_trade_has_an_expected_result(self):
        self.assertEqual(set(city_desk.SHORT.values()) - set(city_desk.EXPECTED_AVG), set())
        row = {"id": 1, "status": "SL", "setup": "Liquidity sweep 15m (wick 0.6)", "received": "2026-12-10T12:00:00+00:00", "upd_bar": int(U(2026, 12, 10, 13).timestamp()), "r_out": None, "side": "BUY", "entry": 100.0, "sl": 99.0, "tp1": 102.0, "tp2": 105.0}
        self.assertEqual(city_desk.ghost([row], U(2026, 12, 25, 12))["n"], 1)

    def test_gold_is_shut_on_holidays(self):
        ok = lambda *a: agents.market_status(U(*a))
        self.assertFalse(ok(2026, 12, 25, 19)[0]); self.assertIn("reopens Sun 23:05", ok(2026, 12, 25, 19)[1])                # Christmas is a Friday, so it stays shut to Sunday
        self.assertTrue(ok(2026, 12, 24, 15)[0]); self.assertFalse(ok(2027, 1, 1, 15)[0]); self.assertFalse(ok(2027, 3, 26, 15)[0]); self.assertTrue(ok(2027, 3, 25, 15)[0])
        self.assertTrue(ok(2025, 12, 26, 0)[0]); self.assertFalse(ok(2025, 12, 24, 23, 30)[0])                                     # 2025: shut from the evening before, open again that night
        self.assertTrue(ok(2026, 12, 28, 15)[0]); self.assertFalse(ok(2026, 12, 26, 15)[0]); self.assertFalse(ok(2026, 12, 28, 22, 30)[0])
        self.assertEqual([d for d in (dt.date(2024, 3, 29), dt.date(2025, 4, 18), dt.date(2026, 4, 3), dt.date(2027, 3, 26)) if not agents.gold_holiday(d)], [])


if __name__ == "__main__": unittest.main()
