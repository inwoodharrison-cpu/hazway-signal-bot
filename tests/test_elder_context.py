import tempfile
import unittest
from pathlib import Path

from scanner import elder_context as C
from scanner import orderflow_evidence as E

T=14400*100
ASOF=T+2
WINDOWS=[(T-3600)*1000,(T-1800)*1000,(T-1800)*1000,T*1000]

def bar(t,px,**kw):
    return dict(time=t,open=px,high=px+1,low=px-1,close=px,complete=True,**kw)

def snap(trend=1):
    wave=(0,3,6,3,0,-3,-6,-3)
    h4=[bar(T+(i-30)*14400,200+trend*i*.7+wave[i%8]) for i in range(30)]
    return {"source":"oanda","sym":"XAUUSD","price_basis":"mid","observed_at":T+1,
            "bars":{240:h4,15:[bar(T-1800,200),bar(T-900,203)],5:[bar(T-300,204)]}}

def zone():
    return {"source":"oanda","sym":"XAUUSD","price_basis":"mid","tf_minutes":15,"kind":"DEMAND",
            "source_bar_at_s":T-1800,"known_at_s":T-900,"observed_at_s":T-900,
            "evidence_id":"fixture-zone","bottom":202,"top":204}

class ElderContext(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"evidence.db"
    def add(self,t,px,i):
        tr=[dict(e="aggTrade",s="XAUUSDT",a=i,T=t+1,p=str(px),q="1",m=False)]
        k=[t,str(px),str(px),str(px),str(px),"1",t+E.MINUTE-1,"0",1,"1"]
        self.assertEqual(E.admit(self.db,t,tr,k,first=t-1,last=t+E.MINUTE+1,observed_at=t+E.MINUTE+2,
                                 continuous=True,requested_at=t+E.MINUTE+1),"admitted")
    def populate(self,trend=1,skip=None):
        for i in range(60):
            if i!=skip:
                self.add(WINDOWS[0]+i*E.MINUTE,100+(10*trend if i>=30 else 0),i+1)
    def run_context(self,s=None,z=None,as_of=ASOF,windows=WINDOWS):
        return C.context(self.db,s if s is not None else snap(),windows,z if z is not None else zone(),as_of_s=as_of)
    def test_compatibility_never_signal_or_cross_venue_location(self):
        self.populate()
        x=self.run_context()
        self.assertEqual(x["h4_structure"]["direction"],"up")
        self.assertEqual(x["m30_profile_migration"]["direction"],"up")
        self.assertEqual(x["direction_compatibility"],"compatible_up")
        self.assertEqual(x["m15_location"]["location"],"inside")
        self.assertEqual(x["m5_observation"]["control_transfer"],"unavailable")
        self.assertEqual(x["cross_venue_location"]["state"],"unavailable")
        for k in ("entry","stop","target","signal","eligible","pass"):
            self.assertNotIn(k,x)
        self.assertEqual(x["m30_profile_migration"]["current_window_age_s"],2)
    def test_opposed_directions_unaligned(self):
        self.populate(-1)
        self.assertEqual(self.run_context()["direction_compatibility"],"unaligned")
        self.assertEqual(self.run_context(snap(-1))["direction_compatibility"],"compatible_down")
    def test_price_gap_conflict_future_and_unaligned(self):
        self.populate()
        for defect in ("gap","conflict","unaligned","incomplete"):
            s=snap()
            if defect=="gap": s["bars"][240].pop(5)
            elif defect=="conflict": s["bars"][240].append(bar(s["bars"][240][5]["time"],999))
            elif defect=="unaligned": s["bars"][240][5]["time"]+=60
            else: s["bars"][240][5]["complete"]=False
            x=self.run_context(s)
            self.assertEqual(x["h4_structure"]["state"],"unaligned" if defect=="unaligned" else "gap")
            self.assertEqual(x["direction_compatibility"],"unknown")
        s=snap(); s["observed_at"]=T-1
        self.assertEqual(self.run_context(s)["h4_structure"]["state"],"gap")
        s["observed_at"]=ASOF+1
        self.assertEqual(self.run_context(s)["h4_structure"]["state"],"unavailable")
    def test_causal_prefix_append_future_bars_and_venue_receipt(self):
        self.populate()
        a=self.run_context()
        s=snap()
        for tf in (240,15,5): s["bars"][tf].append(bar(T,999))
        self.add(T*1000,999,61)
        self.assertEqual(a,self.run_context(s))
    def test_profile_gap_never_inferred_from_spot(self):
        self.populate(skip=4)
        x=self.run_context()
        self.assertEqual(x["m30_profile_migration"]["state"],"gap")
        self.assertEqual(x["direction_compatibility"],"unknown")
        self.assertEqual(x["h4_structure"]["direction"],"up")
        self.assertNotIn("poc",x["m30_profile_migration"]["evidence"]["prior"])
    def test_profile_windows_frozen_and_exactly_aligned(self):
        self.populate()
        for windows,st in (([WINDOWS[0]+60000,*WINDOWS[1:]],"unaligned"),
                           ([*WINDOWS[:3],WINDOWS[3]+30*60*1000],"unavailable"),
                           ([WINDOWS[0],WINDOWS[3],WINDOWS[2],WINDOWS[3]],"unavailable")):
            self.assertEqual(self.run_context(windows=windows)["m30_profile_migration"]["state"],st)
    def test_zone_location_requires_prior_known_same_source_and_bar(self):
        self.populate()
        for changes in ({"price_basis":"bid"},{"source":"binance"},{"observed_at_s":T-899},
                        {"top":float("nan")},{"known_at_s":T-901},{"tf_minutes":5}):
            z={**zone(),**changes}
            self.assertEqual(self.run_context(z=z)["m15_location"]["state"],"unavailable")
        s=snap();s["bars"][15].pop(0)
        self.assertEqual(self.run_context(s)["m15_location"]["state"],"gap")
        self.assertEqual(self.run_context(z={**zone(),"bottom":205,"top":206})["m15_location"]["location"],"below")
        self.assertEqual(self.run_context(z={**zone(),"bottom":200,"top":201})["m15_location"]["location"],"above")
    def test_absent_or_wrong_source_does_not_create_db(self):
        s=snap();s["source"]="yahoo"
        x=self.run_context(s)
        self.assertEqual(x["h4_structure"]["state"],"unavailable")
        self.assertEqual(x["m30_profile_migration"]["state"],"unavailable")
        self.assertFalse(self.db.exists())
    def test_m5_gap_preserves_missing_price_and_unknown_transfer(self):
        self.populate()
        s=snap();s["bars"][5][0]["complete"]=False
        x=self.run_context(s)["m5_observation"]
        self.assertEqual((x["state"],x["control_transfer"],x["reason"]),("gap","unavailable","missing_completed_bar"))

if __name__=="__main__": unittest.main()
