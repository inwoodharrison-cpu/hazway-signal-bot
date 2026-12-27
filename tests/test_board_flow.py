"""Data must visibly move between scanner, gates, agents and the live H desk."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = (ROOT / "static/board.js").read_text()
BRAIN = (ROOT / "web/brain/brain.js").read_text()
BUNDLE = (ROOT / "static/brain.js").read_text()


class DataTransfer(unittest.TestCase):
    def test_board_sends_packets_on_real_events(self):
        self.assertIn("this.flow('belt', 'stage'", BOARD)
        self.assertIn("this.flow('stage', 'checks'", BOARD)
        self.assertIn("this.flow('agents', 'stage'", BOARD)
        self.assertIn("this.flow('checks', s ? 'list' : 'why'", BOARD)
        self.assertIn("this.xfer(dt)", BOARD)
        self.assertNotIn("quadraticCurveTo(p.c", BOARD)           # no lanes drawn across the panels' text
        for bad in ("fetch(", "http://", "https://", "eval(", "localStorage", "post("):
            self.assertNotIn(bad, BOARD)

    def test_layout_boxes_are_unchanged(self):
        self.assertIn("stage: [312, 150, 792, 476, 1.4]", BOARD)
        self.assertIn("checks: [0, 100, 300, 254, 1.9]", BOARD)
        self.assertIn("agents: [312, 634, 792, 84, 1]", BOARD)
        self.assertIn("belt: [0, 0, 1416, 88, 1.5]", BOARD)

    def test_brain_ferries_agent_packets_and_stays_still(self):
        self.assertIn("const ferry", BRAIN)
        self.assertIn("work(i, hex) { ferry(i, hex); }", BRAIN)
        self.assertEqual(BRAIN.count("ferry("), 1)                # only an agent that really ran sends one
        self.assertIn("if (a.why === 'shut')", BOARD)             # a check-in while its market is shut is not work
        self.assertIn("step(-.02,vD.z)", BRAIN.replace(" ", ""))
        self.assertNotIn("Math.sin(now * .35)", BRAIN)
        self.assertNotIn("Math.sin(now * .27)", BRAIN)

    def test_bundle_matches_source_packet_shader(self):
        self.assertIn("step(-.02,vD.z)", BUNDLE.replace(" ", ""))
        self.assertNotIn("*.35)*.07", BUNDLE.replace(" ", ""))


if __name__ == "__main__":
    unittest.main()
