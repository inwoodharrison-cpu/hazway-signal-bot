"""Owner-only exact paper-plan export, no order or ledger mutation."""
import datetime as dt
import json
import os
import sqlite3
import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import server as S
from broker_access import issue_session
from scanner import collab,book as B
from strategy_direct import case_key,VERSION as DIRECT_VERSION
from signal_tracking import VERSION as MID_VERSION


class Export(unittest.TestCase):
    def setUp(self):
        import uuid
        self.path="file:export_"+uuid.uuid4().hex+"?mode=memory&cache=shared"
        self.anchor=sqlite3.connect(self.path,uri=True);self.addCleanup(self.anchor.close)
        self.now=time.time()
        self.password="synthetic-owner-password-123456"
        self.owner=issue_session(self.password,self.now)
        self.env=patch.dict(os.environ,{"OANDA_CHART_ACCESS_PASSWORD":self.password,"OANDA_CHART_DISPLAY":"1","HAZWAY_BE80":"0"})
        self.env.start();self.addCleanup(self.env.stop)
        self.mode=patch.object(S,"SIGNAL_MODE","paper");self.mode.start();self.addCleanup(self.mode.stop)
        self.d=patch.object(S,"db",side_effect=self.db);self.d.start();self.addCleanup(self.d.stop)
        with self.db() as c:
            c.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,symbol TEXT,status TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,received TEXT,tracking_version TEXT,be80_bar REAL,raw TEXT)")
            c.execute("CREATE TABLE strategy_direct_cases(case_id TEXT PRIMARY KEY,confirmed_at INTEGER,evidence TEXT,signal_id INTEGER)")
            c.execute("CREATE TABLE scanner_paper(id INTEGER PRIMARY KEY,sym TEXT,origin TEXT,source TEXT,status TEXT,side TEXT,entry REAL,stop REAL,target REAL,opened REAL,close_by REAL,trail REAL,lock REAL,partial_at REAL,partial_profile TEXT,partial_be REAL,partial_tiers REAL,manual_target REAL,best REAL,mark_at REAL)")
            for i,version in ((1,MID_VERSION),(2,None),(3,MID_VERSION)):
                sig={"symbol":"XAUUSD","strat":"Gold","side":"BUY","tf":"5","time":int(self.now)//300*300-300*i,"entry":2000.,"sl":1992.,"tp1":2016.,"tp2":2040.,
                     "strategy_direct":{"version":DIRECT_VERSION,"verified":True},"private_secret":"DO_NOT_EXPORT"}
                c.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(i,"XAUUSD","OPEN","BUY",2000.,1992.,2016.,2040.,dt.datetime.fromtimestamp(self.now-120,dt.timezone.utc).isoformat(),version,None,json.dumps(sig)))
                if i!=3:
                    data={"version":DIRECT_VERSION,"state":"published","signal":sig,"mandatory":sig["strategy_direct"]}
                    c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(case_key(sig),sig["time"]+300,json.dumps(data),i))
            for i,profile,count in ((1,B.GOLD_PARTIAL_PROFILE,0),(2,B.GOLD_RUN_PROFILE,1)):
                c.execute("INSERT INTO scanner_paper VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(i,"XAUUSD","gold","oanda","OPEN","BUY",2000.,1992.,2040.,self.now-120,self.now+3600,10. if i==2 else None,None,self.now-60,profile,1,count,None,None,self.now-1))
        collab.init(self.db)
        self.token=collab.accept(self.db,collab.invite(self.db)["code"])["token"]
        self.assertEqual(collab.role(False,self.token,self.db),"collab")
        self.client=TestClient(S.app)

    def db(self):
        return sqlite3.connect(self.path,uri=True)

    def get(self,path,owner=False):
        return self.client.get(path,cookies={"hazway_broker_session":self.owner} if owner else {})

    def check_cache(self,r):
        self.assertEqual(r.headers["cache-control"],"private, no-store")
        self.assertEqual(r.headers["vary"],"Cookie")

    def test_anonymous_and_valid_collaborator_denied_before_lookup(self):
        with patch.object(S,"db",side_effect=AssertionError("denied requests must not read DB")):
            for path in ("/api/desk/paper-plan/auto/1","/api/desk/paper-plan/invalid/bad","/api/desk/paper-plan/signal/9999"):
                a=self.get(path);b=self.client.get(path,cookies={collab.COOKIE:self.token})
                for r in (a,b):
                    self.assertEqual(r.status_code,403);self.check_cache(r)
                    self.assertEqual(r.json(),{"detail":"Owner plan access required"})
            self.assertEqual(self.client.get("/api/desk/paper-plan/auto/1",params={"token":self.owner}).status_code,403)

    def test_owner_exports_exact_and_preflight_compatible(self):
        from mt5.plan_preflight import preflight_plan
        for book,expected in (("signal",["0.5","0.5"]),("auto",["0.25"]*4)):
            r=self.get(f"/api/desk/paper-plan/{book}/1",True)
            self.assertEqual(r.status_code,200);self.check_cache(r)
            self.assertIn("attachment",r.headers["content-disposition"])
            p=r.json();self.assertEqual(p["state"],"described")
            self.assertFalse(p["activation"]);self.assertEqual(p["wire_version"],"not_implemented")
            self.assertEqual([x["fraction"] for x in p["legs"]],expected)
            self.assertEqual(p["entry"],"2000");self.assertEqual(p["initial_stop"],"1992")
            self.assertNotIn("DO_NOT_EXPORT",r.text);self.assertNotIn(self.owner,r.text)
            self.assertEqual(p["export"]["record_id"],1)
            arithmetic=preflight_plan(p,"0.04","0.01","10","0.01")
            self.assertIsNotNone(arithmetic["legs"])
        with self.db() as c:
            self.assertEqual(c.execute("SELECT status FROM signals WHERE id=1").fetchone()[0],"OPEN")
            self.assertEqual(c.execute("SELECT partial_tiers FROM scanner_paper WHERE id=1").fetchone()[0],0)
            self.assertEqual(c.execute("PRAGMA query_only").fetchone()[0],0)
            c.execute("BEGIN")
            c.execute("UPDATE scanner_paper SET partial_tiers=1 WHERE id=1")
            c.rollback()
            self.assertEqual(c.execute("SELECT partial_tiers FROM scanner_paper WHERE id=1").fetchone()[0],0)

    def test_unknown_legacy_runner_and_entitlement_no_payload(self):
        for path in ("/api/desk/paper-plan/signal/2","/api/desk/paper-plan/signal/3","/api/desk/paper-plan/auto/2","/api/desk/paper-plan/auto/999"):
            r=self.get(path,True);self.assertIn(r.status_code,(404,409));self.check_cache(r)
            self.assertIsNone(r.json()["plan"]);self.assertNotIn('"entry"',r.text)
            self.assertNotIn("content-disposition",r.headers)
        with self.db() as c:
            raw=json.loads(c.execute("SELECT raw FROM signals WHERE id=1").fetchone()[0]);raw["sl"]=1991
            c.execute("UPDATE signals SET raw=? WHERE id=1",(json.dumps(raw),))
        mismatch=self.get("/api/desk/paper-plan/signal/1",True)
        self.assertEqual(mismatch.status_code,409);self.assertIsNone(mismatch.json()["plan"])
        self.assertEqual(self.get("/api/desk/paper-plan/auto/0001",True).status_code,400)
        with patch.dict(os.environ,{"OANDA_CHART_DISPLAY":"0"}):
            self.assertEqual(self.get("/api/desk/paper-plan/auto/1",True).status_code,403)
        with patch.object(S,"SIGNAL_MODE","live"):
            self.assertIsNone(self.get("/api/desk/paper-plan/auto/1",True).json()["plan"])

if __name__=="__main__":unittest.main()
