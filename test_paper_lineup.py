import unittest
from paper_lineup import expand, PRIORITY, COMMON, TARGET

class PaperLineupTest(unittest.TestCase):
    def test_focus_override_explained_without_promoting(self):
        import strategies
        from paper_lineup import focus,effective_armed,CORE
        from unittest.mock import patch
        base=expand({"by_session":{}},strategies.LINEUP,"paper")
        with patch.dict("os.environ",{"HAZWAY_FOCUS":"1","HAZWAY_CORE":"1"}):
            effective=focus(base,strategies,"paper")
        armed=effective_armed(effective,strategies.LINEUP)
        self.assertEqual(armed["ASIA"],[])
        self.assertGreater(effective["paper_policy_receipt"]["sessions"]["ASIA"]["research_only"],0)
        self.assertEqual(effective["paper_policy_receipt"]["policy"],"validated_core")
        self.assertIn("no strategy",effective["paper_policy_receipt"]["sessions"]["ASIA"]["reason"])
        self.assertEqual(set(armed["LONDON"]),{n for n,ss in CORE.items() if "LONDON" in ss})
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

    def test_london_retest_and_later_confirmation(self):
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        from strategies import signals
        start=datetime(2026,7,6,0,0,tzinfo=ZoneInfo("Europe/London"))
        rows=[{"time":int((start+timedelta(minutes=5*i)).timestamp()),"open":2000,"high":2001,"low":1999,"close":2000} for i in range(84)]
        t=int((start+timedelta(hours=7)).timestamp())
        wick={"time":t,"open":2000,"high":2003,"low":1999.5,"close":2000.5}
        self.assertEqual(signals("London breakout 5m (Asia range)",rows+[wick]),[])
        br={"time":t,"open":2000,"high":2003,"low":1999.5,"close":2002}
        ret={"time":t+300,"open":2001.3,"high":2003,"low":2001,"close":2002.5}
        name="London breakout 5m (retest)"
        self.assertEqual(signals(name,rows+[br]),[])
        hits=signals(name,rows+[br,ret])
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0]["time"],ret["time"])
        self.assertEqual(hits[0]["side"],"BUY")
        failed={**ret,"close":2000.8,"low":2000.5}
        self.assertEqual(signals(name,rows+[br,failed,{**ret,"time":t+600}]),[])
        third={**ret,"time":t+600}
        name15="London breakout 15m (close)"
        self.assertEqual(signals(name15,rows+[br,ret]),[])
        hits15=signals(name15,rows+[br,ret,third])
        self.assertEqual(len(hits15),1)
        self.assertEqual(hits15[0]["time"],third["time"])
        self.assertEqual(signals("London breakout 5m (08:00 range)",rows+[br,ret,third]),[])

    def test_effective_armed_matches_scanner_exclusions(self):
        from paper_lineup import effective_armed
        settings={"by_session":{"ASIA":["ok","ok","fib","benched","unknown"],"LONDON":["other"]},"entry_mode":{"fib":"fib5"},"dropped":{"benched":"blocked"}}
        self.assertEqual(effective_armed(settings,{"ok":None,"fib":None,"benched":None,"other":None}),{"ASIA":["ok"],"LONDON":["other"]})

    def test_true_london_orb_winter_summer_long_short_missing(self):
        from datetime import datetime,timedelta
        from zoneinfo import ZoneInfo
        from strategies import signals
        for month in (1,7):
            start=datetime(2026,month,6,8,tzinfo=ZoneInfo("Europe/London"))
            for buy in (True,False):
                sign=1 if buy else -1
                rows=[{"time":int((start+timedelta(minutes=5*i)).timestamp()),"open":2000,"high":2001,"low":1999,"close":2000} for i in range(3)]
                breakout=[{"time":int((start+timedelta(minutes=5*i)).timestamp()),"open":2000+sign*.8,"high":2003 if buy else 2000.5,"low":1999.5 if buy else 1997,"close":2000+sign*2} for i in range(3,6)]
                name="London ORB 15m (close)"
                self.assertEqual(signals(name,rows+breakout[:2]),[])
                hit=signals(name,rows+breakout)
                self.assertEqual(len(hit),1)
                self.assertEqual(hit[0]["side"],"BUY" if buy else "SELL")
                self.assertEqual(hit[0]["time"],breakout[-1]["time"])
                self.assertEqual(signals(name,rows[1:]+breakout),[])
                wick=[{**r,"close":2000} for r in breakout]
                self.assertEqual(signals(name,rows+wick),[])
                self.assertEqual(signals("London ORB 15m (retest)",rows+breakout),[])
                ret=[{"time":int((start+timedelta(minutes=5*i)).timestamp()),"open":2000+sign*1.2,"high":2003 if buy else 1999,"low":2001 if buy else 1997,"close":2000+sign*2.5} for i in range(6,9)]
                self.assertEqual(len(signals("London ORB 15m (retest)",rows+breakout+ret)),1)
                failed=[{**r,"close":2000} for r in ret]
                self.assertEqual(signals("London ORB 15m (retest)",rows+breakout+failed),[])

    def test_one_hour_orb_and_paper_arm(self):
        from datetime import datetime,timedelta
        from zoneinfo import ZoneInfo
        from strategies import signals,LINEUP
        from paper_lineup import LONDON_ORB,effective_armed
        for month in (1,7):
            start=datetime(2026,month,6,8,tzinfo=ZoneInfo("Europe/London"))
            def bar(i,close=2000,op=2000,hi=2001,lo=1999):
                return {"time":int((start+timedelta(minutes=5*i)).timestamp()),"open":op,"high":hi,"low":lo,"close":close}
            rng=[bar(i) for i in range(12)]
            br=[bar(i,2002,2000.8,2003,1999.5) for i in range(12,15)]
            name="London ORB 1h range (15m close)"
            self.assertEqual(signals(name,rng+br[:2]),[])
            self.assertEqual(len(signals(name,rng+br)),1)
            self.assertEqual(signals(name,rng[1:]+br),[])
            ret=[bar(i,2002.5,2001.2,2003,2001) for i in range(15,18)]
            self.assertEqual(len(signals("London ORB 1h range (15m retest)",rng+br+ret)),1)
            hour=br+[bar(i,2002,2001.5,2003,2001) for i in range(15,24)]
            self.assertEqual(signals("London ORB 1h range (1h close)",rng+hour[:-1]),[])
            self.assertEqual(len(signals("London ORB 1h range (1h close)",rng+hour)),1)
        base={"by_session":{"LONDON":["Donchian breakout 15m (20)"]}}
        result=expand(base,LINEUP,"paper")
        self.assertTrue(set(LONDON_ORB).issubset(effective_armed(result,LINEUP)["LONDON"]))
        self.assertIn("Donchian breakout 15m (20)",result["by_session"]["LONDON"])
        self.assertIs(expand(base,LINEUP,"live"),base)
        blocked=expand(base,LINEUP,"paper",lambda n,s:n not in LONDON_ORB)
        self.assertFalse(set(LONDON_ORB)&set(blocked["by_session"]["LONDON"]))
