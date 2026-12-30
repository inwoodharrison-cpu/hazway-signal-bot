"""Offline regression tests for prospective research candle integrity."""
import unittest
from desk_forward import paper_result, COST_PRICE

START=600
PLAN={"entry":100,"sl":94,"tp1":106,"tp2":112}
SIG={"side":"BUY"}
def bar(t,lo=101,hi=103,**extra):
    return {"time":t,"low":lo,"high":hi,**extra}
def run(rows, now=900, sig=SIG):
    return paper_result(sig,PLAN,rows,START-1,now)

class ForwardIntegrity(unittest.TestCase):
    def test_invalid_direction_is_not_a_sell(self):
        self.assertEqual(run([bar(600)],sig={"side":"UNKNOWN"}),{"status":"invalid"})

    def test_conflicting_duplicate_cannot_choose_profitable_bar(self):
        rows=[bar(600,99,101),bar(660,93,102),bar(660,100,113)]
        for ordered in (rows,rows[::-1]):
            self.assertEqual(run(ordered),{"status":"data_gap"})

    def test_identical_duplicate_is_harmless(self):
        rows=[bar(600,99,101),bar(660,100,113),bar(660,100,113)]
        self.assertEqual(run(rows)["status"],"TP2")

    def test_gap_missing_after_entry_not_awarded_target(self):
        self.assertEqual(run([bar(600,99,101),bar(720,101,113)]),{"status":"data_gap"})

    def test_bad_or_incomplete_candle_is_not_price_evidence(self):
        for invalid in (bar(660,101,99),bar(660,float("nan"),113),
                        bar(660,100,113,complete=False),bar(660,100,113,close=200)):
            with self.subTest(invalid=invalid):
                self.assertEqual(run([bar(600,99,101),invalid,bar(720)]),{"status":"data_gap"})

    def test_stop_first_if_same_minute_hits_both(self):
        result=run([bar(600,99,101),bar(660,93,113)])
        self.assertEqual(result["status"],"SL")
        self.assertAlmostEqual(result["R"],round(-1-COST_PRICE/6,4))

    def test_entry_expiry_does_not_require_later_unrelated_candle(self):
        self.assertEqual(run([bar(600),bar(660),bar(720)],780),{"status":"unfilled"})

    def test_missing_minute_before_expiry_is_unknown(self):
        self.assertEqual(run([bar(600),bar(720)],780),{"status":"data_gap"})

    def test_incomplete_latest_minute_not_processed(self):
        self.assertIsNone(run([bar(600,99,101),bar(660,93,113)],690))


