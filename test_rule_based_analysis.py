"""Offline regression checks: python -m unittest test_rule_based_analysis."""
import os
import tempfile
import unittest
from unittest.mock import patch

_TMP = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = os.path.join(_TMP.name, "test.db")
os.environ["TELEGRAM_BOT_TOKEN"] = ""
import server


def signal():
    return dict(symbol="XAUUSD", tf="5", side="BUY", entry=2650.4,
                sl=2645.1, tp1=2661.0, tp2=2666.3, risk_pips=53,
                time=1700000100000)


class RuleBasedAnalysisTests(unittest.TestCase):
    def test_verdict_threshold(self):
        self.assertEqual(server.quant_review(7, {"Trend": 2})["verdict"], "TAKE")
        self.assertEqual(server.quant_review(6, {"Trend": 2})["verdict"], "CAUTION")
        self.assertIn("Trend +2", server.quant_review(7, {"Trend": 2})["review"])

    def test_price_geometry(self):
        s = signal()
        server.validate_signal(s)
        self.assertEqual(s["risk_pips"], 53)
        for change in ({"sl": 2655}, {"risk_pips": 1}, {"entry": float("nan")}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                server.validate_signal({**signal(), **change})

    def test_webhook_gates(self):
        now = 1700000100
        candles = [{"time": now - 300*i} for i in range(60, 0, -1)]
        with patch.object(server._time, "time", return_value=now), \
             patch.object(server, "TD_KEY", "test"), \
             patch.object(server.agents, "get_settings", return_value={"min_score": 3}), \
             patch.object(server.agents, "hedge", return_value=None), \
             patch.object(server.agents, "LAST", {"at": now, "c": candles, "err": None}), \
             patch.object(server.agents, "quant_score", return_value=(8, {"Trend": 2})) as score:
            result, reason = server.webhook_review(signal())
            self.assertIsNone(reason)
            self.assertEqual(result["verdict"], "TAKE")
            self.assertEqual(score.call_args.args[0]["time"], now)
            self.assertIsNotNone(server.webhook_review({**signal(), "time": 0})[1])
            with patch.object(server.agents, "hedge", return_value="news blackout"):
                self.assertEqual(server.webhook_review(signal())[1], "news blackout")
            with patch.object(server.agents, "LAST", {"at": now - 1000, "c": candles}):
                self.assertIsNotNone(server.webhook_review(signal())[1])
            score.return_value = (2, {})
            self.assertIsNotNone(server.webhook_review(signal())[1])


if __name__ == "__main__":
    unittest.main()
