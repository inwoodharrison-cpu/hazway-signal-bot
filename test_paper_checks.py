import unittest
import paper_checks

class PaperChecks(unittest.TestCase):
    def test_all(self):
        out = paper_checks.run()
        self.assertEqual(out, {"failover": 6, "score_floor": 2, "lifecycle": 3, "timing": 3, "dukascopy": 4})

if __name__ == "__main__":
    unittest.main()
