import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from scanner import book as B

T=1800000000
def quote(ask, at):
    return {"ask":ask,"bid":ask-.3,"ts":at,"tradeable":True}

class PaperMarkIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=lambda:sqlite3.connect(self.tmp.name+"/db")
        B.init(self.db)
        with self.db() as c:
            c.execute("""INSERT INTO scanner_paper(opened,sym,side,setup,source,entry,stop,target,rr,
                      trail,best,spread,last_bar,live_r) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (T,"XAUUSD","SELL","Gold H4 pullback","oanda",2500,2510,2400,10,15,2500,.3,T,0))
        self.m=SimpleNamespace(source="oanda",quote=quote(2499,T),bars={})
        self.markets={"XAUUSD":self.m}
    def tearDown(self):
        self.tmp.cleanup()
    def row(self):
        return B.rows(self.db,"SELECT * FROM scanner_paper")[0]
    def tick(self,ask,at,now=None):
        self.m.quote=quote(ask,at)
        return B.track_paper(self.db,self.markets,at if now is None else now)
    def activate(self):
        B.manual_paper(self.db,self.markets,T,1,"partials_be")
    def test_future_preentry_and_invalid_do_not_close(self):
        for q in [quote(2512,T-1),quote(2512,T+60),{**quote(2512,T),"bid":None},
                  {**quote(2512,T),"ask":float("inf")},{**quote(2512,T),"ts":float("nan")},
                  {**quote(2512,T),"bid":2513}]:
            self.m.quote=q
            self.assertEqual(B.track_paper(self.db,self.markets,T),[])
            self.assertIsNone(self.row()["mark_at"])
        self.assertEqual(self.tick(2512,T+1)[0]["status"],"STOP")
    def test_persisted_mark_refuses_out_of_order_quote_after_restart(self):
        self.tick(2489,T+10)
        before=self.row()
        B.init(self.db)
        self.assertEqual(self.tick(2512,T+9,T+11),[])
        after=self.row()
        for field in ("mark_at","best","live_r"):
            self.assertEqual(after[field],before[field])
        self.assertEqual(self.tick(2512,T+12)[0]["status"],"STOP")
    def test_incomplete_bar_not_used_for_quote_ordering(self):
        self.activate()
        # Supply the earlier completed candle: this test is about quote ordering,
        # not the separate missing-open-session interval protection.
        # A not-yet-completed candle must not settle or prevent an actual quote.
        self.m.bars={15:[(T,2499,2500,2497,2499),(T+900,2499,2512,2497,2499)]}
        self.tick(2488,T+1799,T+1799)
        self.assertEqual(self.row()["partial_tiers"],1)
        self.assertEqual(self.row()["status"],"OPEN")
    def test_completed_bar_blocks_older_partial_quote(self):
        self.activate()
        self.m.bars={15:[(T,2499,2500,2497,2499),(T+900,2499,2500,2497,2499)]}
        self.tick(2488,T+1799,T+1800)
        self.assertEqual(self.row()["partial_tiers"],0)
        self.assertEqual(self.row()["mark_at"],T+1800)
        self.tick(2488,T+1800)
        self.assertEqual(self.row()["partial_tiers"],1)
    def test_real_partial_then_new_be_stop_inside_skipped_candle(self):
        self.activate()
        self.tick(2488,T+1)
        self.assertEqual(self.row()["partial_tiers"],1)
        self.assertEqual(self.row()["last_bar"],T+900)
        self.assertEqual(self.tick(2500,T+2)[0]["status"],"STOP")
        self.assertAlmostEqual(self.row()["r"],.4)
    def test_completed_bar_watermark_does_not_refresh_old_quote_valuation(self):
        from scanner.paper_display import projection
        self.tick(2495,T+100)
        old=self.row()
        self.assertEqual(old["valuation_at"],T+100)
        self.m.bars={15:[(T,2499,2500,2496,2499)]}
        self.tick(2495,T+100,T+900)
        new=self.row()
        self.assertEqual(new["mark_at"],T+900)
        self.assertEqual(new["valuation_at"],T+100)
        self.assertEqual(new["live_r"],old["live_r"])
        self.assertEqual(projection(new,self.m,T+900,True)["mark_status"],"stale")
        B.init(self.db)
        self.assertEqual(self.row()["valuation_at"],T+100)
        self.tick(2495,T+901)
        self.assertEqual(self.row()["valuation_at"],T+901)
        self.assertEqual(projection(self.row(),self.m,T+901,True)["mark_status"],"recorded")

    def test_partial_weighted_mark_keeps_actual_quote_time(self):
        from scanner.paper_display import projection
        self.activate()
        self.tick(2488,T+1)
        old=self.row()
        self.assertEqual(old["valuation_at"],T+1)
        self.assertEqual(old["partial_tiers"],1)
        self.m.bars={15:[(T+900,2488,2489,2487,2488)]}
        self.tick(2488,T+1,T+1800)
        new=self.row()
        self.assertEqual(new["mark_at"],T+1800)
        self.assertEqual(new["valuation_at"],old["valuation_at"])
        self.assertAlmostEqual(new["live_r"],old["live_r"])
        self.assertEqual(projection(new,self.m,T+1800,True)["mark_status"],"stale")
        self.assertEqual(self.tick(2500,T+1801)[0]["status"],"STOP")
        self.assertAlmostEqual(self.row()["r"],.4)

    def test_manual_target_quote_does_not_relabel_old_mark(self):
        from scanner.paper_display import projection
        self.tick(2495,T+1)
        self.m.quote=quote(2490,T+20)
        B.manual_paper(self.db,self.markets,T+20,1,"target",2470)
        row=self.row()
        self.assertEqual(row["mark_at"],T+20)
        self.assertEqual(row["valuation_at"],T+1)
        self.assertAlmostEqual(row["live_r"],.5)
        self.assertEqual(projection(row,self.m,T+500,True)["mark_status"],"stale")

    def test_legacy_watermark_is_not_valuation_time(self):
        from scanner.paper_display import projection
        with self.db() as con:
            con.execute("UPDATE scanner_paper SET mark_at=?,live_r=.25 WHERE id=1",(T+10,))
        B.init(self.db)
        self.assertIsNone(self.row()["valuation_at"])
        p=projection(self.row(),self.m,T+15,True)
        self.assertEqual(p["mark_status"],"unknown_time")
        self.assertIsNone(p["mark_at"])

    def test_manual_close_rejects_older_quote(self):
        self.tick(2495,T+10)
        self.m.quote=quote(2500,T+9)
        with self.assertRaises(ValueError):
            B.manual_paper(self.db,self.markets,T+11,1,"close")
        self.m.quote=quote(2495,T+10)
        self.assertAlmostEqual(B.manual_paper(self.db,self.markets,T+11,1,"close")["r"],.5)

if __name__=="__main__": unittest.main()
