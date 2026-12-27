"""A signed-in page with saved questions stuck on "Starting up": render() could not reach `past`."""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "scanner.html").read_text()


class SavedQuestions(unittest.TestCase):
    def test_render_and_ask_share_one_top_level_list(self):
        self.assertEqual(PAGE.count("let past="), 1)
        self.assertLess(PAGE.index("\nlet past=[];"), PAGE.index("\nfunction render(j){"))


if __name__ == "__main__":
    unittest.main()
