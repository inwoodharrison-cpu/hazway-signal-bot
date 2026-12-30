import copy
import unittest
from scanner.trade_room_intel import observe, amd, liquidity

END=1800000000

def bar(t,o=100,h=101,l=99,c=100):
    return dict(time=t,open=o,high=h,low=l,close=c,complete=True)

def snapshot():
    return {"source":"oanda","sym":"XAUUSD","price_basis":"mid","observed_at":END,
            "bars":{1:[bar(t) for t in range(END-180*60,END,60)],
                    15:[bar(t) for t in range(END-26*900,END,900)]}}

class TradeRoomIntel(unittest.TestCase):
    def test_amd_phases_and_causality(self):
        base=[bar(i*300,100,102,98,100) for i in range(12)]
        box=[bar(i*300,100,100.5,99.5,100) for i in range(12,24)]
        self.assertEqual(amd(base+box)["phase"],"accumulation")
        sweep=bar(24*300,100,100.2,99,100)
        self.assertEqual(amd(base+box+[sweep])["phase"],"manipulation")
        confirm=bar(25*300,100,102,99.9,101.5)
        self.assertEqual(amd(base+box+[sweep,confirm])["phase"],"distribution")
        self.assertEqual(amd(base+box+[sweep])["phase"],"manipulation")
        invalid=bar(25*300,100,100.2,98,99)
        self.assertEqual(amd(base+box+[sweep,invalid])["phase"],"indeterminate")
        both=bar(24*300,100,101,99,100)
        self.assertEqual(amd(base+box+[both])["phase"],"indeterminate")

    def test_prior_level_history_and_provenance(self):
        rows=[bar(i*300) for i in range(26)]
        rows[21]=bar(21*300,100,102,99,100)
        high=liquidity(rows,5)[0]
        self.assertEqual(high["price"],101)
        self.assertEqual(high["established_at_s"],6000)
        self.assertIn({"state":"swept_reclaimed","closed_at_s":6600},high["events"])
        self.assertEqual(high["provenance"],"observed_prior_range_extreme")

    def test_observation_and_future_invariance(self):
        s=snapshot(); before=copy.deepcopy(s); out=observe(s,END)
        self.assertEqual(out["state"],"observed")
        self.assertEqual(len(out["liquidity"]),4)
        self.assertEqual(s,before)
        s["bars"][1].append(bar(END,100,200,1,150))
        self.assertEqual(observe(s,END),out)
        self.assertTrue(all(x["provenance"]=="observed_prior_range_extreme" for x in out["liquidity"]))
        self.assertEqual(out["coverage"]["60"]["state"],"unavailable")

    def test_gaps_conflicts_staleness_and_source(self):
        s=snapshot(); s["bars"][1].pop(1)
        self.assertEqual(observe(s,END)["state"],"unavailable")
        s=snapshot();s["bars"][1].append(bar(END-60,100,200,99,150))
        self.assertEqual(observe(s,END)["state"],"unavailable")
        s=snapshot();s["observed_at"]-=121
        self.assertEqual(observe(s,END)["reason"],"stale snapshot")
        s=snapshot();s["price_basis"]="ask"
        self.assertEqual(observe(s,END)["state"],"unavailable")
        s=snapshot();s["bars"][1][-1]["complete"]=False
        self.assertEqual(observe(s,END)["state"],"unavailable")

    def test_levels_untouched_and_projection_separate(self):
        s=snapshot()
        # Prior bars set two wider extrema, subsequent bars remain inside.
        s["bars"][1][50]["high"]=103;s["bars"][1][51]["low"]=97
        o=observe(s,END)
        targets=o["targets"]["observed_above"]+o["targets"]["observed_below"]
        self.assertTrue(targets)
        self.assertTrue(all(t["provenance"]=="observed_prior_range_extreme" for t in targets))
        self.assertTrue(o["targets"]["projected"])
        self.assertTrue(all(t["provenance"]=="hypothetical_range_width_extension" for t in o["targets"]["projected"]))

if __name__=="__main__":unittest.main()
