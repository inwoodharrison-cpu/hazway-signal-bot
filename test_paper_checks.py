import unittest
import paper_checks

class PaperChecks(unittest.TestCase):
    def test_all(self):
        out = paper_checks.run()
        self.assertEqual(out, {"failover": 4, "score_floor": 2, "lifecycle": 3, "timing": 3})

if __name__ == "__main__":
    unittest.main()
