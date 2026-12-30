"""Offline tests against the actual publication function; no provider or Telegram calls."""
import ast
import asyncio
import datetime as dt
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import types
import unittest
from unittest.mock import patch

import strategy_direct as SD
import strong_policy as SP

ROOT=Path(__file__).resolve().parent.parent
STAMP=1800000030
T=STAMP//300*300

def rows():
    return [dict(time=t,open=2000-(T-t)/6000,high=2000-(T-t-60)/6000+.3,
                 low=2000-(T-t)/6000-.3,close=2000-(T-t-60)/6000) for t in range(T-7200,T,60)]

def native_history():
    return {tf:[dict(time=t,open=1900+i,high=1901.2+i,low=1899.8+i,close=1901+i,complete=True)
                for i,t in enumerate(range(T-60*tf*60,T,tf*60))] for tf in (60,240)}

def candidate():
    return dict(strat="EMA pullback 5m (21/55)",symbol="XAUUSD",tf="5",side="BUY",
                time=T-300,entry=2000,sl=1996,tp1=2008,tp2=2012,risk_pips=40,
                setup="STRATEGY DIRECT · EMA pullback 5m (21/55)",
                strategy_direct={"verified":True,"required":["a"],"satisfied":["a"]})

def extracted(path,names,env):
    tree=ast.parse((ROOT/path).read_text())
    code=ast.Module(body=[x for x in tree.body if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) and x.name in names],type_ignores=[])
    exec(compile(code,str(path),"exec"),env)
    return env

