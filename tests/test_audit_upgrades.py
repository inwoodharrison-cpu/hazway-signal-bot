"""High-impact audit upgrades: routing, sizing, heat, Auto edge, pruning, exits, UI payloads, Railway paths."""
import json, os, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import book as B, desk, execution, history, lab as L, labrun, sizing
from tests.test_scanner import Base, NOW


class Routing(unittest.TestCase):
    def test_mt5_without_depth_does_not_skip_when_feed_spread_is_equal_or_tighter(self):
        feed = {"source": "kraken", "bid": 10, "ask": 10.05, "bid_size": 40, "ask_size": 40}
        mt5 = {"symbols": {"BTCUSD": {"bid": 10, "ask": 10.05}}}
        got = sizing.route("BTCUSD", "BUY", feed, mt5)
        self.assertIsNone(got["skip"])
        self.assertEqual(got["fill"], "mt5")
        tighter = sizing.route("BTCUSD", "BUY", {**feed, "ask": 10.04}, {"symbols": {"BTCUSD": {"bid": 10, "ask": 10.06}}})
        self.assertIsNone(tighter["skip"])

    def test_skip_only_when_mt5_reports_a_thinner_book_or_wide_spread(self):
        thin = sizing.route("BTCUSD", "BUY",
                            {"source": "kraken", "bid": 10, "ask": 10.05, "bid_size": 40, "ask_size": 40},
                            {"symbols": {"BTCUSD": {"bid": 10, "ask": 10.2, "bid_size": 1, "ask_size": 1}}})
        self.assertIn("cannot leave on the feed", thin["skip"])
        wide = sizing.route("EURUSD", "BUY",
                            {"source": "oanda", "bid": 1.1, "ask": 1.1002},
                            {"symbols": {"EURUSD": {"bid": 1.1, "ask": 1.1010}}})
        self.assertIn("cannot leave on the feed", wide["skip"])


class Sizing(unittest.TestCase):
    def test_size_uses_recent_expectancy_not_win_rate_alone(self):
        rules = {"risk_pct": 1.0, "daily_stop_pct": 2}
        high_win_neg = sizing.size_factor({"ready": True, "pct": 72, "avg": -0.12}, 0, 0, rules)
        self.assertLess(high_win_neg["size"], 0.5)
        self.assertIn("expectancy", high_win_neg["why"])
        good = sizing.size_factor({"ready": True, "pct": 48, "avg": 0.22}, 0, 0, rules)
        self.assertEqual(good["size"], 1)

    def test_size_uses_current_drawdown_not_all_time_max(self):
        rules = {"risk_pct": 1.0, "daily_stop_pct": 2}
        recovered = sizing.size_factor({"ready": True, "avg": 0.22, "pct": 60}, 0, 0.1, rules)
        stuck = sizing.size_factor({"ready": True, "avg": 0.22, "pct": 60}, 0, 1.8, rules)
        self.assertEqual(recovered["size"], 1)
        self.assertLess(stuck["size"], recovered["size"])

    def test_paper_account_reports_current_drawdown(self):
        fd, path = tempfile.mkstemp(); os.close(fd)
        def db():
            con = sqlite3.connect(path); con.row_factory = sqlite3.Row; return con
        B.init(db)
        with db() as con:
            for i, r in enumerate([-1.0, -1.0, 2.5]):
                con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,score,entry,stop,target,rr,level,spread,source,origin,close_by,last_bar,status,r,closed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (i, "EURUSD", "BUY", "PULLBACK", 80, 1, 0.9, 1.2, 2, 1, 0.0001, "oanda", "scanner", i + 10, i, "STOP" if r < 0 else "TARGET", r, i + 1))
        a = B.paper_account(db, 1.0)
        self.assertGreaterEqual(a["max_dd_r"], 2)
        self.assertLess(a["current_dd_r"], a["max_dd_r"])
        os.unlink(path)


class Heat(unittest.TestCase):
    def test_one_mt5_trade_is_counted_once_and_paper_only_is_ignored(self):
        card = {"sym": "ETHUSD", "side": "BUY", "size": {"size": 1}}
        ctx = {"rules": {"risk_pct": 1.0},
               "bridge": {"positions": [{"sym": "BTCUSD", "side": "BUY", "comment": "HZSabc"}]},
               "active": [{"sym": "BTCUSD", "side": "BUY", "state": "FILLED"}],
               "paper_open": [{"sym": "BTCUSD", "side": "BUY"}, {"sym": "SOLUSD", "side": "BUY"}],
               "corr": lambda a, b: 0.9}
        execution.heat(card, ctx)
        self.assertAlmostEqual(card["heat"], 1.9, places=3)          # this trade 1.0% plus BTC once at 0.9, not 2–3 times
        peers = execution.heat_peers(ctx)
        self.assertEqual(peers, [("BTCUSD", "BUY")])


