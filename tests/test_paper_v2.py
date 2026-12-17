import datetime as dt
import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paper_lineup as PL
import paper_v2 as V2
import signal_tracking as T

TUE = int(dt.datetime(2027, 1, 12, 0, 0, tzinfo=dt.timezone.utc).timestamp())


def sig(strat, side="BUY", e=4000.0, risk=5.0, t=TUE + 8 * 3600):
    s = 1 if side == "BUY" else -1
    return {"strat": strat, "side": side, "entry": e, "sl": e - s * risk, "tp1": e + s * 2 * risk, "tp2": e + s * 3 * risk,
            "time": t, "tf": "15", "symbol": "XAUUSD"}


class Plans(unittest.TestCase):
    def test_levels(self):
        p = V2.plan(sig("Donchian breakout 15m (50) \u26a1"))
        self.assertEqual((p["sl"], p["entry"], p["tp2"], p["pending"], p["risk_pips"]), (3995.0, 3998.75, 4050.0, True, 37.5))
        p = V2.plan(sig("Hazway SDP 5m (swing 7)", "SELL"))
        self.assertEqual((p["sl"], p["entry"], p["tp1"], p["tp2"]), (4007.5, 4000.0, 3985.0, 3955.0))
        p = V2.plan(sig("VWAP pullback 15m"))
        self.assertEqual((p["sl"], p["tp1"], p["tp2"], p["pending"]), (3993.75, 4031.25, 4031.25, False))
        p = V2.plan(sig("London ORB 15m (retest)"))
        self.assertEqual((p["entry"], p["sl"], p["tp2"], p["pending"]), (3999.06, 3993.75, 4031.25, True))

    def test_apply_marks_the_signal(self):
        s = sig("London breakout 15m (midpoint stop)")
        self.assertIsNone(V2.apply(s))
        self.assertEqual((s["tp1"], s["tp2"], s["paper_v2"]["exit"]), (4010.0, 4025.0, "part"))

    def test_rejects(self):
        self.assertIn("tight", V2.plan(sig("VWAP pullback 15m", risk=.2)))
        self.assertIn("not a focus", V2.plan(sig("Something else")))

    def test_r_values(self):
        self.assertAlmostEqual(V2.r_tp2(V2.CONFIG[V2.NAMES[0]]), 13.6667, 3)
        self.assertEqual(V2.r_tp2(V2.CONFIG["Hazway SDP 5m (swing 7)"]), 4.0)
        self.assertEqual(V2.r_be(V2.CONFIG["Hazway SDP 5m (swing 7)"]), 1.0)
        self.assertAlmostEqual(V2.r_tp2(V2.CONFIG["London ORB 15m (retest)"]), 6.0588, 3)
        self.assertEqual(PL.r_of("TP2", "TradingView"), 2.5)

    def test_eod_time(self):
        self.assertEqual(V2.eod_for(TUE + 10 * 3600), TUE + 21 * 3600)
        self.assertEqual(V2.eod_for(TUE + 20 * 3600 + 55 * 60), TUE + 86400 + 21 * 3600)

    def test_be80_off_by_default(self):
        self.assertFalse(T.be80_on())


# --- the backtest's own rules, kept here as the reference the live code must match ---
def ref_walk(bars, i0, sg, e, sl, mode, t1, t2, eod):
    risk = abs(e - sl); r1 = sg * (t1 - e) / risk; r2 = sg * (t2 - e) / risk
    part = False; stop = sl
    for i in range(i0, len(bars)):
        b = bars[i]; adv = b["low"] if sg == 1 else b["high"]; fav = b["high"] if sg == 1 else b["low"]
        if sg * (adv - stop) <= 0:
            return (0.5 * r1 if part else -1.0), i
        if mode == "part":
            if sg * (fav - t2) >= 0: return 0.5 * r1 + 0.5 * r2, i
            if not part and sg * (fav - t1) >= 0: part = True; stop = e
        else:
            if sg * (fav - t2) >= 0: return r2, i
            if mode == "eod" and b["time"] + 60 >= eod: return sg * (b["close"] - e) / risk, i
    return None, -1


def ref_fill(bars, i0, ca, sg, lim, sl, t1):
    for i in range(i0, len(bars)):
        b = bars[i]
        if b["time"] >= ca + 3600: return -2, i
        adv = b["low"] if sg == 1 else b["high"]; fav = b["high"] if sg == 1 else b["low"]
        if sg * (adv - lim) <= -0.05: return (-3 if sg * (adv - sl) <= 0 else 1), i
        if sg * (fav - t1) >= 0: return -2, i
    return -1, -1


def make_bars(rng, start, n, p0, sigma=.55):
    out = []; p = p0
    for k in range(n):
        o = p; steps = [rng.gauss(0, sigma) for _ in range(4)]; path = [o]
        for st in steps: path.append(path[-1] + st)
        h, l, c = max(path), min(path), path[-1]; p = c
        out.append({"time": start + 60 * k, "open": round(o, 2), "high": round(h, 2), "low": round(l, 2), "close": round(c, 2)})
    return out