class SampledQuoteIntegrity(unittest.TestCase):
    def quotes(self, prices, side="BUY", ts=1000):
        from desk_forward import sampled_quote_result
        samples=[("boot",i+1,ts+i*2,ts+i*2,bid,ask) for i,(bid,ask) in enumerate(prices)]
        plan={"side":side,**PLAN}
        if side=="SELL":
            plan.update(sl=106,tp1=94,tp2=88)
        return sampled_quote_result(plan,samples,ts,samples[-1][3])

    def test_long_market_entry_uses_ask_exit_uses_bid(self):
        r=self.quotes([(99.8,100),(105.9,106.1),(112,112.2)])
        self.assertEqual(r["status"],"TP2")
        self.assertEqual(r["R"],1.5)
        self.assertEqual(r["samples"],3)

    def test_short_market_entry_uses_bid_exit_uses_ask(self):
        r=self.quotes([(100,100.2),(93.8,94),(87.8,88)],side="SELL")
        self.assertEqual(r["status"],"TP2")
        self.assertEqual(r["R"],1.5)

    def test_stop_gap_uses_observed_quote_not_guaranteed_level(self):
        r=self.quotes([(99.8,100),(93,93.2)])
        self.assertEqual(r["status"],"SL")
        self.assertEqual(r["R"],round(-7/6,4))

    def test_break_even_stop_can_slip_in_sampled_market(self):
        r=self.quotes([(99.8,100),(106,106.2),(99.7,99.9)])
        self.assertEqual(r["status"],"BE")
        self.assertEqual(r["R"],.475)

    def test_sequence_gap_and_restarted_capture_are_unknown(self):
        from desk_forward import sampled_quote_result
        for q in [("boot",3,1002,1002,112,112.2),("other",2,1002,1002,112,112.2),
                  ("boot",2,1020,1020,112,112.2)]:
            r=sampled_quote_result({"side":"BUY",**PLAN},[("boot",1,1000,1000,99.8,100),q],1000,1020)
            self.assertEqual(r["status"],"data_gap")
            self.assertNotIn("R",r)

    def test_no_future_sample_can_create_a_win(self):
        from desk_forward import sampled_quote_result
        r=sampled_quote_result({"side":"BUY",**PLAN},
           [("boot",1,1000,1000,99.8,100),("boot",2,1002,1002,112,112.2)],1000,1001)
        self.assertIsNone(r)

    def test_pending_vs_unobservable_entry(self):
        from desk_forward import sampled_quote_result
        self.assertIsNone(sampled_quote_result({"side":"BUY",**PLAN},[],1000,1005))
        self.assertEqual(sampled_quote_result({"side":"BUY",**PLAN},[],1000,1020)["status"],"data_gap")

    def test_actual_archive_replays_once_without_touching_signals(self):
        import json,sqlite3,tempfile,time,types
        from pathlib import Path
        from data_reliability import Archive,replay_cycle
        from desk_forward import quote_replay_summary
        with tempfile.TemporaryDirectory() as d:
            a=Archive(str(Path(d)/"quotes.db"))
            dbfile=str(Path(d)/"main.db")
            S=types.SimpleNamespace(db=lambda:sqlite3.connect(dbfile))
            t=time.time()-30
            a.flush([("boot",1,t-2,t-2,99.8,100),("boot",2,t,t,99.8,100),
                     ("boot",3,t+2,t+2,106,106.2),("boot",4,t+4,t+4,112,112.2)])
            case={"mandatory":{"verified":True,"risk_checks":["passed"],"structure_gate":{"state":"passed"},"decision_at":t},
                  "signal":{"side":"BUY",**PLAN}}
            with S.db() as con:
                con.execute("CREATE TABLE strategy_direct_cases(case_id TEXT PRIMARY KEY, confirmed_at INTEGER, evidence TEXT, signal_id INTEGER)")
                con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",("case",int(t)-1,json.dumps(case),1))
                con.execute("CREATE TABLE signals(id INTEGER)");con.execute("INSERT INTO signals VALUES(1)")
            replay_cycle(S,a,t+10);replay_cycle(S,a,t+10)
            with S.db() as con:
                result=quote_replay_summary(con)
                self.assertEqual(result["resolved"],1)
                self.assertEqual(result["statuses"],{"TP2":1})
                self.assertTrue(result["research_only"])
                self.assertEqual(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0],1)

    def test_archive_streams_beyond_old_cap_and_preserves_legacy(self):
        import json,sqlite3,tempfile,time,types
        from pathlib import Path
        from data_reliability import Archive,replay_cycle
        from desk_forward import quote_replay_summary,quote_replay_schema,QUOTE_VERSION,BAR_INTEGRITY_VERSION
        with tempfile.TemporaryDirectory() as d:
            a=Archive(str(Path(d)/"quotes.db"))
            dbfile=str(Path(d)/"main.db")
            S=types.SimpleNamespace(db=lambda:sqlite3.connect(dbfile))
            t=time.time()-61000
            a.flush([("boot",i+1,t+i,t+i,99.8,100) for i in range(60000)]+
                    [("boot",60001,t+60000,t+60000,112,112.2)])
            case={"mandatory":{"verified":True,"risk_checks":["passed"],"structure_gate":{"state":"passed"},"decision_at":t},
                  "signal":{"side":"BUY",**PLAN}}
            with S.db() as con:
                con.execute("CREATE TABLE strategy_direct_cases(case_id TEXT PRIMARY KEY, confirmed_at INTEGER, evidence TEXT, signal_id INTEGER)")
                con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",("case",int(t)-1,json.dumps(case),1))
                quote_replay_schema(con)
                con.execute("INSERT INTO strategy_direct_quote_outcomes VALUES(?,?,?)",
                    ("case","oanda-market-sample-v1",json.dumps({"status":"coverage_limit","samples":60000})))
                con.execute("CREATE TABLE strategy_direct_outcomes(case_id TEXT PRIMARY KEY,result TEXT NOT NULL)")
                con.execute("INSERT INTO strategy_direct_outcomes VALUES(?,?)",
                    ("case",json.dumps({"status":"TP2","R":1.2,"integrity_version":BAR_INTEGRITY_VERSION})))
            replay_cycle(S,a,t+60000)
            with S.db() as con:
                r=json.loads(con.execute("SELECT result FROM strategy_direct_quote_outcomes WHERE version=?",(QUOTE_VERSION,)).fetchone()[0])
                self.assertEqual((r["status"],r["samples"],r["R"],r["observed_seconds"]),("TP2",60001,1.5,60000))
                summary=quote_replay_summary(con)
                self.assertEqual(summary["legacy_outcomes"],1)
                self.assertEqual(summary["matched_case_comparison"]["pairs"],1)
                self.assertEqual(summary["matched_case_comparison"]["minute"]["avg_R"],1.2)
                con.execute("UPDATE strategy_direct_outcomes SET result=?",(json.dumps({"status":"TP2","R":2}),))
                self.assertEqual(quote_replay_summary(con)["matched_case_comparison"]["exclusions"],{"minute_legacy":1})

    def test_full_horizon_can_be_classified_after_candidate_age_cutoff(self):
        import json,sqlite3,tempfile,time,types
        from unittest.mock import patch
        from pathlib import Path
        from data_reliability import Archive,replay_cycle
        from desk_forward import quote_replay_summary,HORIZON
        with tempfile.TemporaryDirectory() as d:
            a=Archive(str(Path(d)/"quotes.db"))
            S=types.SimpleNamespace(db=lambda:sqlite3.connect(str(Path(d)/"main.db")))
            t=time.time()-HORIZON
            # Frozen archive snapshot before its next retention trim.
            with patch("data_reliability.time.time",return_value=t+HORIZON):
                a.flush([("boot",i+1,t+i*2,t+i*2,99.8,100) for i in range(HORIZON//2+1)])
            case={"mandatory":{"verified":True,"risk_checks":["passed"],"structure_gate":{"state":"passed"},"decision_at":t},
                  "signal":{"side":"BUY",**PLAN}}
            with S.db() as con:
                con.execute("CREATE TABLE strategy_direct_cases(case_id TEXT PRIMARY KEY, confirmed_at INTEGER, evidence TEXT, signal_id INTEGER)")
                con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",("case",int(t)-1,json.dumps(case),1))
            replay_cycle(S,a,t+HORIZON+20)
            with S.db() as con:
                result=quote_replay_summary(con)
                self.assertEqual(result["statuses"],{"horizon_open":1})
                self.assertEqual(result["resolved"],0)
                self.assertEqual(result["matched_case_comparison"]["exclusions"],{"quote_horizon_open":1})
                raw=json.loads(con.execute("SELECT result FROM strategy_direct_quote_outcomes").fetchone()[0])
                self.assertEqual(raw["observed_seconds"],HORIZON)


class EvidenceVersionIntegrity(unittest.TestCase):
    def test_old_results_remain_but_do_not_order_current_strategies(self):
        import json, sqlite3
        import strategy_direct as SD
        from structure_gate import VERSION as GATE
        from desk_forward import BAR_INTEGRITY_VERSION
        con=sqlite3.connect(":memory:")
        SD.schema(con)
        con.execute("CREATE TABLE strategy_direct_outcomes(case_id TEXT PRIMARY KEY,result TEXT NOT NULL)")
        now=60*86400.
        proof={"mandatory":{"structure_gate":{"version":GATE,"state":"passed"}},"signal":{"strat":"fixture"}}
        for i in range(30):
            key=str(i); t=now-(1+i//3)*86400+i
            con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,NULL)",(key,t,json.dumps(proof)))
            con.execute("INSERT INTO strategy_direct_outcomes VALUES(?,?)",(key,json.dumps({"R":1,"status":"TP2"})))
        self.assertEqual(SD.selection_evidence(con,now),{})
        self.assertEqual(con.execute("SELECT COUNT(*) FROM strategy_direct_outcomes").fetchone()[0],30)
        for i in range(30):
            con.execute("UPDATE strategy_direct_outcomes SET result=? WHERE case_id=?",
                (json.dumps({"R":1,"status":"TP2","integrity_version":BAR_INTEGRITY_VERSION,"observed_at":now-1}),str(i)))
        result=SD.selection_evidence(con,now)["fixture"]
        self.assertTrue(result["eligible_for_ordering"])
        self.assertEqual(result["resolved"],30)
        con.close()

    def test_selection_report_counts_excluded_and_pending_without_changing_ordering(self):
        import json, sqlite3
        import strategy_direct as SD
        from structure_gate import VERSION as GATE
        from desk_forward import BAR_INTEGRITY_VERSION
        con=sqlite3.connect(":memory:")
        SD.schema(con)
        con.execute("CREATE TABLE strategy_direct_outcomes(case_id TEXT PRIMARY KEY,result TEXT NOT NULL)")
        now=60*86400.
        proof={"mandatory":{"structure_gate":{"version":GATE,"state":"passed"}},"signal":{"strat":"fixture"}}
        current={"integrity_version":BAR_INTEGRITY_VERSION,"observed_at":now-1}
        cases=[
            (2,{"status":"TP2","R":2,**current}),
            (3,{"status":"unfilled",**current}),
            (4,{"status":"data_gap",**current}),
            (5,None),
            (6,{"status":"TP2","R":999}),
            (7,{"status":"TP2","R":999,**current,"observed_at":now+1}),
            (8,{"status":"TP2","R":"malformed",**current}),
            (20,{"status":"SL","R":-1,**current}),
            (21,{"status":"horizon_open",**current}),
        ]
        for i,(days,outcome) in enumerate(cases):
            key=str(i); t=now-days*86400
            con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,NULL)",(key,t,json.dumps(proof)))
            if outcome is not None:con.execute("INSERT INTO strategy_direct_outcomes VALUES(?,?)",(key,json.dumps(outcome)))
        # A held case isn't in the ranking policy cohort.
        held={"mandatory":{"structure_gate":{"version":GATE,"state":"held"}},"signal":{"strat":"fixture"}}
        con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,NULL)",("held",now-3600,json.dumps(held)))
        coverage={}
        ordinary=SD.selection_evidence(con,now)
        self.assertEqual(ordinary,SD.selection_evidence(con,now,coverage=coverage))
        c=coverage["fixture"]
        self.assertEqual(c["all_60d"]["recorded"],9)
        self.assertEqual(c["all_60d"]["classifiable"],3)
        self.assertEqual(c["all_60d"]["classifiable_rate"],.3333)
        self.assertEqual(c["recent_14d"]["status_counts"],{"resolved":1,"unfilled":1,"data_gap":1,"pending":1,"legacy":1,"not_observed_at_cutoff":1,"invalid":1})
        self.assertEqual(c["recent_14d"]["mean_classifiable_candidate_R"],1.)
        self.assertEqual(c["prior_46d"]["mean_classifiable_candidate_R"],-1.)
        self.assertEqual(ordinary["fixture"]["resolved"],2)
        self.assertFalse(ordinary["fixture"]["eligible_for_ordering"])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM strategy_direct_outcomes").fetchone()[0],8)
        con.close()

    def test_all_pending_coverage_without_outcomes_table(self):
        import json, sqlite3
        import strategy_direct as SD
        from structure_gate import VERSION as GATE
        con=sqlite3.connect(":memory:"); SD.schema(con)
        now=60*86400.
        proof={"mandatory":{"structure_gate":{"version":GATE,"state":"passed"}},"signal":{"strat":"pending_only"}}
        con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,NULL)",("pending",now-3600,json.dumps(proof)))
        coverage={}
        self.assertEqual(SD.selection_evidence(con,now,coverage=coverage),{})
        self.assertEqual(coverage["pending_only"]["all_60d"]["status_counts"],{"pending":1})
        self.assertIsNone(coverage["pending_only"]["all_60d"]["mean_classifiable_candidate_R"])
        con.close()

if __name__=="__main__":
    unittest.main()
