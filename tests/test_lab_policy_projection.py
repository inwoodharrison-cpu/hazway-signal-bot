"""Lab and latency describe the actual publication modes and distinct ledgers."""
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import server as S
import agents
from scanner import book as B

class LabPolicy(unittest.TestCase):
    def test_actual_direct_mode_and_separate_new_gold_auto_exit(self):
        with patch.object(S,"SIGNAL_MODE","paper"), patch.object(agents,"get_settings",return_value={}), patch.object(agents,"lab_read",return_value={}), patch.object(agents,"market_status",return_value=(True,"open")):
            for direct in (True,False):
                with patch.object(S.SD,"enabled",return_value=direct):
                    rules=TestClient(S.app).get("/api/lab").json()["rules"]
                    self.assertIs(rules["strategy_direct"],direct)
                    self.assertEqual(rules["min_stop_pips"],60)
                    self.assertEqual(rules["max_stop_pips"],100)
                    self.assertIn("strategy-specific stop",rules["stop_policy_scope"])
                    self.assertIn("strategy-specific",rules["tp"])
                    self.assertIn("not independent validation",rules["qualify"])
                    self.assertEqual(rules["auto_gold_exit"]["profile"],B.GOLD_PARTIAL_PROFILE)
                    self.assertEqual(rules["auto_gold_exit"]["fractions"],list(B.PARTIAL_FRACTIONS))
                    self.assertIn("grandfathered",rules["auto_gold_exit"]["scope"])
                    self.assertEqual("council/score advisory" in rules["signal_publication"],direct)
                    with patch.object(S,"broker_public_status",return_value={}):
                        latency=TestClient(S.app).get("/api/desk/latency").json()
                    self.assertEqual("Strategy Direct" in latency["publication_policy"],direct)

if __name__=="__main__":unittest.main()