class Publication(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        self.con.row_factory=sqlite3.Row
        self.con.execute("""CREATE TABLE signals(id INTEGER PRIMARY KEY,received TEXT,symbol TEXT,tf TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,risk_pips REAL,setup TEXT,score REAL,verdict TEXT,review TEXT,raw TEXT,status TEXT)""")
        self.ledger_events=[]; self.rejected=[]; self.fail_notify=False
        self.quote=dict(status="STREAMING",streaming=True,timestamp=T+25,price=1999.5)
        news=dict(at=dt.datetime.fromtimestamp(STAMP,dt.timezone.utc).isoformat(),sources=["Forex Factory"],calendar_valid=True,risk_calendar=[])
        agents=types.SimpleNamespace(NEWS=news,INTEL={},LAST={"source":"spot","provider":"oanda","c1":rows()},market_status=lambda:(True,"open"),get_settings=lambda s:{"max_per_day":10},hedge=lambda *a:None)
        async def notify(*args):
            self.ledger_events.append("notify")
            if self.fail_notify: raise RuntimeError("mock outage")
        self.env=extracted("server.py",{"process","daily_loss_block","validate_signal","quant_review"},dict(
            SD=SD,SIGNAL_MODE="paper",agents=agents,BROKER=types.SimpleNamespace(history=native_history()),sys=sys,__name__=__name__,math=math,dt=dt,json=json,
            _time=types.SimpleNamespace(time=lambda:STAMP),shared_quote=lambda **kwargs:self.quote,ZONE_PCT=.25,
            LEDGER_RESET_AT=None,PIP=.1,MAX_SL_PIPS=80,GROUP_SKIP={"SKIP"},db=lambda:self.con,
            now=lambda:dt.datetime.fromtimestamp(STAMP,dt.timezone.utc).isoformat(),
            mark=lambda *a,**k:None,record_transfer=lambda *a,**k:None,record_city_event=lambda *a,**k:self.ledger_events.append("city"),notify=notify))
        self.p=patch.object(SD,"record",side_effect=lambda *a,**k:self.rejected.append((a,k)))
        self.p.start(); self.addCleanup(self.p.stop)
        self.addCleanup(self.con.close)
        self.addCleanup(patch.stopall)
        patch.dict(os.environ,{"HAZWAY_STRATEGY_DIRECT":"1"}).start()
    async def call(self,s=None,token=SD.TOKEN,quant=None):
        s=candidate() if s is None else s
        return await self.env["process"](s,json.dumps(s),quant=quant,_direct_token=token)
    def count(self): return self.con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
    async def test_actual_normalized_direct_publication_export_receipt(self):
        from scanner.plan_export import preview
        from signal_tracking import VERSION
        sig=candidate();sig["strategy_direct"]["version"]=SD.VERSION
        self.assertTrue(await self.call(sig))
        self.con.execute("ALTER TABLE signals ADD COLUMN tracking_version TEXT")
        self.con.execute("ALTER TABLE signals ADD COLUMN be80_bar REAL")
        # Synthetic current tracking receipt, not a simulated broker fill.
        self.con.execute("UPDATE signals SET tracking_version=?",(VERSION,))
        status,p=preview(self.con,"signal",1,now=STAMP+60,be80_enabled=False,paper_mode=True)
        self.assertEqual(status,200)
        row=self.con.execute("SELECT entry,sl,tp1,tp2 FROM signals").fetchone()
        self.assertEqual(float(p["entry"]),row["entry"])
        self.assertEqual(float(p["initial_stop"]),row["sl"])
        self.assertEqual([float(x["target"]) for x in p["legs"]],[row["tp1"],row["tp2"]])
        self.assertFalse(p["activation"])

    async def test_low_quant(self):
        self.assertTrue(await self.call(quant=(3,{}))); self.assertEqual(self.count(),1)
        row=self.con.execute('SELECT risk_pips,sl,tp1,tp2 FROM signals').fetchone()
        self.assertEqual(tuple(row),(60,1994,2012,2018))
    async def test_standard_and_as_tested_metadata_are_distinct(self):
        self.assertTrue(await self.call())
        raw=json.loads(self.con.execute("SELECT raw FROM signals").fetchone()[0])
        self.assertEqual(raw["strategy_direct"]["policy_path"],"standard_structural")
        self.assertEqual(raw["strategy_direct"]["risk_checks"]["market_structure"],"clear")
        self.con.execute("DELETE FROM signals")
        self.con.execute("DELETE FROM strategy_direct_cases")
        s=candidate()
        s.update(strat="Hazway SDP 5m (swing 7)",setup="Hazway SDP 5m (swing 7)",sl=1994,tp1=2012,tp2=2018,risk_pips=60)
        from scanner import gold_guard as G
        # Exercise the actual independent M15/quote guard, not a mocked bypass.
        m15=[(STAMP-960-(39-i)*900,2000,2002,1999,2000,100) for i in range(40)]
        m15[-8]=(m15[-8][0],2000,2002,1998,2000,100)
        m15[-1]=(m15[-1][0],1998.3,2000,1997.9,1999.7,100)
        m=types.SimpleNamespace(source="oanda",bars={15:m15},quote=dict(ts=STAMP,bid=1999.6,ask=1999.8,tradeable=True))
        self.env["SCANNER"]=types.SimpleNamespace(src=types.SimpleNamespace(markets={"XAUUSD":m}),gold_status={"session":G.opening(STAMP),"hold":None},scan_finished=STAMP)
        with patch.dict(os.environ,{"HAZWAY_FOCUS":"1"}):
            self.assertTrue(await self.call(s),[(a[2:],k) for a,k in self.rejected])
        row=self.con.execute("SELECT raw,review,risk_pips FROM signals").fetchone()
        raw=json.loads(row["raw"])
        self.assertEqual(raw["strategy_direct"]["policy_path"],"strategy_specific_as_tested")
        self.assertGreaterEqual(row["risk_pips"],60)
        self.assertLessEqual(row["risk_pips"],100)
        self.assertIn("independent Gold 60–100 pip guard",raw["strategy_direct"]["risk_checks"]["stop_cap"])
        self.assertIn("not applied",raw["strategy_direct"]["risk_checks"]["market_structure"])
        self.assertIn("generic structure gate not applied",row["review"])
        self.assertFalse(raw["strategy_direct"]["quality_policy"]["standard_structural_planner_applied"])

    async def test_as_tested_wider_stop_still_rejected_by_gold_cap(self):
        s=candidate()
        s.update(strat="Hazway SDP 5m (swing 7)",setup="Hazway SDP 5m (swing 7)",sl=1992,tp1=2016,tp2=2024,risk_pips=80)
        with patch.dict(os.environ,{"HAZWAY_FOCUS":"1"}):
            self.assertFalse(await self.call(s))
        self.assertEqual(self.count(),0)
        args,kw=self.rejected[-1]
        self.assertIn("outside 60-100",args[3])
        self.assertEqual(args[1]["strategy_direct"]["risk_checks"]["gold_guard"],"held")
        self.assertEqual(args[1]["strategy_direct"]["risk_checks"]["stop_cap"],"pending independent Gold guard")

    async def test_council_skip(self):
        s=candidate(); s.update(council={"verdict":"SKIP"},strong_review={"approved":False})
        self.assertTrue(await self.call(s)); self.assertEqual(self.count(),1)
    async def test_missing_mandatory(self):
        s=candidate(); s["strategy_direct"]["verified"]=False
        self.assertFalse(await self.call(s)); self.assertEqual(self.count(),0)
    async def test_stale(self):
        self.quote["timestamp"]=T-30
        self.assertFalse(await self.call()); self.assertEqual(self.count(),0)
    async def test_news(self):
        self.env["agents"].NEWS["risk_calendar"]=[{"country":"USD","impact":"High","time":dt.datetime.fromtimestamp(STAMP,dt.timezone.utc).isoformat()}]
        self.assertFalse(await self.call()); self.assertEqual(self.count(),0)
    async def test_geometry(self):
        s=candidate(); s["sl"]=2001
        self.assertFalse(await self.call(s)); self.assertEqual(self.count(),0)
    async def test_excessive_stop(self):
        s=candidate(); s.update(sl=1989.9,tp1=2020.2,tp2=2030.3,risk_pips=101)
        self.assertFalse(await self.call(s)); self.assertEqual(self.count(),0)
    async def test_exact_80_pip_stop(self):
        s=candidate(); s.update(sl=1992,tp1=2016,tp2=2024,risk_pips=80)
        self.assertTrue(await self.call(s)); self.assertEqual(self.count(),1)
        row=self.con.execute("SELECT risk_pips,sl,tp1,tp2 FROM signals").fetchone()
        self.assertEqual(tuple(row),(80,1992,2016,2024))
    async def test_exact_100_pip_stop(self):
        s=candidate(); s.update(sl=1990,tp1=2020,tp2=2030,risk_pips=100)
        self.assertTrue(await self.call(s)); self.assertEqual(self.count(),1)
        row=self.con.execute("SELECT risk_pips,sl,tp1,tp2 FROM signals").fetchone()
        self.assertEqual(tuple(row),(100,1990,2020,2030))
    async def test_liquidity_stop_is_widened_before_publication(self):
        c=self.env["agents"].LAST["c1"]
        c[35]["low"]=1993.5
        c[85]["low"]=1998.0
        self.assertTrue(await self.call())
        row=self.con.execute("SELECT risk_pips,sl,raw FROM signals").fetchone()
        self.assertAlmostEqual(row["sl"],1992.5)
        self.assertAlmostEqual(row["risk_pips"],75)
        q=json.loads(row["raw"])["quality_policy"]
        self.assertGreaterEqual(q["actual_clearance_pips"],10)
        self.assertTrue(q["nearby_liquidity_protected"])
    async def test_unsafe_buffer_rejected_before_publication(self):
        c=self.env["agents"].LAST["c1"]
        c[35]["low"]=1990.8
        c[85]["low"]=1998
        s=candidate(); s.update(sl=1991,tp1=2018,tp2=2027,risk_pips=90)
        self.assertFalse(await self.call(s))
        self.assertEqual(self.count(),0)
        self.assertEqual(self.ledger_events,[])
    async def test_market_structure_missing_is_held_before_notification(self):
        self.env["BROKER"].history={}
        self.assertFalse(await self.call())
        self.assertEqual(self.count(),0)
        self.assertNotIn("notify",self.ledger_events)
        self.assertEqual(self.rejected[-1][0][2],"rejected")
        self.assertIn("market structure",self.rejected[-1][0][3])
    async def test_opposing_confirmation_held_before_notification(self):
        c=self.env["agents"].LAST["c1"]
        for x in c[-5:]:
            x.update(open=2000.1,high=2000.2,low=1999.8,close=1999.9)
        self.assertFalse(await self.call())
        self.assertEqual(self.count(),0)
        self.assertNotIn("notify",self.ledger_events)
    async def test_expired(self):
        s=candidate(); s["time"]-=300
        self.assertFalse(await self.call(s)); self.assertEqual(self.count(),0)
    async def test_chased(self):
        self.quote["price"]=2002
        self.assertFalse(await self.call()); self.assertEqual(self.count(),0)
    async def test_duplicate(self):
        self.assertTrue(await self.call()); self.assertFalse(await self.call()); self.assertEqual(self.count(),1)
    async def test_external_forged_proof(self):
        self.assertFalse(await self.call(token=None)); self.assertEqual(self.count(),0)
    async def test_live_mode(self):
        self.env["SIGNAL_MODE"]="live"
        self.assertFalse(await self.call()); self.assertEqual(self.count(),0)
        s=candidate(); s.update(council={"verdict":"TAKE"},strong_review={"approved":True})
        self.assertTrue(await self.call(s,token=None,quant=(9,{})))
    async def test_notification_failure(self):
        self.fail_notify=True
        self.assertTrue(await self.call()); self.assertEqual(self.count(),1)
    async def test_independent_risk(self):
        self.env["agents"].hedge=lambda *a:"3 stops in a row"
        self.assertFalse(await self.call()); self.assertEqual(self.count(),0)
    async def test_market_closed(self):
        self.env["agents"].market_status=lambda:(False,"closed")
        self.assertFalse(await self.call()); self.assertEqual(self.count(),0)

class PrivateSpread(unittest.TestCase):
    def test_spread_available_only_to_internal_stop_planner(self):
        quote=dict(price=2000,bid=1999.6,ask=2000.4,timestamp=STAMP,received_at=STAMP)
        shared=extracted("server.py",{"shared_quote"},dict(
            agents=types.SimpleNamespace(LAST={"source":"spot","provider":"oanda"},market_status=lambda:(True,"open")),
            FEED=types.SimpleNamespace(order=["oanda"],quote=lambda *a:quote),
            _time=types.SimpleNamespace(time=lambda:STAMP)))["shared_quote"]
        self.assertNotIn("bid",shared())
        self.assertNotIn("ask",shared())
        self.assertEqual(shared(include_spread=True)["bid"],1999.6)
        self.assertEqual(shared(include_spread=True)["ask"],2000.4)

class Provenance(unittest.TestCase):
    def test_actual_donchian_prefix(self):
        import strategies as SG
        minutes=[]
        for i in range(50):
            t=T-(50-i)*300
            close=2003 if i==49 else 2000
            for j in range(5):
                minutes.append(dict(time=t+j*60,open=2000,high=2004 if i==49 else 2002,low=1998,close=close))
        name="Donchian breakout 5m (20)"
        found=SG.signals(name,SP.complete_fives(minutes),"market",minutes)
        s={**found[-1],"strat":name,"tf":"5"}
        armed={SG.session_of(s["time"]):[name]}
        proof=SD.verify(s,SG.LINEUP,armed,{}, {},minutes,STAMP,SG.signals,SG.session_of)
        self.assertTrue(proof["verified"],proof)
        forged={**s,"entry":s["entry"]+.1}
        self.assertFalse(SD.verify(forged,SG.LINEUP,armed,{}, {},minutes,STAMP,SG.signals,SG.session_of)["verified"])
    def test_council_after_publication(self):
        tree=ast.parse((ROOT/"agents.py").read_text())
        run=next(x for x in tree.body if isinstance(x,ast.AsyncFunctionDef) and x.name=="run")
        body=ast.unparse(run)
        self.assertLess(body.index("await S.publish_strategy_candidate"),body.index("await council_round"))
        self.assertIn("research_snapshot=snapshot",body)
    def test_capability_and_mode(self):
        with patch.dict(os.environ,{"HAZWAY_STRATEGY_DIRECT":"1"}):
            self.assertTrue(SD.authorized("paper",SD.TOKEN))
            self.assertFalse(SD.authorized("live",SD.TOKEN))
            self.assertFalse(SD.authorized("paper",object()))
        with patch.dict(os.environ,{"HAZWAY_STRATEGY_DIRECT":"0","HAZWAY_FOCUS":"0"}):
            self.assertFalse(SD.authorized("paper",SD.TOKEN))

if __name__=="__main__": unittest.main()
