import sqlite3, tempfile, unittest
from types import SimpleNamespace
from scanner import book as B
class PaperManual(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        def db(): return sqlite3.connect(self.tmp.name+'/db')
        self.db=db; B.init(db)
        self.now=2000000000
        with db() as con:
            con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,source,entry,stop,target,rr,trail,best,spread,last_bar,live_r) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(self.now-3600,'XAUUSD','SELL','test','oanda',2500,2510,2400,10,15,2495,.3,self.now-900,.5))
        self.q={'bid':2494.7,'ask':2495,'ts':self.now,'tradeable':True}
        self.markets={'XAUUSD':SimpleNamespace(source='oanda',quote=self.q)}
    def tearDown(self): self.tmp.cleanup()
    def test_override_and_close(self):
        self.assertRaises(ValueError,B.manual_paper,self.db,self.markets,self.now,1,'target',2500)
        result=B.manual_paper(self.db,self.markets,self.now,1,'target',2490)
        self.assertEqual(result['target'],2490)
        t=B.rows(self.db,"SELECT * FROM scanner_paper")[0]
        self.assertEqual(t['target'],2400)
        self.assertEqual(B.target_now(t),2490)
        self.assertEqual(B.exit_plan(t)['mode'],'fixed')
        self.assertEqual(B.paper_step(t,[(self.now-900,2495,2496,2485,2495)],self.q,self.now)[0],'OPEN')
        self.assertEqual(B.paper_step(t,[],dict(self.q,bid=2489.6,ask=2489.9,ts=self.now+1),self.now+1)[0],'TARGET')
        result=B.manual_paper(self.db,self.markets,self.now,1,'close')
        self.assertAlmostEqual(result['r'],0.5)
        self.assertEqual(B.rows(self.db,"SELECT * FROM scanner_paper")[0]['status'],'MANUAL')
        self.assertEqual(B.proof(self.db,30),{})
        self.assertEqual(len(B.rows(self.db,"SELECT * FROM scanner_paper_manual")),2)
        self.assertRaises(ValueError,B.manual_paper,self.db,self.markets,self.now,1,'close')
    def test_stale_or_wrong_source_refused(self):
        self.assertRaises(ValueError,B.manual_paper,self.db,self.markets,self.now+120,1,'close')
        self.assertRaises(ValueError,B.manual_paper,self.db,{},self.now,1,'close')

    def test_endpoint_without_owner_denied(self):
        import server
        from fastapi.testclient import TestClient
        from unittest.mock import patch
        with patch.object(server,"broker_authorized",return_value=False),patch.object(B,"manual_paper") as action:
            r=TestClient(server.app).post("/api/scanner/paper-action",json={"trade_id":1,"action":"close","confirm":True},headers={"x-hazway-request":"1"})
            self.assertEqual(r.status_code,401)
            action.assert_not_called()
