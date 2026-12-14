import unittest
from paper_lineup import expand, PRIORITY, COMMON, TARGET

class PaperLineupTest(unittest.TestCase):
    def test_expansion_preserves_original_and_excludes_benched_fib(self):
        base={"by_session":{"ASIA":["original"]},"entry_mode":{"Liquidity sweep 5m":"fib5"},"dropped":{"Key zone bounce 5m":"blocked"}}
        names={n:None for n in ["original",*COMMON,*[x for v in PRIORITY.values() for x in v]]}
        r=expand(base,names,"paper")
        self.assertEqual(base["by_session"]["ASIA"],["original"])
        self.assertEqual(len(r["by_session"]["ASIA"]),TARGET)
        self.assertEqual(r["by_session"]["ASIA"][0],"original")
        self.assertNotIn("Liquidity sweep 5m",r["by_session"]["ASIA"])
        self.assertNotIn("Key zone bounce 5m",r["by_session"]["ASIA"])
        self.assertIs(expand(base,names,"live"),base)
        self.assertIs(expand(base,names,None),base)
        self.assertEqual(expand(base,names,"paper",lambda n,s:False)["by_session"]["ASIA"],["original"])
    def test_real_library_has_all_named_candidates(self):
        import strategies
        self.assertTrue(all(n in strategies.LINEUP for n in [*COMMON,*[n for v in PRIORITY.values() for n in v]]))
