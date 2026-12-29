import json
import sqlite3
import unittest
import types
from structure_gate import entry_range, VERSION
from desk_forward import BAR_INTEGRITY_VERSION
import strategy_direct as SD
from test_strategy_direct import candidate, T

def flat():
    return [dict(time=T-(15-i)*300,open=2000,high=2001,low=1999,close=2000+(.1 if i%2 else -.1)) for i in range(15)]

class Range(unittest.TestCase):
    def test_middle_held(self):
        b=flat(); b[-1].update(open=1999.9,close=2000.3)
        x=entry_range(candidate(),b)
        self.assertTrue(x["compact"])
        self.assertFalse(x["passed"])
    def test_breakout_passes(self):
        b=flat(); b[-1].update(open=2000,high=2002,close=2001.8)
        x=entry_range(candidate(),b)
        self.assertTrue(x["breakout"]); self.assertTrue(x["passed"])
    def test_retest_passes(self):
        b=flat(); b[-2].update(open=2000,high=2002,close=2001.4)
        b[-1].update(open=2001.1,low=2000.95,high=2002.2,close=2002.1)
        self.assertTrue(entry_range(candidate(),b)["retest"])
    def test_reversal_edge(self):
        b=flat(); b[-1].update(open=1999.1,low=1998.6,high=2000.5,close=2000.4)
        s={**candidate(),"strat":"Liquidity sweep 5m"}
        self.assertTrue(entry_range(s,b)["edge_rejection"])
        self.assertTrue(entry_range(s,b)["passed"])
    def test_direction_and_gaps(self):
        b=flat(); b[-1].update(open=1999.7,close=1999.8)
        self.assertFalse(entry_range(candidate(),b)["passed"])
        b.pop(2)
        self.assertFalse(entry_range(candidate(),b)["passed"])
    def test_sell_symmetry(self):
        b=flat(); b[-1].update(open=2000,high=2002,close=2001.8)
        mirrored=[dict(time=x["time"],open=4000-x["open"],close=4000-x["close"],low=4000-x["high"],high=4000-x["low"]) for x in b]
        self.assertTrue(entry_range({**candidate(),"side":"SELL"},mirrored)["passed"])

class Ordering(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        SD.schema(self.con)
        self.con.execute("CREATE TABLE strategy_direct_outcomes(case_id TEXT PRIMARY KEY,result TEXT)")
    def tearDown(self): self.con.close()
    def insert(self,name,n,value,version=VERSION,integrity=BAR_INTEGRITY_VERSION,observed_at=T-1):
        for i in range(n):
            t=T-(i//3+1)*86400-i%3*300
            key=name+str(i)
            raw={"signal":{"strat":name},"mandatory":{"structure_gate":{"version":version,"state":"passed"}}}
            self.con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,NULL)",(key,t,json.dumps(raw)))
            self.con.execute("INSERT INTO strategy_direct_outcomes VALUES(?,?)",(key,json.dumps({"status":"TP2" if value>0 else "SL","R":value,"integrity_version":integrity,"observed_at":observed_at})))
    def test_insufficient_sample_keeps_order(self):
        self.insert("A",29,1); self.insert("B",30,2)
        c=[{"strat":"A","side":"BUY"},{"strat":"B","side":"BUY"}]
        self.assertEqual(SD.prioritize(self.con,c,T),c)
    def test_order_only_and_policy_isolation(self):
        self.insert("A",30,-1); self.insert("B",30,1); self.insert("C",30,10,"old")
        c=[{"strat":"A","side":"BUY"},{"strat":"B","side":"BUY"}]
        self.assertEqual(SD.prioritize(self.con,c,T),c[::-1])
        self.assertNotIn("C",SD.selection_evidence(self.con,T))
        c[1]["side"]="SELL"
        self.assertEqual(SD.prioritize(self.con,c,T),c)
    def test_legacy_outcomes_cannot_reorder(self):
        self.insert("A",30,-1); self.insert("B",30,1,integrity=None)
        c=[{"strat":"A","side":"BUY"},{"strat":"B","side":"BUY"}]
        self.assertEqual(SD.prioritize(self.con,c,T),c)
        self.assertNotIn("B",SD.selection_evidence(self.con,T))
    def test_advance_records_first_observation_once(self):
        from unittest.mock import patch
        sig=candidate()
        d={"signal":sig,"mandatory":{"verified":True,"risk_checks":True,
            "structure_gate":{"version":VERSION,"state":"passed"},"decision_at":T-60}}
        self.con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,NULL)",("a",T-60,json.dumps(d)))
        with patch("desk_forward.paper_result",return_value={"status":"TP2","R":1}) as simulate:
            SD.advance(self.con,[],T)
            SD.advance(self.con,[],T+60)
        result=json.loads(self.con.execute("SELECT result FROM strategy_direct_outcomes WHERE case_id='a'").fetchone()[0])
        self.assertEqual(result["observed_at"],T)
        self.assertEqual(result["integrity_version"],BAR_INTEGRITY_VERSION)
        self.assertEqual(simulate.call_count,1)
    def test_future_or_undated_outcomes_cannot_reorder(self):
        self.insert("A",30,-1); self.insert("B",30,1,observed_at=T+1)
        self.insert("C",30,2,observed_at=None)
        c=[{"strat":"A","side":"BUY"},{"strat":"B","side":"BUY"}]
        self.assertEqual(SD.prioritize(self.con,c,T),c)
        self.assertNotIn("B",SD.selection_evidence(self.con,T))
        self.assertNotIn("C",SD.selection_evidence(self.con,T))
        self.assertEqual(SD.prioritize(self.con,c,T+1),c[::-1])
    def test_invalid_outcomes_do_not_poison_other_strategies(self):
        self.insert("A",30,-1); self.insert("B",30,1); self.insert("C",30,float("nan"))
        self.con.execute("UPDATE strategy_direct_outcomes SET result='invalid JSON' WHERE case_id='C0'")
        c=[{"strat":"A","side":"BUY"},{"strat":"B","side":"BUY"}]
        self.assertEqual(SD.prioritize(self.con,c,T),c[::-1])
        self.assertNotIn("C",SD.selection_evidence(self.con,T))
    def test_published_proof_not_overwritten(self):
        S=types.SimpleNamespace(db=lambda:self.con)
        s=candidate()
        SD.record(S,s,"published",signal_id=7)
        SD.record(S,{**s,"entry":1234},"rejected","duplicate")
        d=json.loads(self.con.execute("SELECT evidence FROM strategy_direct_cases").fetchone()[0])
        self.assertEqual(d["signal"]["entry"],s["entry"]); self.assertEqual(d["state"],"published")

if __name__=="__main__": unittest.main()
