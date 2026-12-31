import contextlib, json, sqlite3, unittest
from unittest.mock import patch
from scanner import gold_candidate_registry as R
from scanner import gold_candidate_coverage as E

class Registry(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        self.con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
        self.db=lambda:contextlib.nullcontext(self.con)
    def tearDown(self):self.con.close()
    def test_one_family_and_real_review_only(self):
        def row(name,positive=True):
            return {"name":name,"rules":"fixture rule","profiles":[{"possible_research_candidate":positive,"known":30,"entered":32,"stressed_R_known":3.0,"tp1_goal_screen":False,"mode":"structural 60–100p","tp1_pips":100}]}
        receipt={"version":E.VERSION,"state":"recorded","strategies":[row("Liquidity sweep 5m"),row("Prev-day high/low sweep 5m"),row("EMA pullback 5m (21/55)"),row("Bollinger squeeze 5m",False),row("Unknown detector")]}
        with patch.object(R.initial,"report",return_value={"state":"recorded","strategies":[]}),patch.object(E,"report",return_value=receipt):
            g=R.catalog(self.db);self.assertEqual(g["count"],2)
            self.assertFalse(g["publication"]);self.assertFalse(g["activation"])
            self.assertTrue(all(c["watch_eligible"] for c in g["candidates"]))
            ident=g["candidates"][0]["id"]
            self.assertFalse(R.approve(self.db,"x"*20));self.assertTrue(R.approve(self.db,ident))
            g=R.catalog(self.db)
            self.assertEqual(g["candidates"][0]["review"],"approved for paper forward review")
            self.assertFalse(g["candidates"][0]["activation"])
            self.con.execute("CREATE TABLE all_session_scan_audit(checkpoint INTEGER PRIMARY KEY,evidence TEXT NOT NULL)")
            first,second=[c["id"] for c in g["candidates"]]
            for at,ids,due in [(300,[first,second],2),(360,[],0)]:
                self.con.execute("INSERT INTO all_session_scan_audit VALUES(?,?)",(at,json.dumps({"provider":"oanda","candidate_watch":{"available":2,"due":due,"checked":len(ids),"errors":0,"detections":0,"checked_ids":ids,"detected_ids":[]}})))
            g=R.catalog(self.db)
            self.assertEqual(g["watch_receipt"]["due"],0)
            self.assertEqual(g["last_due_receipt"]["checked"],2)
            self.assertTrue(all(c["last_check"]=={"at":300,"detected":False} for c in g["candidates"]))

if __name__=="__main__":unittest.main()