def live_outcome(s, bars, plan_sig, now):
    """Drive the real fill scan and tracker over the bars, the way the server does."""
    c = V2.CONFIG[s["strat"]]; ca = int(s["time"]) + 300
    start_ts = ca
    if plan_sig["paper_v2"]["pending"]:
        verdict, info = V2.scan_fill([b for b in bars if b["time"] + 60 <= now], plan_sig, ca)
        if verdict == "cancel": return "cancel", None
        if verdict == "waiting": return "waiting", None
        if verdict == "stopped": return "SL", -1.0
        received = dt.datetime.fromtimestamp(info + 59, dt.timezone.utc).isoformat()
    else:
        received = dt.datetime.fromtimestamp(ca - 60 + 10, dt.timezone.utc).isoformat()
    row = {**plan_sig, "received": received, "status": "OPEN", "tracking_version": T.VERSION, "upd_bar": None,
           "raw": json.dumps(plan_sig)}
    for _ in range(4):
        out = T.evaluate(row, bars, now)
        if out["state"] == "ambiguous_publication_minute": return "ambiguous", None
        st = out.get("status")
        if not st: return "open", None
        if st == "TP1": row.update(status="TP1", upd_bar=out["bar"]); continue
        r = {"TP2": V2.r_tp2(c), "BE": V2.r_be(c), "SL": -1.0}.get(st, out.get("r_out"))
        return st, r
    return "open", None


class MatchesBacktest(unittest.TestCase):
    def test_random_paths(self):
        rng = random.Random(7); checked = {n: 0 for n in V2.NAMES}; compared = 0
        for case in range(900):
            name = V2.NAMES[case % len(V2.NAMES)]; c = V2.CONFIG[name]
            side = "BUY" if rng.random() < .5 else "SELL"; sg = 1 if side == "BUY" else -1
            e0 = round(4000 + rng.uniform(-5, 5), 2); risk = round(rng.uniform(1.5, 6), 2)
            t = TUE + 8 * 3600 + 300 * rng.randrange(0, 60)
            bars = make_bars(rng, TUE + 7 * 3600, 14 * 60, e0, rng.choice((.1, .15, .25, .4, .55)))
            s = sig(name, side, e0, risk, t)
            p = V2.plan(s)
            if isinstance(p, str): continue
            ps = {**s, **{k: p[k] for k in ("entry", "sl", "tp1", "tp2", "risk_pips")}, "paper_v2": {k: p[k] for k in ("pending", "cancel_level", "e0", "exit", "depth", "stop_mult")}}
            ca = t + 300; i0 = next(i for i, b in enumerate(bars) if b["time"] >= ca)
            dist = abs(e0 - s["sl"]) * c["stop"]; sl = e0 - sg * dist
            t1 = e0 + sg * (c["tp1"] if c["exit"] == "part" else 2) * dist; t2 = e0 + sg * c["tp"] * dist
            eod = V2.eod_for(bars[i0]["time"] + 60) if c["depth"] else V2.eod_for(bars[i0]["time"])
            now = bars[-1]["time"] + 60
            if c["depth"] > 0:
                lim = e0 - sg * c["depth"] * dist
                code, fi = ref_fill(bars, i0, ca, sg, lim, sl, e0 + sg * 2 * dist)
                if code == -1: want = ("waiting", None)
                elif code == -2: want = ("cancel", None)
                elif code == -3: want = ("SL", -1.0)
                else:
                    eod = V2.eod_for(bars[fi + 1]["time"])
                    r, xi = ref_walk(bars, fi + 1, sg, lim, sl, c["exit"], t1, t2, eod)
                    want = ("open", None) if xi < 0 else (None, r)
            else:
                r, xi = ref_walk(bars, i0, sg, e0, sl, c["exit"], t1, t2, eod)
                want = ("open", None) if xi < 0 else (None, r)
            got = live_outcome(s, bars, ps, now)
            if got[0] == "ambiguous": continue
            if want[0] in ("waiting", "cancel", "open"):
                self.assertEqual(got[0], want[0], (case, name, got, want))
            else:
                self.assertIsNotNone(got[1], (case, name, got, want))
                self.assertAlmostEqual(got[1], want[1], delta=0.05, msg=str((case, name, got, want)))
            checked[name] += 1; compared += 1
        self.assertGreater(compared, 500)
        for n, k in checked.items(): self.assertGreater(k, 40, n)


class PendingFill(unittest.TestCase):
    def test_cancel_when_first_target_arrives_first(self):
        s = sig("Donchian breakout 15m (50) \u26a1"); V2.apply(s); ca = s["time"] + 300
        bars = [{"time": ca, "open": 4000, "high": 4060, "low": 3999.9, "close": 4055}]
        self.assertEqual(V2.scan_fill(bars, s, ca)[0], "cancel")

    def test_fills_through_the_limit_only(self):
        s = sig("London ORB 15m (retest)"); V2.apply(s); ca = s["time"] + 300; lim = s["entry"]
        touch = [{"time": ca, "open": 4000, "high": 4001, "low": lim - .02, "close": 4000}]
        self.assertEqual(V2.scan_fill(touch, s, ca)[0], "waiting")
        through = touch + [{"time": ca + 60, "open": 4000, "high": 4001, "low": lim - .06, "close": 4000}]
        self.assertEqual(V2.scan_fill(through, s, ca), ("filled", ca + 60))


if __name__ == "__main__":
    unittest.main()
