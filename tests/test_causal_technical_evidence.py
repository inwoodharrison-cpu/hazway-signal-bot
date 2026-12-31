"""Shared technical context must not manufacture bars, pivots or past sweeps."""
import datetime as dt,unittest
from unittest.mock import patch
import smc as S
from spot_evidence import closed_five_snapshot
from council import collect

T=int(dt.datetime(2026,12,28,7,0,tzinfo=dt.timezone.utc).timestamp())
def b(t,o=100.,h=101.,l=99.,c=100.,**extra):
    return dict(time=t,open=o,high=h,low=l,close=c,**extra)

class TechnicalEvidence(unittest.TestCase):
    def test_earlier_incomplete_and_duplicate_htf_buckets_never_complete(self):
        rows=[b(t) for t in range(T,T+2700,300)]
        rows=[x for x in rows if x["time"]!=T+300]
        rows.append(b(T+1200,100,104,99,103)) # conflict: earlier middle bucket invalid
        out=S.bars(rows,15)
        self.assertEqual([x["time"] for x in out],[T+1800])
        # Explicit forming row with an old timestamp cannot complete history.
        rows=[b(t,complete=t!=T+300) for t in range(T,T+900,300)]
        self.assertEqual(S.bars(rows,15),[])
    def test_canonical_snapshot_rejects_conflicting_and_forming_rows(self):
        good=b(T);conflict=b(T,100,104,99,103)
        r=closed_five_snapshot([good,good,conflict,b(T+300,complete=False),b(T+600)],T+900)
        self.assertEqual([x["time"] for x in r],[T+600])
    def test_pivots_do_not_bridge_gaps_or_flat_ties(self):
        rows=[b(T+i*300) for i in range(7)]
        self.assertEqual(S.swings(rows,3,step=300,strict=True),([],[]))
        rows[3]=b(T+900,100,105,95,100)
        self.assertEqual(S.swings(rows,3,step=300,strict=True),([(3,105)],[(3,95)]))
        rows[4]["time"]+=300
        self.assertEqual(S.swings(rows,3,step=300,strict=True),([],[]))
    def test_native_h1_used_only_when_exact_cutoff_and_completed(self):
        end=T+3600
        h1=[b(end-i*3600,complete=True) for i in range(40,0,-1)]
        c=[b(t) for t in range(end-3600,end,300)]
        result=S.structure(c,{60:h1})
        self.assertEqual(result["tfs"]["H1"]["source"],"native OANDA")
        self.assertEqual(result["tfs"]["H1"]["completed_through"],end)
        self.assertEqual(result["tfs"]["H1"]["trend"],"?") # flat, not synthetic HH/HL
        h1[-1]["complete"]=False
        self.assertNotEqual(S.structure(c,{60:h1})["tfs"]["H1"]["source"],"native OANDA")
    def test_replay_asia_range_known_only_after_session(self):
        start=T-7*3600
        rows=[b(t) for t in range(start,T,300)]
        # First completed London candle sweeps the already frozen Asia high.
        rows.append(b(T,100,102,99,100))
        r=S.liquidity(rows)
        events=[x for x in r["sweeps"] if x["level"]=="Asia range high"]
        self.assertEqual(len(events),1);self.assertEqual(events[0]["known_at"],T)
        self.assertEqual(events[0]["time"],T);self.assertEqual(r["bias"],"BEARISH")
        # No earlier candle can sweep a session range which has not closed.
        developing=S.liquidity(rows[:60])
        self.assertFalse(any(x["level"].startswith("Asia range") for x in developing["sweeps"]))
        self.assertTrue(any(x.get("developing") for x in developing["levels"]))
    def test_causal_sweep_consumed_and_missing_path_not_verified(self):
        start=T-7*3600;rows=[b(t) for t in range(start,T,300)]
        rows.extend([b(T,100,103,99,100),b(T+300,100,104,99,100)])
        r=S.liquidity(rows);self.assertEqual(len([x for x in r["sweeps"] if x["level"]=="Asia range high"]),1)
        self.assertFalse(any(x["name"]=="Asia range high" for x in r["levels"]))
        # A missing trading minute bucket after the level prevents a claim about unbroken liquidity.
        r=S.liquidity(rows[:-1]+[b(T+600,100,104,99,100)])
        self.assertFalse(any(x["level"]=="Asia range high" for x in r["sweeps"]))
    def test_FVG_not_created_across_missing_bucket_and_unfinished_HTF_can_invalidate(self):
        start=T-25*900
        # 22 full flat M15 bars, then a gap formation in the latest three.
        c=[b(t) for t in range(start,T-1800,300)]
        # Missing entire middle M15 before the jump must not create a FVG.
        c.extend([b(t,105,106,104,105) for t in range(T-900,T,300)])
        self.assertFalse(any("FVG" in z["type"] for z in S.smc(c)["zones"]))
        # Complete middle then new FVG is real.
        c=[b(t) for t in range(start,T-900,300)]+[b(t,105,106,104,105) for t in range(T-900,T,300)]
        x=[z for z in S.smc(c)["zones"] if z["type"]=="Bull FVG M15"]
        self.assertTrue(x)
        # First closed sub-bar of next forming M15 invalidates the gap's distal edge.
        c.append(b(T,105,106,100,100.5))
        self.assertFalse(any(z["type"]=="Bull FVG M15" and z["known_at"]==T for z in S.smc(c)["zones"]))
    def test_supply_zone_known_after_displacement_and_removed_on_closed_m5(self):
        start=T-40*900
        c=[]
        for i in range(40):
            args=(100,101,99,100)
            if i==35:args=(100,100.1,99.9,100)
            if i==36:args=(100,104,99.8,103.5)
            if i>=37:args=(104,105,103,104)
            c.extend(b(start+i*900+k*300,*args) for k in range(3))
        born=start+38*900
        zones=S.supply_demand(c,(15,))
        self.assertTrue(any(z["type"]=="demand" and z["known_at"]==born for z in zones))
        # A newly completed M5 inside the next forming M15 can invalidate it.
        c.append(b(T,104,104,98,98.5))
        self.assertFalse(any(z["type"]=="demand" and z["known_at"]==born for z in S.supply_demand(c,(15,))))
        # The displacement cannot bridge a missing M15 bucket.
        gap=[x for x in c[:-1] if not start+36*900<=x["time"]<start+37*900]
        self.assertFalse(any(z["type"]=="demand" and z["known_at"]==born for z in S.supply_demand(gap,(15,))))
    def test_single_available_frame_not_directional_council_vote(self):
        ctx={"intel":{"structure":{"tfs":{"H4":{"trend":"?"},"H1":{"trend":"?"},"M15":{"trend":"?"},"M5":{"trend":"UP"}}}}}
        votes=collect({"side":"BUY","risk_pips":80,"entry":100},ctx)
        v=next(x for x in votes if x["agent"]=="structure")
        self.assertEqual(v["dir"],"NEUTRAL")

if __name__=="__main__":unittest.main()
