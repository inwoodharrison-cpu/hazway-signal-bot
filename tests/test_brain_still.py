"""The live H must sit still unless a real event is happening."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "web/brain/brain.js").read_text()
BUNDLE = (ROOT / "static/brain.js").read_text()


class HSitsStill(unittest.TestCase):
    def test_only_a_finger_or_a_trade_moves_it(self):
        self.assertNotIn("kick(", SRC)                            # scans, agents and news light it up but never move it
        self.assertNotIn("glance", SRC)
        self.assertEqual(SRC.count("yv = cl("), 1)                # turn(x), from a drag
        self.assertIn("g.rotation.y = yaw + lean.y;", SRC)
        for gone in ("Math.sin(now * .35)", "Math.sin(now * .27)"):
            self.assertNotIn(gone, SRC)

    def test_signals_still_run_through_the_cables(self):
        self.assertIn("orb(m) { if (m !== cur) { cur = m; send(m, 1); beat(.028); } }", SRC)
        self.assertIn("head[j] = -.05; sp[j] = 1.1 / d;", SRC)

    def test_trade_moments(self):
        for k in ("open", "win", "loss"):
            self.assertIn(f"k === '{k}'", SRC)
        self.assertIn("moment(", BUNDLE)
        board = (ROOT / "static/board.js").read_text()
        for said in ("Trade opened", "Trade called", "Target hit", "Stop hit", "Closed on time limit"):
            self.assertIn(said, board)

    def test_the_lean_is_only_pushed_by_real_events_and_settles(self):
        # ferry (an agent ran) and spot (a setup was found) are the only callers
        self.assertEqual(SRC.count("nudge("), 2)
        self.assertIn("lean[a] = lean[v] = 0", SRC)
        self.assertIn("prefers-reduced-motion", SRC)



if __name__ == "__main__":
    unittest.main()
