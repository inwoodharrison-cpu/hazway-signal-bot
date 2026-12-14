import unittest
from asia_paper import detect, in_window
from datetime import datetime, timezone

def bar(t):
    return dict(time=t,open=100,high=101,low=99,close=100)

class AsiaPaperTest(unittest.TestCase):
    def test_due_and_complete_only(self):
        end=3600
        lineup={"one":(None,{},1),"five":(None,{},5),"fifteen":(None,{},15)}
        def signals(name,c,mode,c1):
            last=end-(60 if name=="one" else 300)
            return [dict(time=last,side="BUY"),dict(time=last-300,side="BUY")]
        hits,checked,errors,due=detect([bar(t) for t in range(0,end,60)],end,lineup,signals)
        self.assertEqual((len(hits),len(checked),errors,due),(3,3,{},3))
        hits,checked,errors,due=detect([bar(t) for t in range(0,end,60) if t!=end-120],end,lineup,signals)
        self.assertEqual([x["strat"] for x in hits],["one"])
        self.assertEqual(set(errors),{"five","fifteen"})
    def test_not_due_or_over_budget(self):
        hits,checked,errors,due=detect([bar(0)],60,{"five":(None,{},5)},lambda *a: self.fail("unexpected scan"))
        self.assertEqual((hits,checked,errors,due),([],[],{},0))
        hits,checked,errors,due=detect([bar(0)],60,{"one":(None,{},1)},lambda *a: self.fail("unexpected scan"),budget=0)
        self.assertEqual((hits,checked,errors,due),([],[],{},1))
    def test_window(self):
        def t(h): return datetime(2026,12,15,h,tzinfo=timezone.utc).timestamp()
        self.assertTrue(in_window(t(0)))
        self.assertTrue(in_window(t(6)))
        self.assertFalse(in_window(t(7)))

    def test_session_research_consumes_real_records(self):
        import sqlite3, json
        from asia_paper import schema, research_report
        class Server:
            con=sqlite3.connect(":memory:")
            def db(self): return self.con
        server=Server()
        at=datetime(2026,12,14,20,0,tzinfo=timezone.utc).timestamp()
        with server.db() as con:
            schema(con)
            scan={"session":"NEW YORK","partial":False,"due":2,"checked":["a","b"]}
            con.execute("INSERT INTO all_session_scan_audit VALUES(?,?)",(at,json.dumps(scan)))
            sig={"strat":"a","tf":"1","time":at-60}
            con.execute("INSERT INTO asia_paper_cases VALUES(?,?,?,?)",("id",at,json.dumps(sig),json.dumps({"status":"TP2","R":2.0,"tp1":True})))
        r=research_report(server,at-3600,at+3600)
        self.assertEqual(r["coverage"]["NEW YORK"]["strategy_checks"],{"a":1,"b":1})
        self.assertEqual(r["strategies"][0]["resolved"],1)
        self.assertEqual(r["strategies"][0]["tp2_rate"],1)

    def test_paper_events_only_on_new_persisted_transitions(self):
        import sqlite3
        from unittest.mock import patch
        from asia_paper import save
        class Server:
            con=sqlite3.connect(":memory:")
            def db(self): return self.con
        server=Server()
        at=datetime(2026,12,14,20,0,tzinfo=timezone.utc).timestamp()
        sig={"strat":"EMA pullback","side":"BUY","time":at-60,"tf":"1","entry":100,"sl":99,"tp1":102,"tp2":103}
        with patch("asia_paper.paper_result",return_value=None):
            count,_,events=save(server,[],[sig],at)
            self.assertEqual(count,1)
            self.assertEqual([e[3] for e in events],["paper_candidate_detected"])
            count,_,events=save(server,[],[sig],at+60)
            self.assertEqual((count,events),(0,[]))
        with patch("asia_paper.paper_result",return_value={"status":"TP2","R":2.0,"tp1":True}):
            count,_,events=save(server,[],[],at+120)
            self.assertEqual([e[3] for e in events],["paper_candidate_outcome"])
            self.assertEqual(save(server,[],[],at+180)[2],[])
