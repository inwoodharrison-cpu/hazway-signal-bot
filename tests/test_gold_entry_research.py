import os
import datetime as dt
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scanner import book as B, gold_guard as G, goldrules as R, sdp_entry_research as SDP, gold_score_research as SCORE


class EntryResearch(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=os.path.join(self.tmp.name,"test.db")
        self.db=lambda: sqlite3.connect(self.path)
        B.init(self.db);G.init(self.db);SCORE.init(self.db)
        self.now=1_800_000_000
        self.m=SimpleNamespace(source="oanda",quote={"bid":3000.,"ask":3000.2,"ts":self.now,"tradeable":True},
                               bars={15:[]})
        self.candidate={"rule":"gold-break","bar":12,"variant":"zone_reclaim","side":"BUY",
                        "setup_at":self.now-3600,"confirmation_at":self.now,"zone":2999.8,
                        "confirmation_price":3000.1,"structural_stop":2993.2,"risk":7.,"rr":2.,"trail":0.}
    def test_separate_ledger_widens_only_and_persists_dedup(self):
        n=G.observe_entry_candidates(self.db,self.m,[self.candidate],self.now)
        self.assertEqual(n,3)  # 7-dollar structural, $8 and $10; never $6 inside invalidation
        self.assertEqual(G.observe_entry_candidates(self.db,self.m,[self.candidate],self.now),0)
        rows=B.rows(self.db,"SELECT * FROM gold_entry_research")
        self.assertEqual({r["stop_model"] for r in rows},{"structural","fixed_80","fixed_100"})
        self.assertTrue(all(r["stop"]<=self.candidate["structural_stop"] for r in rows))
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_paper"),[])
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_ideas"),[])
        # A fresh bid takes the structural stop; official record remains untouched.
        self.m.quote={"bid":2993.,"ask":2993.2,"ts":self.now+10,"tradeable":True}
        G.advance_entry_candidates(self.db,self.m,self.now+10)
        a=B.rows(self.db,"SELECT * FROM gold_entry_research WHERE stop_model='structural'")[0]
        self.assertEqual(a["status"],"STOP");self.assertLess(a["r"],-1)
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_paper"),[])
        self.assertEqual(G.entry_research_view(self.db)["variants"]["zone_reclaim|structural|rule_exit"]["closed"],1)

    def test_sdp_zone_targets_are_separate_not_calls(self):
        g={**self.candidate,"rule":SDP.RULE,"variant":"sdp_zone_flip","hold":12*3600}
        self.assertEqual(G.observe_entry_candidates(self.db,self.m,[g],self.now),6)
        t=B.rows(self.db,"SELECT * FROM gold_entry_research WHERE target_model='300_pips'")
        self.assertTrue(all(round(r["target"]-r["entry"],6)==30. for r in t))
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_ideas"),[])

    def test_stale_or_wrong_provider_never_records_hypothetical_fill(self):
        self.m.source="yahoo"
        self.assertEqual(G.observe_entry_candidates(self.db,self.m,[self.candidate],self.now),0)
        self.m.source="oanda";self.m.quote["ts"]=self.now-40
        self.assertEqual(G.observe_entry_candidates(self.db,self.m,[self.candidate],self.now),0)

    def test_score_ablation_preserves_actual_card_and_other_gates(self):
        now=dt.datetime(2026,12,28,12,tzinfo=dt.timezone.utc).timestamp()
        self.m.quote["ts"]=now
        self.m.bars[15]=[(now-900,3000,3001,2999,3000,10)]
        card={"sym":"XAUUSD","side":"BUY","origin":"scanner","strength":65,"source":"oanda","live":True,"spread":.2,"spread_atr":.03,
              "plan":{"entry":3000.2,"stop":2993.2,"target":3014.2,"rr":2,"level":3000,"tag":"PULLBACK","ready":True}}
        ctx={"rules":dict(B.rules(),live=False,min_score=70),"paper_open":[],"proof":{},"active":[],"now":now}
        paper={"open_r":0,"today_r":0};info={"hold":None}
        # The production structural validator is exercised elsewhere; this
        # isolates the score from session/news/risk and verifies no mutation.
        with patch.object(G,"protect",return_value=None):
            self.assertTrue(SCORE.observe(self.db,card,self.m,ctx,info,paper,False))
            self.assertEqual(card["strength"],65);self.assertNotIn("checked",card)
            self.assertFalse(SCORE.observe(self.db,card,self.m,ctx,info,paper,False))
            blocked={**card,"side":"SELL","held":"news blackout"}
            self.assertFalse(SCORE.observe(self.db,blocked,self.m,ctx,info,paper,False))
            passed={**card,"side":"SELL","strength":85,"plan":{**card["plan"],"entry":3000.,"stop":3007.,"target":2986.}}
            self.assertTrue(SCORE.observe(self.db,passed,self.m,ctx,info,paper,True))
            self.assertFalse(SCORE.observe(self.db,{**card,"plan":{**card["plan"],"tag":"other"}},self.m,{**ctx,"killed":True},info,paper,False))
            self.assertFalse(SCORE.observe(self.db,card,self.m,{**ctx,"rules":{**ctx["rules"],"live":True}},info,paper,False))
        view=SCORE.view(self.db)
        self.assertEqual(view["cohorts"]["score_blocked"]["observed"],1)
        self.assertEqual(view["cohorts"]["score_passed"]["observed"],1)
        self.assertIn("collect more",view["recommendation"])
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_paper"),[])
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_ideas"),[])

    def test_research_never_reuses_paper_signal_ref_after_trade_closes(self):
        card={"sym":"XAUUSD","side":"BUY","origin":"gold","strength":80,"source":"oanda","spread":.2,"ref":"gold-break:12",
              "plan":{"entry":3000.2,"stop":2993.2,"target":3014.2,"rr":2,"level":3000,"tag":"Gold H4 breakout"}}
        self.assertTrue(B.open_paper(self.db,card,self.now))
        with self.db() as con: con.execute("UPDATE scanner_paper SET status='TARGET',closed=?,r=2",(self.now+10,))
        self.assertFalse(B.open_paper(self.db,card,self.now+5*3600))


class SDPZones(unittest.TestCase):
    def test_strong_orange_zone_only_after_displacement_candle_closes(self):
        rows=[(i*300,100.0,101.,99.,100.1) for i in range(20)]
        rows[18]=(18*300,100.,101.,99.,100.9)
        rows[19]=(19*300,100.,100.,91.,92.)
        self.assertFalse(any(e[2]==-1 for e in SDP.zone_events(rows,5,"orange",5999)))
        self.assertTrue(any(e[0]==6000 and e[2]==-1 for e in SDP.zone_events(rows,5,"orange",6000)))

    def test_strong_blue_zone_only_after_fvg_closes(self):
        rows=[(i*900,100.,101.,99.,100.1) for i in range(20)]
        rows[19]=(19*900,105.,106.,104.,105.)
        self.assertFalse(any(e[2]==1 for e in SDP.zone_events(rows,15,"blue",17999)))
        self.assertTrue(any(e[0]==18000 and e[2]==1 for e in SDP.zone_events(rows,15,"blue",18000)))

    def test_purple_profile_uses_only_previous_complete_week_with_tick_volume(self):
        start=dt.datetime(2026,1,5,0,tzinfo=SDP.NY).timestamp()
        rows=[(start+i*600,100,101,99,100,10) for i in range(5*144)]
        next_week=start+7*86400
        rows.append((next_week,200,201,199,200,999999))
        result=list(SDP.purple_levels(rows))
        self.assertEqual(result[-2],())
        self.assertTrue(all(99<=v<=101 for v in result[-1]))
        self.assertEqual(SDP.profile([(*r[:5],0) for r in rows[:-1]]),())
        partial=rows[2*144:]
        self.assertEqual(list(SDP.purple_levels(partial))[-1],())

    def test_nested_m5_refinement_requires_closed_child_reclaim(self):
        rows=[(i*300,101.,102.,100.5,101.,10) for i in range(20)]
        rows[19]=(5700,101.,103.,100.5,102.5,10)
        parent=(4800,"blue",1,107.,98.,True)
        child=(5100,"orange",1,102.,100.,True)
        def events(rows,minutes,kind,now):
            return [parent] if minutes==15 else [child] if kind=="orange" else []
        with patch.object(SDP,"zone_events",side_effect=events):
            self.assertEqual(SDP.nested_signals(rows,[],5999),[])
            got=SDP.nested_signals(rows,[],6000)
            self.assertEqual(len(got),1)
            self.assertEqual(got[0]["variant"],"sdp_nested_m5_reclaim")
            self.assertEqual(got[0]["zone_far"],100.)
            self.assertLess(got[0]["structural_stop"],100.)
            self.assertEqual(got[0]["confirmation_at"],6000)

    def test_10_minute_bars_require_both_closed_5_minute_bars(self):
        b=[(0,100,101,99,100),(300,100,102,99,101),(600,101,102,100,101)]
        self.assertEqual(len(SDP.ten_minute(b,599)),0)
        self.assertEqual(len(SDP.ten_minute(b,600)),1)
        self.assertEqual(len(SDP.ten_minute(b,1200)),1)


if __name__=="__main__": unittest.main()
