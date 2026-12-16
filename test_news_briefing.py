import asyncio
import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
import news_briefing as n

class Fake:
    SIGNAL_MODE="paper"
    TG_TOKEN="configured"
    TG_GROUP="configured"
    def __init__(self,path):
        self.path=path
        self.agents=SimpleNamespace(NEWS={},INTEL={},EVIDENCE_STAMPS={})
        self.messages=[]
        self.transfers=[]
    def db(self): return sqlite3.connect(self.path)
    def record_transfer(self,*args): self.transfers.append(args)
    def mark(self,*args,**kwargs): pass
    async def tg_send(self,chat,text,**kw):
        kw["preflight"]()
        self.messages.append(text)
        return 123

class BriefingTests(unittest.TestCase):
    def test_time(self):
        self.assertEqual(dt.datetime.fromtimestamp(n.SEND_AT,n.UK).strftime("%Y-%m-%d %H:%M"),"2026-12-16 13:15")
        self.assertFalse(n.in_window(n.SEND_AT-1))
        self.assertTrue(n.in_window(n.SEND_AT))
        self.assertFalse(n.in_window(n.DEADLINE))
        self.assertFalse(n.in_window(n.RELEASE))
    def test_snapshot_and_scenarios(self):
        r=n.build({}, {}, {},n.SEND_AT)
        self.assertEqual(r["bias"],"CAUTIOUS BULLISH")
        for fragment in ("LOW CONVICTION","snapshot","0.0%","-0.1%","3 beats","Below both","Above both","PAPER RESEARCH ONLY","Fresh dollar/yield context unavailable"):
            self.assertIn(fragment,r["message"])
        self.assertLess(len(r["message"]),4096)
    def test_live_consensus_and_actual(self):
        e=dict(title="Retail Sales m/m",country="USD",time="2026-12-16T13:30:00+00:00",forecast="0.3%",previous="0.2%",actual="")
        news=dict(calendar_valid=True,calendar_source="Forex Factory",calendar_at="2026-12-16T13:10:00+00:00",upcoming=[e])
        r=n.build(news,{}, {},n.SEND_AT)
        self.assertEqual(r["forecast"]["headline"],("0.3%","0.2%","Forex Factory"))
        self.assertEqual(r["bias"],"NEUTRAL")
        e["actual"]="0.5%"
        self.assertIsNone(n.build(news,{}, {},n.SEND_AT))
    def test_macro_stale_and_conflict(self):
        intel={"macro":{"bias":"BEARISH","why":"USD < stronger"}}
        r=n.build({},intel,{"macro":{"at":n.SEND_AT-30}},n.SEND_AT)
        self.assertIn("CONFLICTING",r["bias"])
        self.assertIn("USD &lt; stronger",r["message"])
        r=n.build({},intel,{"macro":{"at":n.SEND_AT-999}},n.SEND_AT)
        self.assertEqual(r["bias"],"CAUTIOUS BULLISH")
    def test_delivery_dedup_and_no_trade(self):
        with tempfile.TemporaryDirectory() as p:
            S=Fake(os.path.join(p,"test.db"))
            self.assertEqual(asyncio.run(n.dispatch(S,lambda:n.SEND_AT-1)),"outside window")
            self.assertEqual(asyncio.run(n.dispatch(S,lambda:n.SEND_AT)),"telegram accepted")
            self.assertEqual(asyncio.run(n.dispatch(S,lambda:n.SEND_AT+5)),"already reserved")
            self.assertEqual(len(S.messages),1)
            self.assertEqual(len(S.transfers),4)
            with S.db() as con:
                self.assertEqual(con.execute("SELECT status,message_id FROM news_briefings").fetchone(),("telegram accepted",123))
                self.assertIsNone(con.execute("SELECT name FROM sqlite_master WHERE name='signals'").fetchone())
            S.SIGNAL_MODE="live"
            self.assertEqual(asyncio.run(n.dispatch(S,lambda:n.SEND_AT)),"outside window")
    def test_ambiguous_send_not_replayed(self):
        with tempfile.TemporaryDirectory() as p:
            S=Fake(os.path.join(p,"test.db"))
            async def bad(*a,**k): raise TimeoutError()
            S.tg_send=bad
            self.assertEqual(asyncio.run(n.dispatch(S,lambda:n.SEND_AT)),"failed or uncertain")
            self.assertEqual(asyncio.run(n.dispatch(S,lambda:n.SEND_AT+5)),"already reserved")

if __name__=="__main__": unittest.main()
