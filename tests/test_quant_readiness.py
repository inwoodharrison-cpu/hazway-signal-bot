import unittest
from scanner.quant_readiness import scorecard
from scanner import ask_knowledge
from unittest.mock import patch

class QuantReadiness(unittest.TestCase):
    def test_green_operations_not_real_ready(self):
        q=scorecard({"state":"recorded","entered":0}, {}, True)
        self.assertFalse(q["live_ready"])
        self.assertTrue(q["checks"][0]["ok"])
        self.assertFalse(q["checks"][1]["ok"])
        self.assertFalse(q["checks"][4]["ok"])
    def test_research_screen_not_clearance(self):
        group={"strategy":"Example","session":"LONDON","cap_pips":100,"variants":{"120":{"entered":40,"known_outcomes":35,"research_screen":True}}}
        q=scorecard({"groups":[group],"entered":40},{"actual_execution_parity":"verified","broker_volume_specs":"verified","terminal_receipt":"fresh_report"},True)
        self.assertEqual(q["research_screen_passes"],1)
        self.assertFalse(q["checks"][2]["ok"])
        self.assertFalse(q["live_ready"])
        self.assertFalse(q["activation"])
    def test_local_skill_readiness(self):
        self.assertTrue(ask_knowledge.local_quant_readiness_question("Are we ready for live trading?"))
        self.assertFalse(ask_knowledge.local_quant_readiness_question("Do you want to buy gold?"))
        with patch("scanner.ask_knowledge.quant_readiness",return_value=scorecard({}, {}, True)):
            self.assertIn("not cleared",ask_knowledge.local_quant_readiness_answer(None))

