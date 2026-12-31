"""Role boundary for read-only Jarvis: provider/context/action never leak prices."""
import asyncio
import json
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch, AsyncMock
from scanner import jarvis_brain as J


class JarvisPrivacy(unittest.TestCase):
    def setUp(self):
        end=int(time.time())//3600*3600
        bars=[[end-(72-i)*3600,3137.125+i,3138.125+i,3136.125+i,3137.125+i] for i in range(72)]
        self.market=NS(sym="XAUUSD",source="oanda",quote={"bid":3137.125,"ask":3137.475,"mid":3137.3},bars={60:bars})
        self.sc=NS(src=NS(markets={"XAUUSD":self.market}),S=NS(agents=NS(NEWS={}),shared_quote=lambda **_: {"provider":"oanda","status":"STREAMING","streaming":True,"price":3137.3,"bid":3137.125,"ask":3137.475,"timestamp":time.time()}),
                   crew=lambda:{"head":{"s":"ok"}},desk_health=lambda:[])
        def view(private,role):
            out={"ready":True,"rules":{"risk_pct":1},"paper_open":[],"today_r":.5,
                 "risk":{"open":0,"note":"paper"}, "paper":{"balance":10000}}
            if private:
                out["mt5"]={"currency":"GBP","balance":91827.55,"equity":91908.22,"day_start":91827.55,"live":True}
                out["risk"]["mt5"]={"equity":91908.22}
                out["paper_open"]=[{"side":"BUY","px":[3137.125,3130.125]}]
            return out
        self.sc.view=view
        self.desk=NS()
        def desk(server,news,private):
            self.assertIs(server,self.sc.S)
            self.desk.private=private
            return {"risk":{"state":"calm","today_r":.5},
                    "trades":[{"side":"BUY","status":"OPEN","entry":3137.125,"sl":3130.125,"tp1":3150.125}],
                    "decisions":[{"strategy":"Test","side":"BUY","entry":3137.125,"reasons":["private price 3137.125"]}]}
        patches=[
            patch("mainframe.desk",side_effect=desk),
            patch("city_trade_events.snapshot",return_value=[{"kind":"trade_called","entry":3137.125,"sl":3130.125,"tp1":3150.125,"detail":{"price":3137.125},"side":"BUY","symbol":"XAUUSD"}]),
            patch.object(J,"repo_index",return_value={"summary":"test","files":[]}),
            patch.object(J,"lookup_news",new=AsyncMock(return_value=[])),
        ]
        for p in patches:p.start();self.addCleanup(p.stop)

    def test_quant_readiness_uses_same_deterministic_tool(self):
        with patch("scanner.ask_knowledge.local_quant_readiness_answer",return_value="Not cleared for real money.") as answer, patch.object(J,"_llm",new=AsyncMock()) as llm:
            r=asyncio.run(J.ask(self.sc,"owner","Are we ready for live trading?"))
            self.assertEqual(r,{"answer":"Not cleared for real money.","action":None})
            answer.assert_called_once_with(self.sc)
            llm.assert_not_awaited()

    def test_context_role_and_provider(self):
        async def llm(q,ctx,past,headlines):
            self.assertEqual(ctx["quotes"],[])
            self.assertIsNone(ctx["chart"])
            self.assertIsNone(ctx["mt5"])
            self.assertNotIn("mt5",ctx["risk"])
            self.assertFalse(self.desk.private)
            serial=json.dumps(ctx)
            for price in ("3137.125","3137.475","3130.125","3150.125","91827.55","91908.22"):
                self.assertNotIn(price,serial)
            return {"answer":"Public strategy information","action":None}
        for role in ("public","collab"):
            with patch.object(J,"_llm",side_effect=llm) as call:
                r=asyncio.run(J.ask(self.sc,role,"explain this system",active_symbol="XAUUSD",active_timeframe=60))
                self.assertIn("Public strategy",r["answer"])
                self.assertEqual(call.call_count,1)

    def test_direct_quote_chart_draw_and_account_are_protected(self):
        for role in ("public","collab"):
            with patch.object(J,"_llm",new=AsyncMock(return_value={"answer":"should not run"})) as llm:
                for q in ("what is the gold price", "is gold bullish or bearish", "draw support and resistance", "what is my equity"):
                    got=asyncio.run(J.ask(self.sc,role,q,active_symbol="XAUUSD",active_timeframe=60))
                    self.assertIn("Sign in",got["answer"],q)
                    self.assertFalse((got.get("action") or {}).get("levels"))
                self.assertEqual(llm.await_count,0)

    def test_owner_preserves_private_chart_and_account(self):
        ctx=J.build_context(self.sc,"owner",active_symbol="XAUUSD",active_timeframe=60)
        self.assertTrue(self.desk.private)
        self.assertEqual(ctx["quotes"][0]["bid"],3137.125)
        self.assertEqual(ctx["mt5"]["balance"],91827.55)
        self.assertEqual(ctx["city"]["trades"][0]["entry"],3137.125)
        self.assertIsNotNone(ctx["chart"]["analysis"])
        with patch.object(J,"_llm",new=AsyncMock(return_value=None)):
            got=asyncio.run(J.ask(self.sc,"owner","what is gold price",active_symbol="XAUUSD",active_timeframe=60))
            self.assertIn("3137.3",got["answer"])
            drawn=asyncio.run(J.ask(self.sc,"owner","draw support and resistance",active_symbol="XAUUSD",active_timeframe=60))
            self.assertEqual(drawn["action"]["type"],"draw_levels")

if __name__=="__main__":unittest.main()
