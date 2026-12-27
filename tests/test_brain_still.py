"""The live H must sit still unless a real event is happening."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "web/brain/brain.js").read_text()
BUNDLE = (ROOT / "static/brain.js").read_text()


class HSitsStill(unittest.TestCase):
    def test_source_has_no_idle_sway(self):
        self.assertNotIn("Math.sin(now * .35)", SRC)
        self.assertNotIn("Math.sin(now * .27)", SRC)
        self.assertIn("g.rotation.y = yaw + glance", SRC)
        self.assertIn("g.rotation.x = pitch", SRC)

    def test_bundle_has_no_idle_sway(self):
        self.assertNotIn("*.35)*.07", BUNDLE.replace(" ", ""))
        self.assertNotIn("*.27)*.018", BUNDLE.replace(" ", ""))

    def test_events_still_kick(self):
        self.assertIn("kick(side[i] ? -.28 : .28", SRC)
        self.assertIn("tap(i)", SRC)
        self.assertIn("pulse(i)", SRC)
        self.assertIn("Y.news && !newsWas", SRC)
        self.assertIn("dn[p.i] === 2", SRC)


if __name__ == "__main__":
    unittest.main()
