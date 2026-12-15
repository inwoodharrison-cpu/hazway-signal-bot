import unittest
import sqlite3
import json
from timeframe_review import context,review,native_closed,report,VERSION,KEYS
from strategy_direct import schema
T=1800000000
def bar(t,p,step=.1,complete=True):
    return dict(time=t,open=p,high=p+step+.1,low=p-.1,close=p+step,complete=complete)
def data():
    m=[bar(t,2000+(t-(T-3600))/600) for t in range(T-3600,T,60)]
    h={tf:[bar(t,1800+j) for j,t in enumerate(range(T-60*tf*60,T,tf*60))] for tf in (60,240)}
    return m,h
class MTF(unittest.TestCase):
    def test_four_stages_and_future_invariance(self):
        m,h=data(); s=dict(tf="5",time=T-300,side="BUY")
        x=review(s,m,h)
        self.assertEqual(x["4h_direction"]["direction"],"BUY")
        self.assertEqual(x["5m_entry"]["direction"],"BUY")
        self.assertEqual(x["cutoff"],T)
        self.assertTrue(x["complete"])
        self.assertEqual(x,review(s,m+[bar(T,5000)],{tf:rows+[bar(T,5000)] for tf,rows in h.items()}))
        self.assertEqual(set(KEYS),{k for k in x if k in KEYS})
    def test_missing_history_is_unavailable(self):
        m,h=data(); x=review(dict(tf="5",time=T-300,side="BUY"),m,{})
        self.assertFalse(x["complete"]); self.assertFalse(x["strict_shadow_eligible"])
        self.assertEqual(x["4h_direction"]["direction"],"UNAVAILABLE")
    def test_incomplete_native_not_used(self):
        self.assertEqual(native_closed({240:[bar(T-14400,2000,complete=False),bar(T,2000)]},240,T),[])
    def test_report_counts(self):
        with sqlite3.connect(":memory:") as con:
            schema(con)
            for i,eligible in enumerate((True,False)):
                x={"version":VERSION,"strict_shadow_eligible":eligible,"complete":True}
                con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(str(i),T,json.dumps({"mandatory":{"timeframe_review":x}}),i+1))
            con.execute("CREATE TABLE strategy_direct_outcomes(case_id TEXT,result TEXT)")
            con.execute("INSERT INTO strategy_direct_outcomes VALUES(?,?)",("1",json.dumps({"status":"TP2","R":2,"tp1":True})))
            r=report(con); self.assertEqual(r["published"],2); self.assertEqual(r["pending"],1); self.assertEqual(r["excluded_winners"],1)
    def test_role_evidence_is_relevant_only(self):
        from timeframe_review import role_evidence
        m,h=data(); ctx=context(m,h,T)
        self.assertEqual(set(role_evidence(ctx,'structure')),{"1h_structure"})
        self.assertEqual(set(role_evidence(ctx,'head')),set(KEYS))
        self.assertEqual(role_evidence(ctx,'news'),{})
if __name__=="__main__": unittest.main()
