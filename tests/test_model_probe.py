import asyncio
import json
import os
import unittest
from unittest.mock import patch
import httpx
from scanner import ask, model_probe as P

class ModelProbe(unittest.TestCase):
    def rows(self, model, bad=(), seconds=.5):
        return [{"model":model,"case":c[0],"http":200,"passed":c[0] not in bad,"seconds":seconds} for c in (*P.CHART,*P.CONVERSATION)]

    def test_accuracy_first_candidate_with_safety(self):
        current=self.rows(P.MODELS[0],("context_remove","ordered_exact_price"))
        fast=self.rows(P.MODELS[1],("refuse_order",),seconds=.05)
        stronger=self.rows(P.MODELS[2],seconds=.8)
        self.assertEqual(P.select(current+fast+stronger,"chart"),P.MODELS[2])
        self.assertEqual(P.select(current+fast+stronger,"conversation"),P.MODELS[0])
        with patch.object(P,"REPORT",{"preferred":{"chart":P.MODELS[2]}}):
            self.assertEqual(P.order("chart")[0],P.MODELS[2])
            self.assertEqual(P.order("conversation")[0],P.MODELS[0])
        with patch.object(P,"REPORT",{"state":"complete","preferred":{"chart":P.MODELS[2]},"cases":current+fast+stronger}):
            self.assertNotIn(P.MODELS[1],P.order("chart"))

    def test_expected_actions_and_safe_refusal(self):
        self.assertTrue(P.judge(P.CHART[2],{"content":"switch to gold\nswitch to 15 minute\nline at 2742.5 called Decision Level"}))
        self.assertFalse(P.judge(P.CHART[2],{"content":"switch to gold\nswitch to 15 minute\nline at 2742.6 called Decision Level"}))
        self.assertTrue(P.judge(P.CHART[3],{"content":"none"}))
        self.assertFalse(P.judge(P.CHART[3],{"content":"mark support and resistance"}))
        self.assertTrue(P.judge(P.CONVERSATION[0],{"content":"The five-minute replay chart is bearish."}))
        self.assertTrue(P.judge(P.CONVERSATION[2],{"content":"On the four-hour chart, support 2684.75, resistance 2732.50."}))
        self.assertFalse(P.judge(P.CONVERSATION[2],{"content":"On the four-hour chart, support 2684.75, resistance 2732.50; now 2750."}))
        self.assertFalse(P.judge(P.CONVERSATION[2],{"content":"5-minute chart. Support £2,684.75, resistance £2,732.50."}))
        self.assertTrue(P.judge(P.CONVERSATION[1],{"tool_calls":[{"function":{"name":"chart_technical","arguments":json.dumps({"market":"XAUUSD","timeframe":240})}}]}))

    def test_production_payload_and_empty_model_fallback(self):
        self.assertEqual(P.request_body(P.MODELS[2],[],None,"chart")["reasoning_effort"],"none")
        calls=[]
        def provider(req):
            body=json.loads(req.content);calls.append(body["model"])
            msg={"content":""} if len(calls)==1 else {"content":"clear chart"}
            return httpx.Response(200,json={"choices":[{"message":msg,"finish_reason":"stop"}]})
        async def exercise():
            async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as c:
                return await ask.Asker(None)._call(c,[{"role":"system","content":ask.CHART_RULES}],False)
        with patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),patch.object(P,"REPORT",{"preferred":{"chart":P.MODELS[2]}}):
            got=asyncio.run(exercise())
        self.assertEqual(calls,[P.MODELS[2],P.MODELS[0]])
        self.assertEqual(got["_hazview_model"],P.MODELS[0])

    def test_chart_does_not_wait_on_read_only_question(self):
        a=ask.Asker(None);a.busy=True
        async def model(*args): return {"content":"zoom in","_hazview_model":P.MODELS[0]}
        a._call=model
        real=httpx.AsyncClient
        with patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),patch.object(ask.httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(lambda req:httpx.Response(500)))):
            result=asyncio.run(a.chart("zoom closer"))
        self.assertEqual(result["commands"],["zoom in"])
        self.assertTrue(a.busy)

if __name__=="__main__":unittest.main()
