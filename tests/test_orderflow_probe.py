import asyncio
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from scanner import orderflow_probe as P

NOW=1800000000
MS=NOW*1000
def candle():
    t=MS-60000
    return [t,"2000","2003","1999","2002","8",t+59999,"0",2,"4"]
def event():
    return {"stream":"xauusdt@aggTrade","data":{"s":"XAUUSDT","e":"aggTrade","st":1,"a":1,"T":MS-100,"p":"2000","q":"5","m":True}}

class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_rest_ws_and_sanitized_result(self):
        r=await P.probe(AsyncMock(return_value=(200,[candle()])),AsyncMock(return_value=True),lambda:NOW)
        self.assertEqual((r["status"],r["rest"],r["websocket"]),("both_verified","fresh_completed_m1","fresh_xauusdt_aggregate"))
        self.assertFalse(r["collector_enabled"]);self.assertFalse(r["execution_enabled"])
        self.assertNotIn("2002",json.dumps(r));self.assertNotIn('"q"',json.dumps(r))

    async def test_restriction_never_attempts_other_access(self):
        for code in (403,451,418,429):
            ws=AsyncMock(return_value=True)
            r=await P.probe(AsyncMock(return_value=(code,None)),ws,lambda:NOW)
            ws.assert_not_awaited()
            self.assertEqual(r["websocket"],"skipped_after_rest_restriction")
            self.assertEqual(r["status"],"not_verified")

    async def test_failure_independent_and_no_exception_details(self):
        r=await P.probe(AsyncMock(side_effect=RuntimeError("private values")),AsyncMock(return_value=True),lambda:NOW)
        self.assertEqual(r["rest"],"connection_error"); self.assertEqual(r["websocket"],"fresh_xauusdt_aggregate")
        self.assertNotIn("private",json.dumps(r))
        r=await P.probe(AsyncMock(return_value=(200,[candle()])),AsyncMock(side_effect=asyncio.TimeoutError),lambda:NOW)
        self.assertEqual(r["websocket"],"timeout");self.assertEqual(r["rest"],"fresh_completed_m1")

    async def test_stale_and_malformed(self):
        k=candle();k[0]-=300000;k[6]-=300000
        r=await P.probe(AsyncMock(return_value=(200,[k])),AsyncMock(return_value=False),lambda:NOW)
        self.assertEqual(r["rest"],"invalid_or_stale")
        self.assertEqual(r["websocket"],"no_fresh_aggregate")

    async def test_event_schema(self):
        self.assertTrue(P._ws_valid(event(),MS))
        for field,value in [("e","trade"),("s","XAUUSD"),("st",2),("T",MS-20000),("q","NaN"),("m",1)]:
            e=event();e["data"][field]=value
            self.assertFalse(P._ws_valid(e,MS),field)

    async def test_durable_claim_and_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=lambda:sqlite3.connect(Path(tmp)/"test.db")
            with db() as c:c.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            fn=AsyncMock(return_value={"status":"both_verified","source":P.SOURCE})
            a,b={},{}
            await P.run_once(db,"",a,fn=fn)
            fn.assert_not_awaited();self.assertEqual(a["status"],"disabled")
            await asyncio.gather(P.run_once(db,"run-1",a,fn=fn),P.run_once(db,"run-1",b,fn=fn))
            fn.assert_awaited_once()
            await P.run_once(db,"run-1",b,fn=fn)
            fn.assert_awaited_once();self.assertEqual(b["status"],"both_verified")
            with db() as c:
                self.assertEqual(c.execute("select count(*) from settings").fetchone()[0],1)
                self.assertNotIn("run-1",c.execute("select k from settings").fetchone()[0])

    async def test_claimed_crash_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=lambda:sqlite3.connect(Path(tmp)/"test.db")
            with db() as c:c.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            fn=AsyncMock(side_effect=RuntimeError("failure"))
            a={}
            await P.run_once(db,"once",a,fn=fn)
            self.assertEqual(a["status"],"probe_or_storage_failed")
            await P.run_once(db,"once",a,fn=fn)
            fn.assert_awaited_once()
            self.assertEqual(a["status"],"already_attempted_result_unavailable")

if __name__=="__main__":unittest.main()
