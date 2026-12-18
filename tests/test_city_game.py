import unittest
import city_desk as C


def row(i, status, **extra):
    return {"id": i, "status": status, "side": "BUY", "entry": 4000.0, "sl": 3991.0, "tp1": 4018.0,
            "tp2": 4027.0, "setup": "x", **extra}


class Game(unittest.TestCase):
    def test_totals_and_open_trade(self):
        g = C.game([row(4, "OPEN", be80_bar=123), row(3, "SL"), row(2, "BE0"), row(1, "TP2")])
        self.assertEqual((g["closed"], g["wins"], g["r"]), (3, 1, 1.5))
        self.assertEqual(g["trades"][0]["id"], 4)
        self.assertTrue(g["trades"][0]["risk_free"])

    def test_form_and_streak(self):
        g = C.game([row(5, "TP2"), row(4, "BE"), row(3, "SL"), row(2, "TP2")])
        self.assertEqual(g["form"], ["TP2", "BE", "SL", "TP2"])
        self.assertEqual(g["streak"], 2)
        self.assertEqual(C.game([row(2, "SL"), row(1, "SL")])["streak"], -2)
        self.assertEqual(C.game([row(2, "BE0"), row(1, "TP2")])["streak"], 0)

    def test_week_totals(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 17, 12, tzinfo=dt.timezone.utc)
        g = C.game([row(3, "SL", received="2026-12-16T10:00:00+00:00"), row(2, "TP2", received="2026-12-14T09:00:00+00:00"),
                    row(1, "TP2", received="2026-12-01T09:00:00+00:00")], now)
        self.assertEqual((g["week"]["n"], g["week"]["r"], g["week"]["best"], g["week"]["worst"]), (2, 1.5, 2.5, -1.0))

    def test_month_by_strategy(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 17, 12, tzinfo=dt.timezone.utc)
        mk = lambda i, st, setup, at, **x: row(i, st, setup=setup, received=at, **x)
        g = C.game([mk(3, "SL", "x Hazway SDP 5m (swing 7)", "2026-12-16T10:00:00+00:00"),
                    mk(2, "EOD", "x Donchian breakout 15m (50) \u26a1", "2026-12-03T10:00:00+00:00", r_out=2.5),
                    mk(1, "TP2", "x Donchian breakout 15m (50) \u26a1", "2026-11-03T10:00:00+00:00")], now)
        self.assertEqual(g["month"], [{"name": "Donchian", "n": 1, "r": 2.5}, {"name": "Hazway SDP", "n": 1, "r": -1.0}])

    def test_empty(self):
        g = C.game([])
        g.pop("goals"); g.pop("session"); g.pop("ghost")
        self.assertEqual(g, {"month": [], "week": {"n": 0, "r": 0, "best": 0, "worst": 0}, "form": [], "streak": 0, "closed": 0, "wins": 0, "r": 0, "trades": []})


if __name__ == "__main__":
    unittest.main()
