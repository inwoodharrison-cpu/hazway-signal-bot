"""STT response quality, accuracy-first fallback, and bounded chart context."""
import asyncio
import os
import unittest
from unittest import mock
import httpx
from scanner import ask

class VoiceUnderstanding(unittest.TestCase):
    def test_recogniser_quality_and_fallback(self):
        calls=[]
        replies=[
            httpx.Response(200,json={"text":"Clear the chart.","segments":[{"text":"Clear the chart.","avg_logprob":-.2,"no_speech_prob":.01,"compression_ratio":1.1}]}),
            httpx.Response(200,json={"text":"Clear the chart","segments":[{"text":"Clear the chart","avg_logprob":-1.2,"no_speech_prob":.2}]}),
            httpx.Response(200,json={"text":"Thank you","segments":[{"text":"Thank you","avg_logprob":-.8,"no_speech_prob":.94}]}),
            httpx.Response(429), httpx.Response(200,json={"text":"Remove my indicator","segments":[{"text":"Remove my indicator","avg_logprob":-.3}]}),
            httpx.Response(200,json={"text":"Add RSI","segments":[{"text":"Add RSI","avg_logprob":-.3}]}),
        ]
        def request(req):
            calls.append(req.content)
            return replies.pop(0)
        real=httpx.AsyncClient
        with mock.patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),mock.patch.object(ask.httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(request))):
            a=ask.Asker(None)
            hear=lambda:asyncio.run(a.hear(b"x"*900,"audio/wav"))
            self.assertEqual(hear(),{"ok":True,"text":"Clear the chart."})
            self.assertIn(b'whisper-large-v3\r\n',calls[0])
            self.assertIn(b'verbose_json',calls[0])
            self.assertEqual(hear()["discarded"],"unclear")
            self.assertEqual(hear(),{"ok":True,"text":"","discarded":"silence"})
            self.assertEqual(hear()["text"],"Remove my indicator")
            self.assertIn(b'whisper-large-v3-turbo',calls[-1])
            self.assertEqual(hear()["text"],"Add RSI")
            self.assertIn(b'whisper-large-v3-turbo',calls[-1])
            self.assertFalse(replies)

    def test_chart_context_and_completeness(self):
        a=ask.Asker(None); sent=[]
        async def model(client,msgs,tools):
            sent.append(msgs)
            return {"content":"remove my indicator\nclear chart\nadd rsi\nswitch to 5 minute\ndraw fib\nmark liquidity"}
        a._call=model
        real=httpx.AsyncClient
        with mock.patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),mock.patch.object(ask.httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(lambda req:httpx.Response(500)))):
            got=asyncio.run(a.chart("take that study off and start over",{"market":"XAUUSD","timeframe":15,"indicators":["Hazway SDP"],"previous":"add sdp","account_number":"secret","balance":"secret"}))
        self.assertEqual(len(got["commands"]),6)
        self.assertIn("Hazway SDP",sent[0][1]["content"])
        self.assertIn("previous_chart_request",sent[0][1]["content"])
        self.assertNotIn("secret",sent[0][1]["content"])

    def test_voice_conversation_uses_current_chart_and_previous_turn(self):
        from types import SimpleNamespace
        a=ask.Asker(SimpleNamespace(state=True,view=lambda _:{})); sent=[]
        async def model(client,msgs,tools):
            sent.extend(msgs)
            return {"content":"The displayed close was 2701.25."}
        a._call=model
        real=httpx.AsyncClient
        with mock.patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),mock.patch.object(ask,"facts",return_value={}),mock.patch.object(ask.httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(lambda req:httpx.Response(500)))):
            got=asyncio.run(a.ask("what was it again?",[{"role":"user","text":"what is the latest displayed close?"},{"role":"assistant","text":"2701.25"}],chart={"market":"XAUUSD","timeframe":5,"bars":[[1798421400,2700,2702,2698,2701.25]],"balance":12345},voice=True))
        self.assertTrue(got["ok"])
        self.assertEqual(got["check"],[])
        self.assertIn("displayed_chart",sent[0]["content"])
        self.assertIn("flowing voice conversation",sent[0]["content"])
        self.assertNotIn("balance",sent[0]["content"])
        self.assertEqual(sent[-2]["content"],"2701.25")


if __name__=="__main__":unittest.main()