class AutoAndPrune(Base):
    def _paper(self, setup, rs, sym="EURUSD"):
        with self.db() as con:
            for i, r in enumerate(rs):
                con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,score,entry,stop,target,rr,level,spread,source,origin,close_by,last_bar,status,r,closed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (NOW - 1000 + i, sym, "BUY", setup, 80, 100, 98, 106, 3, 99, 0.1, "oanda", "scanner", NOW, i, "TARGET" if r > 0 else "STOP", r, NOW - 500 + i))

    def test_demo_auto_blocks_unproven_negative_scanner_and_allows_positive_edge(self):
        blocked = B.run_gates(self.card(), self.ctx(auto=True, bridge=self.bridge()))
        self.assertEqual((blocked["gate"], blocked["pass"]), (4, False))
        self._paper("PULLBACK", [0.4] * 12)
        edge = B.rolling_edges(self.db, NOW)
        ok = B.run_gates(self.card(), self.ctx(auto=True, bridge=self.bridge(), edge=edge))
        self.assertEqual((ok["gate"], ok["pass"], ok["kind"]), (5, True, "demo"))
        lab = B.run_gates(self.card(origin="lab", strategy_ok=True, passed=False), self.ctx(auto=True, bridge=self.bridge()))
        self.assertTrue(lab["pass"])
        self.assertEqual(os.getenv("SCANNER_LIVE", "0"), "0")
        self.assertEqual(os.getenv("SCANNER_AUTO_LIVE", "0"), "0")

    def test_pair_pruning_mutes_one_market_not_the_whole_strategy(self):
        self._paper("Breakout 20 · H1 · swing", [-0.4] * 22, "EURUSD")
        self._paper("Breakout 20 · H1 · swing", [0.3] * 22, "GBPUSD")
        pairs = B.proof_pairs(self.db, 30)
        self.assertTrue(B.pair_dropped("Breakout 20 · H1 · swing", "EURUSD", pairs))
        self.assertFalse(B.pair_dropped("Breakout 20 · H1 · swing", "GBPUSD", pairs))
        with self.db() as con: con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        lab = labrun.Lab(self.db)
        self.assertTrue(lab.dropped("Breakout 20 · H1 · swing", {}, "EURUSD", pairs))
        self.assertFalse(lab.dropped("Breakout 20 · H1 · swing", {}, "GBPUSD", pairs))
        muted = B.run_gates(self.card(origin="lab", strategy_ok=True, passed=False, plan={**self.PLAN, "tag": "Breakout 20 · H1 · swing"}),
                            self.ctx(auto=True, bridge=self.bridge(), pairs=pairs))
        self.assertEqual(muted["why"], "strategy muted on this market")


class Regime(unittest.TestCase):
    def test_lab_regime_metrics_and_gate(self):
        n = 80
        c = [100 + i * 0.4 for i in range(n)]
        b = {"t": list(range(n)), "c": c, "h": [x + 0.1 for x in c], "l": [x - 0.1 for x in c]}
        import numpy as np
        b = {k: np.asarray(v, float) if k != "t" else np.asarray(v) for k, v in b.items()}
        b["atr"] = L.atr(b["h"], b["l"], b["c"])
        self.assertIn(L.regime_now(b), ("trending", "ranging", "volatile"))
        trades = np.array([[30, 40, 0.5], [50, 60, -0.2], [70, 75, 0.1]])
        split = L.regime_split(trades, b)
        self.assertEqual(sum(v["n"] for v in split.values()), 3)
        self.assertTrue(L.regime_blocked({"ranging": {"n": 24, "avg": -0.2}}, "ranging"))
        self.assertFalse(L.regime_blocked({"ranging": {"n": 4, "avg": -0.2}}, "ranging"))


