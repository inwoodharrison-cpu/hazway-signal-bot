"""Prospective next feasible open timing research; never an entry gate."""
import json,sqlite3,types,unittest
import precision_engine as P
import strategy_direct as SD
from desk_forward import BAR_INTEGRITY_VERSION

BASE=1800000000
DECISION=BASE+25
FIRST=BASE+60
TF5=BASE+300
PLAN={"entry":2000.,"sl":1992.,"tp1":2016.,"tp2":2024.}
SIG={"side":"BUY","time":BASE-300,"tf":"5","strat":"Gold"}
def bar(t,o=2000,hi=2001,lo=1999,c=2000):return dict(time=t,open=o,high=hi,low=lo,close=c)
class NextOpen(unittest.TestCase):
    def test_no_lookahead_next_full_minute_and_stop_first(self):
        # Huge movement before decision and a target on entry candle don't
        # create profit. First feasible entry uses actual open at FIRST.
        rows=[bar(BASE,2000,2030,1990,2025),bar(FIRST,1999,2025,1996,2001),bar(FIRST+60,2001,2025,1990,2001)]
        self.assertIsNone(P.next_open_result(SIG,PLAN,rows,DECISION,60,FIRST+59))
        self.assertIsNone(P.next_open_result(SIG,PLAN,rows,DECISION,60,FIRST+60))
        r=P.next_open_result(SIG,PLAN,rows,DECISION,60,FIRST+120)
        self.assertEqual(r["status"],"SL")
        self.assertAlmostEqual(r["R"],-1-.25/7,places=4)
    def test_waiting_gap_and_invalidation(self):
        rows=[bar(FIRST),bar(FIRST+60),bar(FIRST+180),bar(TF5)]
        self.assertEqual(P.next_open_result(SIG,PLAN,rows,DECISION,300,TF5+60)["status"],"data_gap")
        rows=[bar(t) for t in range(FIRST,TF5+60,60)]
        rows[1]=bar(FIRST+60,2000,2017,1999,2000)
        r=P.next_open_result(SIG,PLAN,rows,DECISION,300,TF5+60)
        self.assertEqual((r["status"],r["timing_stage"]),("unfilled","invalidated_before_entry"))
    def test_same_frozen_gold_stop_band_and_sell_mirror(self):
        r=P.next_open_result(SIG,PLAN,[bar(FIRST,2003,2004,2002,2003)],DECISION,60,FIRST+60)
        self.assertEqual(r["timing_stage"],"outside_gold_stop_band")
        plan={"entry":2000,"sl":2008,"tp1":1984,"tp2":1976}
        sig={**SIG,"side":"SELL"}
        rows=[bar(FIRST,2001,2002,1975,1999),bar(FIRST+60,1999,2009,1970,1999)]
        r=P.next_open_result(sig,plan,rows,DECISION,60,FIRST+120)
        self.assertEqual(r["status"],"SL")
    def test_only_newly_frozen_published_candidate_has_variant(self):
        c=sqlite3.connect(":memory:");self.addCleanup(c.close);c.row_factory=sqlite3.Row
        SD.schema(c);P.schema(c)
        p={"version":P.VERSION,"decision_at":DECISION,"execution":{"state":"passed"},"regime":{"state":"test"},"plans":{"original":PLAN}}
        for k,state,frozen in (("old","published",False),("new","published",True),("held","rejected",True),("late","published",True),("unclocked","published",True)):
            d={"state":state,"signal":SIG,"mandatory":{"precision":dict(p)}}
            if k!="unclocked":d["published_at"]=FIRST+1 if k=="late" else DECISION+1
            if frozen:d["mandatory"]["precision"]["entry_timing"]={"version":P.ENTRY_TIMING_VERSION,"decision_at":DECISION,"variants":{"next_m1_open":60}}
            c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(k,BASE,json.dumps(d),1 if state=="published" else None))
        rows=[bar(FIRST,2000,2001,1990,1999),bar(FIRST+60)]
        P.advance(c,rows,FIRST+120)
        outcomes=c.execute("SELECT case_id,result FROM precision_outcomes WHERE variant='next_m1_open'").fetchall()
        self.assertEqual([r["case_id"] for r in outcomes],["new"])
        self.assertEqual(json.loads(outcomes[0]["result"])["entry_timing_version"],P.ENTRY_TIMING_VERSION)
        r=P.report(c)["paired"]["next_m1_open"]
        self.assertEqual(r["matched"],1)
if __name__=="__main__":unittest.main()
