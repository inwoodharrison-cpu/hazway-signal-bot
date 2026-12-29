import datetime as dt
import sqlite3
import unittest
from zoneinfo import ZoneInfo

from scanner import book as B
from scanner import goldrules as R

LONDON = ZoneInfo("Europe/London")
uk = lambda ts: dt.datetime.fromtimestamp(float(ts), LONDON)
START = int(dt.datetime(2026, 1, 5, tzinfo=dt.timezone.utc).timestamp())


def rising(tf_seconds, n, end, step):
    """A steady climb with candles of equal size, the last one closing at `end`."""
    first = end - n * tf_seconds
    return [(first + i * tf_seconds, 100 + i * step, 101 + i * step, 99 + i * step, 100 + i * step + step / 2, 1) for i in range(n)]


def gold_bars(close, jump=True):
    days = rising(86400, 300, close // 86400 * 86400, 2)
    h4 = [(close - (200 - i) * 14400, 600, 601, 599, 600, 1) for i in range(200)]
    if jump: h4[-1] = (h4[-1][0], 600, 606, 599.5, 605, 1)
    return {1440: days, 240: h4, 60: [(close - (200 - i) * 3600, 600, 600.5, 599.5, 600, 1) for i in range(200)]}


class Rules(unittest.TestCase):
    close = START + 30 * 86400 + 12 * 3600

    def fired(self, bars, now):
        return {s["rule"]: s for s in R.signals(bars, now, uk)}

    def test_three_core_rules_and_a_daily_set(self):
        self.assertEqual([k for k, r in R.RULES.items() if r["core"]].__len__(), 3)
        self.assertEqual(len(R.RULES), 37)

    def test_breakout_fires_once_the_candle_has_closed(self):
        got = self.fired(gold_bars(self.close), self.close + 60)["gold-break"]
        self.assertEqual((got["side"], got["rr"], got["trail"]), ("BUY", 3.0, 0.0))

    def test_no_gold_stop_is_wider_than_150_pips(self):
        old = R.GOLD_MAX_RISK
        self.assertEqual(old, 15.0)
        base = self.fired(gold_bars(self.close), self.close + 60)["gold-break"]
        try:
            R.GOLD_MAX_RISK = base["risk"] / 2                        # a stop wider than the cap
            got = self.fired(gold_bars(self.close), self.close + 60)["gold-break"]
        finally:
            R.GOLD_MAX_RISK = old
        self.assertAlmostEqual(got["risk"], base["risk"] / 2)
        self.assertAlmostEqual(got["risk_was"], base["risk"])
        self.assertEqual(got["trail"], base["trail"])                 # the trail is not shortened with the stop

    def test_no_signal_from_an_unfinished_or_stale_candle(self):
        bars = gold_bars(self.close)
        self.assertNotIn("gold-break", self.fired(bars, self.close - 60))
        self.assertNotIn("gold-break", self.fired(bars, self.close + R.FRESH + 1))

    def test_quiet_market_gives_nothing_from_the_breakout(self):
        self.assertNotIn("gold-break", self.fired(gold_bars(self.close, jump=False), self.close + 60))


class Trailing(unittest.TestCase):
    def trade(self, **more):
        return {"side": "BUY", "entry": 100.0, "stop": 90.0, "target": 200.0, "spread": 0, "opened": 1000.0, "close_by": 10 ** 9, "last_bar": None, "live_r": 0, "trail": 15.0, "best": 100.0, **more}

    def test_stop_follows_price_and_locks_profit(self):
        t = self.trade()
        state = B.paper_step(t, [(1800, 100, 130, 99, 128, 1)], None, 3000)
        self.assertEqual(state[0], "OPEN")
        self.assertEqual(B.stop_now(t), 115.0)
        state = B.paper_step({**t, "last_bar": state[3]}, [(2700, 128, 129, 110, 112, 1)], None, 4000)
        self.assertEqual((state[0], state[1], state[2]), ("STOP", 115.0, 1.5))

    def test_one_candle_cannot_raise_the_stop_and_hit_it(self):
        t = self.trade()
        self.assertEqual(B.paper_step(t, [(1800, 100, 140, 95, 138, 1)], None, 3000)[0], "OPEN")

    def test_without_a_trail_nothing_changes(self):
        t = self.trade(trail=None, best=None)
        B.paper_step(t, [(1800, 100, 130, 99, 128, 1)], None, 3000)
        self.assertEqual(B.stop_now(t), 90.0)


class Gates(unittest.TestCase):
    def card(self, core=True):
        return {"sym": "XAUUSD", "side": "BUY", "origin": "gold", "strength": 80, "live": True, "spread_atr": .01, "held": None, "verify": None, "passed": core,
                "five_year": {"ok": core}, "plan": {"tag": "Gold H4 breakout", "ready": True}}

    def ctx(self, live=False, demo=True, trail=True):
        rules = {"live": live, "min_score": 70, "daily_stop_pct": 2, "weekly_stop_pct": 5, "max_open": 4, "risk_pct": 1, "demo_before_proof": False}
        bridge = {"demo": demo, "trail": trail, "positions": [], "balance": 10000, "equity": 10000, "day_start": 10000, "week_start": 10000, "symbols": {}, "offered": []}
        return {"rules": rules, "bridge": bridge, "active": [], "corr": lambda a, b: None, "proof": {}, "signal_proof": {}, "edge": {}}

    def test_old_connector_is_refused(self):
        self.assertIn("v1.27", B.run_gates(self.card(), self.ctx(trail=False))["why"])

    def test_core_is_half_size_on_real_money_and_only_when_switched_on(self):
        card = self.card()
        got = B.run_gates(card, self.ctx(live=True, demo=False))
        self.assertEqual((got["pass"], got["kind"], card["plan"]["size"]), (True, "live", B.HALF))
        self.assertFalse(B.run_gates(self.card(), self.ctx(live=False, demo=False))["pass"])

    def test_daily_set_never_touches_real_money(self):
        for live in (False, True):
            self.assertFalse(B.run_gates(self.card(False), self.ctx(live=live, demo=False))["pass"])
        self.assertEqual(B.run_gates(self.card(False), self.ctx())["kind"], "demo")

    def test_connector_has_the_tested_exit_and_stays_locked(self):
        import pathlib
        src = (pathlib.Path(__file__).parent.parent / "mt5" / "Hazway_Bridge_EA.mq5").read_text()
        for bit in ('JB("trail", true)', '"HZL_" + id', "void Follow(", "InpAllowRealAccount  = false"):
            self.assertIn(bit, src)

    def test_old_gold_robots_are_locked_to_demo(self):
        import pathlib
        for name in ("Hazway_Gold_EA", "XAU_SAR_EA", "XAU_Straddle_EA"):
            src = (pathlib.Path(__file__).parent.parent / "mt5" / f"{name}.mq5").read_text()
            self.assertRegex(src, r"InpAllowRealAccount = false")
            self.assertRegex(src, r"int OnInit\(\)\s*\{\s*if\(!InpAllowRealAccount")

    def test_sweep_shift_gap_fires_on_the_retest_both_ways(self):
        import numpy as np
        from zoneinfo import ZoneInfo
        london = lambda ts: dt.datetime.fromtimestamp(ts, ZoneInfo("Europe/London"))
        start = int(dt.datetime(2027, 1, 12, 10, tzinfo=dt.timezone.utc).timestamp())
        n = 320
        t = start - 300 * (n - 1) + np.arange(n) * 300.0
        o = np.full(n, 101.0); c = o + .1; h = o + .5; l = o - .5
        put = lambda i, row: [a.__setitem__(i, v) for a, v in zip((o, h, l, c), row)]
        put(n - 6, (100.2, 100.6, 99.0, 100.4))        # sweeps the hourly low at 100 and closes back above
        put(n - 5, (100.4, 101.4, 100.3, 101.3))
        put(n - 4, (101.3, 103.2, 101.2, 103.0))       # breaks the pre-sweep high
        put(n - 3, (103.0, 104.0, 102.2, 103.8))       # leaves a gap above 101.4
        put(n - 2, (103.8, 104.0, 103.0, 103.2))
        put(n - 1, (101.2, 102.0, 101.0, 101.8))       # dips into the gap and closes up
        for i in range(n - 1 - 12 - 6, n - 6):
            l[i] = 100.5
        ht = t[-1] + 300 - 3600 * np.arange(200, 0, -1)
        hours = (ht, np.full(200, 101.0), np.full(200, 102.0), np.full(200, 100.5), np.full(200, 101.0))
        hours[3][150] = 100.0
        hours[3][151:] += np.arange(49) * .001                   # no newer swing low
        ft = t[-1] + 300 - 14400 * np.arange(200, 0, -1)
        up = np.linspace(50, 101, 200)
        four = (ft, up, up + 1, up - 1, up)
        rule = R.RULES["gold-smc"]
        self.assertFalse(rule["core"])
        a = R.atr(h, l, c)[-1]
        side, risk = R._smc(rule, t, o, h, l, c, a, t[-1] + 300, {60: hours, 240: four}.get, None, london)
        self.assertEqual(side, 1); self.assertGreater(risk, 2.8)
        flip = lambda x: (x[0], 200 - x[1], 200 - x[3], 200 - x[2], 200 - x[4])
        m5 = flip((t, o, h, l, c))
        side, risk2 = R._smc(rule, *m5, a, t[-1] + 300, {60: flip(hours), 240: flip(four)}.get, None, london)
        self.assertEqual(side, -1); self.assertAlmostEqual(risk, risk2)


if __name__ == "__main__":
    unittest.main()
