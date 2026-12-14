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

    def test_london_breakout_winter_summer_and_no_lookahead(self):
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        from strategies import signals
        for month in (1,7):
            start=datetime(2026,month,5,0,0,tzinfo=ZoneInfo("Europe/London"))
            rows=[{"time":int((start+timedelta(minutes=5*i)).timestamp()),"open":2000,"high":2001,"low":1999,"close":2000} for i in range(84)]
            name="London breakout 5m (Asia range)"
            self.assertEqual(signals(name,rows),[])
            bar={"time":int((start+timedelta(hours=7)).timestamp()),"open":2000,"high":2003,"low":1999.5,"close":2002}
            hit=signals(name,rows+[bar])
            self.assertEqual(len(hit),1)
            self.assertEqual(hit[0]["time"],bar["time"])
            self.assertEqual(hit[0]["side"],"BUY")
            self.assertEqual(signals(name,rows[1:]+[bar]),[])
            later={**bar,"time":bar["time"]+300}
            self.assertEqual(signals(name,rows+[later]),[])