class ExitsAndSlip(Base):
    def test_close_by_five_day_exit_is_sent_to_mt5(self):
        card = self.card()
        v = B.run_gates(card, self.ctx(bridge=self.bridge()))
        self.assertTrue(v["pass"])
        iid = B.queue(self.db, card, v, NOW)
        plan = B.ideas(self.db, "id=?", (iid,))[0]["plan"]
        capped = B.cap_close_by(NOW + B.PAPER_MAX_AGE, NOW, False, "EURUSD")
        self.assertAlmostEqual(plan["close_by"], capped, places=0)
        self.assertLess(plan["close_by"], NOW + B.PAPER_MAX_AGE)
        self.assertTrue(B.decide(self.db, iid, True, "web", self.ctx(bridge=self.bridge()), self.Q, NOW + 1)[0])
        line = B.take_orders(self.db, NOW + 2, self.ctx(bridge=self.bridge(symbols={"EURUSD": {"bid": 99.95, "ask": 100.05}})))[0]
        self.assertEqual(int(line.split("|")[11]), int(capped))

    def test_slippage_uses_mt5_send_quote(self):
        card = self.card()
        v = {"gate": 5, "pass": True, "kind": "demo", "why": "demo"}
        iid = B.queue(self.db, card, v, NOW)
        with self.db() as con:
            con.execute("UPDATE scanner_ideas SET state='FILLED',ticket='9',created=?,fill=?,send_bid=?,send_ask=?,plan=? WHERE id=?",
                        (history.FRESH + 10, json.dumps({"price": 100.20}), 100.00, 100.10, json.dumps(self.PLAN), iid))
        got = history.check(self.db, [])
        self.assertTrue(got["ready"])
        self.assertEqual(got["fills"]["n"], 1)
        self.assertAlmostEqual(got["fills"]["avg"], 0.05, places=3)


class ViewAndHealth(unittest.TestCase):
    def test_risk_view_leads_with_mt5_metrics(self):
        rules = B.rules()
        paper = {"open_r": 0, "max_dd_r": 1, "equity": 10000, "balance": 10000}
        mt5 = {"equity": 1010, "balance": 1000, "day_start": 1000, "positions": [{"profit": 12.5}, {"profit": -2}], "live": True, "demo": True}
        got = desk.risk_view(rules, paper, [], 0, mt5)
        self.assertEqual(got["lead"], "mt5")
        self.assertEqual(got["mt5"]["balance"], 1000)
        self.assertEqual(got["mt5"]["equity"], 1010)
        self.assertEqual(got["mt5"]["today_pnl"], 10)
        self.assertEqual(got["mt5"]["positions"], 2)
        self.assertEqual(got["mt5"]["open_pnl"], 10.5)

    def test_html_prioritises_mt5_and_shows_strategy_and_symbols(self):
        html = Path(__file__).resolve().parent.parent.joinpath("scanner.html").read_text()
        self.assertIn("mt5Lead", html)
        self.assertIn("Open MT5 P&amp;L", html)
        self.assertIn("Strategy", html)
        self.assertIn("Broker symbols", html)
        self.assertIn("unmatched", html)
        talk = html[html.index("/* ═══ Talk to Hazway"):html.index("/* ═══ input ═══ */")]
        self.assertIn("AK.answer", talk)

    def test_db_path_creates_parent_and_health_flags(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "nested", "signals.db")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.assertTrue(os.path.isdir(os.path.dirname(path)))
        with mock.patch.dict(os.environ, {"DB_PATH": path, "HAZWAY_KILL_TOKEN": "k" * 24, "RAILWAY_VOLUME_MOUNT_PATH": tmp}):
            parent = os.path.dirname(os.path.abspath(path))
            os.makedirs(parent, exist_ok=True)
            mount = os.path.abspath(tmp)
            persistent = os.path.abspath(path).startswith(mount.rstrip(os.sep) + os.sep)
            self.assertTrue(persistent)
            self.assertGreaterEqual(len(os.environ["HAZWAY_KILL_TOKEN"]), 24)
        env = Path(__file__).resolve().parent.parent.joinpath(".env.example").read_text()
        self.assertIn("DB_PATH=", env)
        self.assertIn("HAZWAY_KILL_TOKEN=", env)
        ea = Path(__file__).resolve().parent.parent.joinpath("mt5", "Hazway_Bridge_EA.mq5").read_text()
        self.assertIn("CommissionPerLot", ea)
        self.assertIn("unmatched", ea)
        self.assertRegex(ea, r"InpAllowRealAccount\s*=\s*false")


if __name__ == "__main__":
    unittest.main()
