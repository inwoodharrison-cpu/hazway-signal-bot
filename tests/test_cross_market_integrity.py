"""Run cross-market completeness regressions in the standard unittest CI."""
import asyncio
import math
import unittest
from unittest.mock import patch
import cross_markets as CM

def bars(t=0,n=5,drop=()):
    return {k:{t+300*i:(100+i,10+i) for i in range(n) if i not in drop} for k in CM.SYMBOLS}
def candles(t=0,n=5):
    return [{"time":t+300*i,"open":1.,"high":2.,"low":.5,"close":1.5} for i in range(n)]

class CrossMarketIntegrity(unittest.TestCase):
    def test_closed_only(self):
        import oanda_data as OD
        calls=[]
        def fetch(pair,tf,start,end,price):
            calls.append((tf,end,price))
            return [{"time":t,"close":100+i,"volume":v,"complete":c} for i,(t,v,c) in enumerate(
                [(600,0,True),(900,5,True),(1200,8,False),(1500,9,True),(1800,10,True)])]
        with patch.object(OD,"candles",fetch):
            out=CM.fetch(1806)
        self.assertEqual(set(out["vol"]),{900,1500})
        self.assertEqual(set(out["xag"]),{600,900,1500})
        self.assertTrue(all(x==(5,1806,"B") for x in calls))
    def test_missing_volume_not_copied(self):
        out=CM.enrich(candles(),bars(drop=(2,)))
        self.assertTrue(math.isnan(out[2]["vol"]))
        self.assertEqual(out[2]["xag"],101)
        self.assertEqual(out[3]["vol"],13)
    def test_settled_boundary(self):
        called=[]
        def fetch(t):
            called.append(t)
            return bars()
        with patch.object(CM,"STATE",{"at":0.,"ok":False,"err":None,"bars":{},"attempt":0.}):
            for t in (1450,1490,1500,1505,1506,1510,1790,1806,1820,2106):
                self.assertTrue(CM.refresh(t,fetcher=fetch))
        self.assertEqual(called,[1450,1506,1806,2106])
    def test_timeout_preserves_unknown_columns(self):
        import agents
        async def noop(): pass
        async def timeout(coro, timeout):
            coro.close()
            raise asyncio.TimeoutError
        data=candles()
        with patch.object(agents,"_refresh_intermarket",noop),patch.object(asyncio,"wait_for",timeout):
            out=asyncio.run(agents._with_cross_markets(data))
        self.assertTrue(all(all(math.isnan(r[k]) for k in CM.SYMBOLS) for r in out))
        self.assertNotIn("vol",data[0])
