import unittest
from types import SimpleNamespace
from unittest.mock import patch
from decision_audit import threshold_grid,outcome_metrics
from broad_paper_replay import replay

SIG={"side":"BUY","entry":100,"sl":98,"tp1":104,"tp2":106,"risk_pips":20}
VOTES=[{"agent":"risk","dir":"NEUTRAL","conf":0,"veto":False},
       {"agent":"structure","dir":"BUY","conf":80,"veto":False},
       {"agent":"liquidity","dir":"BUY","conf":80,"veto":False}]

class OpportunityAuditTests(unittest.TestCase):
    def test_thresholds_and_safety(self):
        grid=threshold_grid(SIG,VOTES,{"support":75},7,{"state":"reviewed"})
        self.assertTrue(grid["7/70"]["eligible"])
        self.assertFalse(grid["7/80"]["eligible"])
        self.assertFalse(grid["8/60"]["eligible"])
        for votes in (VOTES[1:],VOTES+[{"agent":"news","dir":"NEUTRAL","conf":0,"veto":True}]):
            self.assertFalse(any(x["eligible"] for x in threshold_grid(SIG,votes,{"support":100},10,{"state":"reviewed"}).values()))
        self.assertFalse(any(x["eligible"] for x in threshold_grid(SIG,VOTES,{"support":100},10,{"state":"unavailable"}).values()))

    def test_outcomes(self):
        x=outcome_metrics([{"status":"TP2","R":2.5,"tp1":True},{"status":"SL","R":-1,"tp1":False},{"status":"pending"}])
        self.assertEqual(x["resolved"],2)
        self.assertEqual(x["tp2_rate"],.5)
        self.assertEqual(x["profit_factor"],2.5)
        self.assertEqual(x["positive"],1)

    def test_unarmed_candidate_is_graded_on_later_bars(self):
        t=12000
        rows=[dict(time=i,open=100,high=101,low=99,close=100) for i in range(0,t+300,60)]
        rows[-2].update(high=107)
        def signals(name,past,mode,prefix):
            return [{**SIG,"time":t-60}] if prefix[-1]["time"]==t-60 else []
        sg=SimpleNamespace(LINEUP={"inactive":(None,{},1)},ZONE_LINEUP={},signals=signals,session_of=lambda _: "ASIA")
        sm=SimpleNamespace(structure=lambda _: {},liquidity=lambda _: {},smc=lambda _: {})
        co=SimpleNamespace(regime=lambda _: {},collect=lambda *a:VOTES,decide=lambda *a:{"support":75})
        ep=SimpleNamespace(review=lambda *a,**kw:{"state":"reviewed"})
        with patch.dict("sys.modules",{"strategies":sg,"smc":sm,"council":co,"execution_plan":ep}):
            result=replay(rows,t,t+300,{"before_session":True},lambda *a:(7,{}))
        self.assertEqual(result["case_count"],1)
        self.assertIn("not armed for session",result["cases"][0]["reasons"])
        self.assertEqual(result["cases"][0]["result"]["status"],"TP2")
        self.assertEqual(result["groups"]["threshold:7/70"]["resolved"],1)
        self.assertEqual(result["groups"]["threshold:8/80"]["resolved"],0)

    def test_later_grading_never_expands_detection_window(self):
        t=12000
        rows=[dict(time=i,open=100,high=101,low=99,close=100) for i in range(0,t+300,60)]
        rows[-2]["high"]=107
        checkpoints=[]
        def signals(name,past,mode,prefix):
            checkpoints.append(prefix[-1]["time"])
            return [{**SIG,"time":t-60}] if prefix[-1]["time"]==t-60 else []
        sg=SimpleNamespace(LINEUP={"inactive":(None,{},1)},ZONE_LINEUP={},signals=signals,session_of=lambda _: "ASIA")
        sm=SimpleNamespace(structure=lambda _: {},liquidity=lambda _: {},smc=lambda _: {})
        co=SimpleNamespace(regime=lambda _: {},collect=lambda *a:VOTES,decide=lambda *a:{"support":75})
        ep=SimpleNamespace(review=lambda *a,**kw:{"state":"reviewed"})
        with patch.dict("sys.modules",{"strategies":sg,"smc":sm,"council":co,"execution_plan":ep}):
            result=replay(rows,t,t+60,{"selection_unknown":True},lambda *a:(7,{}),grade_end=t+300)
        self.assertEqual(checkpoints,[t-60])
        self.assertEqual(result["cases"][0]["result"]["status"],"TP2")
        self.assertNotIn("not armed for session",result["cases"][0]["reasons"])
        self.assertFalse(result["selection_known"])

    def test_shadow_grades_only_after_observation(self):
        import sqlite3,json
        from shadow_opportunities import schema,advance,report
        con=sqlite3.connect(":memory:")
        schema(con)
        x={**SIG,"strategy":"inactive","score":7,"reasons":["not armed for session"],"grid":threshold_grid(SIG,VOTES,{"support":75},7,{"state":"reviewed"})}
        con.execute("INSERT INTO broad_shadow_cases VALUES(?,?,?,NULL)",("id",301,json.dumps(x)))
        rows=[dict(time=300,low=90,high=110),dict(time=360,low=99,high=101),dict(time=420,low=100,high=107)]
        advance(con,rows,420)
        self.assertEqual(report(con)["recent"][0]["result"]["status"],"pending")
        advance(con,rows,480)
        self.assertEqual(report(con)["recent"][0]["result"]["status"],"TP2")
        self.assertEqual(report(con)["groups"]["threshold:7/70"]["resolved"],1)
        con.close()

if __name__=="__main__":
    unittest.main()
