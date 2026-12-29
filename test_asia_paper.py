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
            return [dict(time=t,side="BUY",entry=100,sl=99,tp1=102,tp2=103,risk_pips=10) for t in (last,last-300)]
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
    def test_fair_time_budget_rotates_attempts_across_checkpoints(self):
        from unittest.mock import patch
        lineup={n:(None,{},1) for n in ("a","b","c")}
        attempted={}; order=[]
        def signal(name,*args):
            order.append(name)
            if name=="a": raise RuntimeError("broken detector")
            return []
        for end in (60,120,180,240):
            with patch("asia_paper.time.monotonic",side_effect=[0,0,2]):
                detect([bar(t) for t in range(0,end,60)],end,lineup,signal,budget=1,attempted_at=attempted)
        self.assertEqual(order,["a","b","c","a"])
    def test_future_and_conflicting_candles_not_passed_to_detector(self):
        end=3600; lineup={"one":(None,{},1)}
        def signals(name,c,mode,c1):
            self.assertTrue(all(b["time"]<end for b in c1))
            self.assertNotIn(end-120,[b["time"] for b in c1])
            return []
        rows=[bar(t) for t in range(end-300,end+120,60)]
        rows.append({**bar(end-120),"close":101})
        hits,checked,errors,due=detect(rows,end,lineup,signals)
        self.assertEqual((hits,checked,errors,due),([], ["one"], {}, 1))
    def test_bad_or_conflicting_geometry_not_counted_as_checked(self):
        end=3600; lineup={"one":(None,{},1)}
        valid=dict(time=end-60,side="BUY",entry=100,sl=99,tp1=102,tp2=103,risk_pips=10)
        cases=([valid,{**valid,"tp1":101}],[valid,{**valid,"sl":101}],[{**valid,"risk_pips":float("nan")}])
        for candidates in cases:
            hits,checked,errors,due=detect([bar(end-60)],end,lineup,lambda *a:candidates)
            self.assertEqual((hits,checked,due),([],[],1))
            self.assertIn("one",errors)
        hits,checked,errors,due=detect([bar(end-60)],end,lineup,lambda *a:[valid,dict(valid)])
        self.assertEqual((len(hits),checked,errors,due),(1,["one"],{},1))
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

    def test_restart_restores_attempts_and_skips_future_or_bad_audit(self):
        import sqlite3, json, tempfile
        from pathlib import Path
        from asia_paper import schema, restore_scan_state
        from unittest.mock import patch
        lineup={n:(None,{},1) for n in ("a","b","c","new")}
        with tempfile.TemporaryDirectory() as d:
            dbfile=str(Path(d)/"research.db")
            class Server:
                def db(self): return sqlite3.connect(dbfile)
            first=Server()
            with first.db() as con:
                schema(con)
                for checkpoint,evidence in [
                    (60,{"checked":["a"],"errors":{"b":"detector failure"}}),
                    (120,{"checked":["c"],"errors":{}}),
                    (180,{"checked":"not a list","errors":["not a dict"]}),
                    (360,{"checked":["new"],"errors":{}})]:
                    con.execute("INSERT INTO all_session_scan_audit VALUES(?,?)",(checkpoint,json.dumps(evidence)))
                con.execute("INSERT INTO all_session_scan_audit VALUES(?,?)",(240,"malformed"))
            # Fresh server/SQLite connection, with no process-local attempted map.
            last,attempted=restore_scan_state(Server(),lineup,300)
            self.assertEqual(last,240)
            self.assertEqual(attempted,{"a":60,"b":60,"c":120})
            order=[]
            with patch("asia_paper.time.monotonic",side_effect=[0,0,2]):
                detect([bar(240)],300,lineup,lambda name,*a: order.append(name) or [],budget=1,attempted_at=attempted)
            self.assertEqual(order,["new"])

    def test_duplicate_checkpoint_cannot_add_candidates_or_overwrite_audit(self):
        import json,sqlite3, tempfile
        from pathlib import Path
        from asia_paper import save, restore_scan_state, DuplicateScan
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/"research.db")
            class Server:
                def db(self): return sqlite3.connect(path)
            at=120
            scan={"checkpoint":at,"checked":["first"],"errors":{},"session":"ASIA","due":1,"partial":False}
            hit={"strat":"first","side":"BUY","time":60,"tf":"1","entry":100,"sl":99,"tp1":102,"tp2":103}
            S=Server()
            self.assertEqual(save(S,[],[hit],at,scan)[0],1)
            with self.assertRaises(DuplicateScan):
                save(Server(),[],[{**hit,"strat":"second"}],at+1,{**scan,"checked":["second"]})
            with S.db() as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM asia_paper_cases").fetchone()[0],1)
                original=json.loads(con.execute("SELECT evidence FROM all_session_scan_audit").fetchone()[0])
                self.assertEqual(original["checked"],["first"])
                self.assertEqual(original["saved"],1)
            self.assertEqual(restore_scan_state(Server(),{"first":None,"second":None},at+1),(at,{"first":at}))

    def test_failed_save_rolls_back_scan_reservation_and_can_retry(self):
        import sqlite3
        from asia_paper import schema,save,restore_scan_state
        from unittest.mock import patch
        class Server:
            con=sqlite3.connect(":memory:")
            def db(self):return self.con
        S=Server()
        with S.db() as con:
            schema(con)
            con.execute("INSERT INTO asia_paper_cases VALUES(?,?,?,NULL)",("existing",60,'{"strat":"first","side":"BUY"}'))
        scan={"checkpoint":120,"checked":["second"],"errors":{},"session":"ASIA","due":1,"partial":False}
        with patch("asia_paper.paper_result",side_effect=RuntimeError("fixture failure")):
            with self.assertRaises(RuntimeError):
                save(S,[],[],120,scan)
        self.assertEqual(restore_scan_state(S,{"second":None},120),(None,{}))
        with patch("asia_paper.paper_result",return_value=None):
            self.assertEqual(save(S,[],[],120,scan)[0],0)
        self.assertEqual(restore_scan_state(S,{"second":None},120),(120,{"second":120}))

    def test_loop_does_not_save_candidate_expired_during_threshold_review(self):
        import asyncio, json, sqlite3, tempfile, types
        from pathlib import Path
        from unittest.mock import patch
        from asia_paper import loop
        import strategies, threshold_study
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/"research.db")
            class Server:
                agents=types.SimpleNamespace(market_status=lambda:(True,None))
                def db(self): return sqlite3.connect(path)
                def _spot_snapshot(self):return {"provider":"oanda","c1":[bar(60)]}
                def shared_quote(self):return {"provider":"oanda","streaming":True,"age_s":1}
                def record_transfer(self,*a):raise AssertionError("expired candidate reported")
            now=[125]
            def assess(*a): now[0]=196
            sig=dict(time=60,side="BUY",entry=100,sl=99,tp1=102,tp2=103,risk_pips=10)
            with patch.object(strategies,"LINEUP",{"candidate":(None,{},1)}), \
                 patch.object(strategies,"signals",return_value=[sig]), \
                 patch.object(threshold_study,"assess_research",side_effect=assess), \
                 patch("asia_paper.time.time",side_effect=lambda:now[0]), \
                 patch("asia_paper.asyncio.sleep",side_effect=asyncio.CancelledError), \
                 patch("builtins.print"):
                with self.assertRaises(asyncio.CancelledError):asyncio.run(loop(Server()))
            with Server().db() as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM asia_paper_cases").fetchone()[0],0)
                evidence=json.loads(con.execute("SELECT evidence FROM all_session_scan_audit").fetchone()[0])
                self.assertTrue(evidence["expired"])
                self.assertEqual(evidence["checked"],["candidate"])
                self.assertEqual(evidence["saved"],0)
