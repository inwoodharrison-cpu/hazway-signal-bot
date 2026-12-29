import sqlite3,tempfile,unittest
from types import SimpleNamespace
from scanner import book as B

class PaperPartials(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=lambda:sqlite3.connect(self.tmp.name+"/db")
        B.init(self.db);self.now=2000000000
        with self.db() as c:
            c.execute("INSERT INTO scanner_paper(opened,sym,side,setup,source,entry,stop,target,rr,trail,best,spread,last_bar,live_r) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(self.now-3600,"XAUUSD","SELL","Gold H4 pullback","oanda",2500,2510,2400,10,15,2495,.3,self.now-900,.5))
        self.m=SimpleNamespace(source="oanda",quote=self.quote(2495,self.now),bars={})
        self.markets={"XAUUSD":self.m}
    def tearDown(self):self.tmp.cleanup()
    def quote(self,ask,ts):return {"bid":ask-.3,"ask":ask,"ts":ts,"tradeable":True}
    def row(self):return B.rows(self.db,"SELECT * FROM scanner_paper")[0]
    def activate(self):B.manual_paper(self.db,self.markets,self.now,1,"partials")
    def tick(self,ask,ts):
        self.m.quote=self.quote(ask,ts)
        return B.track_paper(self.db,self.markets,ts)
    def test_partial_ladder_and_idempotence(self):
        self.activate()
        self.tick(2488,self.now) # exact activation quote timestamp cannot trigger
        self.assertEqual(self.row()["partial_tiers"],0)
        self.tick(2488,self.now+1)
        t=self.row()
        self.assertEqual(t["partial_tiers"],1)
        self.assertAlmostEqual(t["partial_realized"],.4)
        self.assertAlmostEqual(t["live_r"],.4+.6*1.2)
        acct=B.paper_account(self.db,1)
        self.assertAlmostEqual(acct["balance"],10040)
        self.assertAlmostEqual(acct["equity"],10112)
        self.tick(2488,self.now+2)
        self.assertEqual(len(B.rows(self.db,"SELECT * FROM scanner_paper_partial")),1)
        self.tick(2478,self.now+3)
        self.assertAlmostEqual(self.row()["partial_realized"],1.2)
        done=self.tick(2468,self.now+4)
        self.assertEqual(done[0]["status"],"TARGET")
        self.assertAlmostEqual(done[0]["r"],1.8)
        self.assertEqual([r["price"] for r in B.rows(self.db,"SELECT * FROM scanner_paper_partial ORDER BY tier")],[2490,2480,2470])
        self.assertEqual(B.proof(self.db,30),{})
        self.assertAlmostEqual(B.paper_account(self.db,1)["balance"],10180)
        self.tick(2460,self.now+5)
        self.assertEqual(len(B.rows(self.db,"SELECT * FROM scanner_paper_partial")),3)
    def test_four_target_gold_ladder_closes_at_tp4(self):
        self.activate()
        with self.db() as c: c.execute("UPDATE scanner_paper SET partial_profile=? WHERE id=1",(B.GOLD_PARTIAL_PROFILE,))
        self.tick(2488,self.now+1); self.assertAlmostEqual(self.row()["partial_realized"],.25)
        self.tick(2478,self.now+2); self.assertAlmostEqual(self.row()["partial_realized"],.75)
        self.tick(2468,self.now+3); self.assertAlmostEqual(self.row()["partial_realized"],1.5)
        self.assertEqual(self.row()["status"],"OPEN")
        done=self.tick(2458,self.now+4)
        self.assertEqual(done[0]["status"],"TARGET"); self.assertAlmostEqual(done[0]["r"],2.5)
        self.assertEqual([r["price"] for r in B.rows(self.db,"SELECT * FROM scanner_paper_partial ORDER BY tier")],[2490,2480,2470,2460])
        self.assertEqual(B.partial_info({**self.row(),"partial_profile":B.GOLD_PARTIAL_PROFILE})["targets"][3]["price"],2460)
    def test_first_plan_trades_keep_three_tiers(self):
        self.activate()
        self.assertEqual(len(B.partial_info(self.row())["targets"]),3)
    def test_open_gold_trade_trail_is_set_to_100_pips_once(self):
        with self.db() as c: c.execute("UPDATE scanner_paper SET partial_at=NULL,trail=60 WHERE id=1")
        self.assertEqual(B.trail_open_gold_once(self.db),1)
        self.assertAlmostEqual(self.row()["trail"],10.0)
        self.assertEqual(B.trail_open_gold_once(self.db),0)
    def test_open_trade_on_old_partial_plan_trails_and_loses_far_targets(self):
        self.activate();self.tick(2488,self.now+1)            # TP1 taken, 40% banked
        self.assertEqual(self.row()["partial_tiers"],1)
        self.assertEqual(len(B.partial_info(self.row())["targets"]),3)
        self.assertEqual(B.trail_open_gold_partials_once(self.db),1)
        self.assertEqual(B.trail_open_gold_partials_once(self.db),0)
        t=self.row()
        self.assertAlmostEqual(t["trail"],10.0)
        self.assertEqual([q["r"] for q in B.partial_info(t)["targets"]],[1])   # no TP2, TP3 left
        self.tick(2470,self.now+2)                           # far past old TP2: still open, nothing closed
        self.assertEqual(self.row()["status"],"OPEN")
        self.assertAlmostEqual(self.row()["partial_realized"],.4)
    def test_stop_and_manual_close_weighted(self):
        self.activate();self.tick(2488,self.now+1)
        # Existing trailing stop at 2503, hit by executable quote.
        done=self.tick(2503,self.now+2)
        self.assertEqual(done[0]["status"],"STOP")
        self.assertAlmostEqual(done[0]["r"],.4-.6*.3)
    def test_manual_close_after_partial(self):
        self.activate();self.tick(2488,self.now+1)
        self.m.quote=self.quote(2485,self.now+2)
        res=B.manual_paper(self.db,self.markets,self.now+2,1,"close")
        self.assertAlmostEqual(res["r"],.4+.6*1.5)
    def test_no_backfilled_tier_on_closed_candle(self):
        self.activate()
        self.m.bars={15:[(self.now-900,2498,2500,2470,2495)]}
        self.tick(2495,self.now+1)
        self.assertEqual(self.row()["partial_tiers"],0)
        self.assertRaises(ValueError,B.manual_paper,self.db,self.markets,self.now+1,1,"partials")

    def test_optional_be_after_tp1(self):
        B.manual_paper(self.db,self.markets,self.now,1,"partials_be")
        self.assertEqual(B.stop_now(self.row()),2510)
        self.tick(2488,self.now+1)
        self.assertEqual(B.stop_now(self.row()),2500)
        self.assertEqual(B.exit_plan(self.row())["partial"]["be_after_tp1"],True)
        done=self.tick(2500,self.now+2)
        self.assertEqual(done[0]["status"],"STOP")
        self.assertAlmostEqual(done[0]["r"],.4)

    def test_default_gold_only_and_versioned_proof(self):
        # Existing row is unrelated test history and closed to permit new entry.
        now=1798442600
        with self.db() as c: c.execute("UPDATE scanner_paper SET status='STOP',closed=?,r=-1",(now-50000,))
        # # weekday, live market in isolated test
        card={"sym":"XAUUSD","origin":"gold","source":"oanda","side":"SELL","strength":80,"spread":.3,
              "plan":{"entry":2500,"stop":2510,"target":2400,"rr":10,"tag":"Gold H4 pullback","level":2500,"trail":15}}
        self.assertTrue(B.open_paper(self.db,card,now))
        t=B.rows(self.db,"SELECT * FROM scanner_paper WHERE status='OPEN'")[0]
        self.assertEqual(t["partial_profile"],B.GOLD_PARTIAL_PROFILE)
        self.assertEqual(t["partial_be"],1)
        self.assertEqual(t["target"],2400)
        self.assertEqual(B.gold_partial_results(self.db)["open"],1)
        self.assertTrue(B.open_ended(t))
        other={**card,"sym":"EURUSD","origin":"scanner","plan":{**card["plan"],"tag":"Other"}}
        self.assertTrue(B.open_paper(self.db,other,now))
        self.assertIsNone(B.rows(self.db,"SELECT * FROM scanner_paper WHERE sym='EURUSD'")[0]["partial_at"])

    def test_exact_current_identity_migration(self):
        self.now=B.GOLD_CURRENT_PAPER_OPENED+3600
        with self.db() as c:
            c.execute("UPDATE scanner_paper SET id=6,opened=?,last_bar=?,origin='gold' WHERE id=1",(B.GOLD_CURRENT_PAPER_OPENED,self.now-900))
        self.m.quote=self.quote(2495,self.now)
        B.track_paper(self.db,self.markets,self.now)
        t=self.row()
        self.assertEqual(t["partial_profile"],B.GOLD_PARTIAL_PROFILE)
        self.assertEqual(t["partial_tiers"],0)
        self.assertEqual(t["partial_be"],1)
        self.tick(2495,self.now+1)
        self.assertEqual(len(B.rows(self.db,"SELECT * FROM scanner_paper_manual")),1)

    def test_wrong_identity_never_migrates(self):
        self.now=B.GOLD_CURRENT_PAPER_OPENED+3600
        with self.db() as c:
            c.execute("UPDATE scanner_paper SET id=6,opened=?,last_bar=?,origin='gold' WHERE id=1",(B.GOLD_CURRENT_PAPER_OPENED-1,self.now-900))
        self.m.quote=self.quote(2495,self.now)
        B.track_paper(self.db,self.markets,self.now)
        self.assertIsNone(self.row()["partial_at"])
