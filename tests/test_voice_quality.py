import asyncio
import gzip
import os
from pathlib import Path
import unittest
from unittest.mock import patch
import httpx
from scanner import ask, voice_recognise as V, voice_probe


def candidate(text,score,model=V.PRIMARY,quality="clear",no=.05):
    return {"text":text,"score":score,"model":model,"quality":quality,"no_speech":no}

class Quality(unittest.TestCase):
    def test_poorly_scored_chart_phrase_is_passed_on_not_dropped(self):
        low=candidate("Can you add supply zones to the chart",-1.1,quality="unclear",no=.3)
        out=V.select(low,candidate("garbled",-1.4,V.SECONDARY,quality="unclear",no=.3))
        self.assertEqual(out["text"],"Can you add supply zones to the chart")
        self.assertEqual(out["agreement"],"low_confidence")
        # silence and non-chart mumbling are still dropped
        self.assertEqual(V.select(candidate("",-5,quality="silence",no=1),candidate("",-5,V.SECONDARY,quality="silence",no=1))["discarded"],"silence")
        self.assertEqual(V.select(candidate("mumble mumble",-1.1,quality="unclear",no=.3),candidate("garbled",-1.4,V.SECONDARY,quality="unclear",no=.3))["discarded"],"unclear")
    def test_recovery_uses_actual_second_decode_only(self):
        p=candidate("See you in trial.",-.48)
        s=candidate("Clear the chart.",-.17,V.SECONDARY)
        self.assertEqual(V.select(p,s)["text"],"Clear the chart.")
        # If both actual models hear a different phrase, do NOT fabricate a clear.
        self.assertEqual(V.select(p,candidate("See you in trial.",-.2,V.SECONDARY))["text"],"See you in trial.")
        self.assertEqual(V.select(candidate("Clear the chart",-.2),candidate("Don't clear the chart",-.2,V.SECONDARY))["discarded"],"unclear")
        self.assertEqual(V.select(candidate("Mark 2350",-.2),candidate("Mark 2360",-.1,V.SECONDARY))["discarded"],"unclear")
        self.assertEqual(V.select(candidate("Show long position",-.2),candidate("Show short position",-.2,V.SECONDARY))["discarded"],"unclear")
        self.assertEqual(V.select(candidate("five minute chart",-.2),candidate("5 minute chart",-.2,V.SECONDARY))["agreement"],"agreed")
        self.assertEqual(V.select(candidate("garbled noise", -1.3,quality="unclear"),candidate("Remove my indicator",-.3,V.SECONDARY))["agreement"],"recovered")

    def test_opposites_are_not_silently_overwritten(self):
        for a,b in [("mark the bullish order block","mark the bearish order block"),
                    ("draw a line above the high","draw a line below the high"),
                    ("zoom in","zoom out"),
                    ("show the supply zone","show the demand zone")]:
            with self.subTest(a=a):
                self.assertEqual(V.select(candidate(a,-.2),candidate(b,-.15,V.SECONDARY))["discarded"],"unclear")

    def test_independent_provider_decodes_same_real_pcm(self):
        root=Path(__file__).resolve().parent/"fixtures"/"voice"
        with gzip.open(root/"clear.wav.gz","rb") as f:sound=f.read()
        calls=[]
        def provider(req):
            calls.append(req.content)
            is_turbo=b"whisper-large-v3-turbo" in req.content
            phrase="Clear the chart and remove my indicator" if is_turbo else "See you in trial"
            return httpx.Response(200,json={"text":phrase,"segments":[{"text":phrase,"start":0,"end":2.7,"avg_logprob":-.2 if is_turbo else -.5,"no_speech_prob":.04,"compression_ratio":1.1}]})
        real=httpx.AsyncClient
        with patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),patch.object(V.httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(provider))):
            result=asyncio.run(ask.Asker(None).hear(sound,"audio/wav",quality_mode=True))
        self.assertEqual(result["text"],"Clear the chart and remove my indicator")
        self.assertEqual(len(calls),2)
        prim=next(c for c in calls if b"whisper-large-v3-turbo" not in c)
        sec=next(c for c in calls if b"whisper-large-v3-turbo" in c)
        self.assertIn(b'name="prompt"',prim);self.assertNotIn(b'name="prompt"',sec)
        self.assertTrue(all(sound in c for c in calls))

    def test_confident_chart_phrase_uses_one_request(self):
        root=Path(__file__).resolve().parent/"fixtures"/"voice"
        with gzip.open(root/"clear.wav.gz","rb") as f:sound=f.read()
        calls=[]
        def provider(req):
            calls.append(1)
            phrase="Add supply zones to the chart"
            return httpx.Response(200,json={"text":phrase,"segments":[{"text":phrase,"start":0,"end":2.7,"avg_logprob":-.15,"no_speech_prob":.03,"compression_ratio":1.1}]})
        real=httpx.AsyncClient
        with patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),patch.object(V.httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(provider))):
            result=asyncio.run(ask.Asker(None).hear(sound,"audio/wav",quality_mode=True))
        self.assertEqual(result["text"],"Add supply zones to the chart")
        self.assertEqual(len(calls),1)

    def test_both_models_rate_limited_says_how_long_to_wait(self):
        root=Path(__file__).resolve().parent/"fixtures"/"voice"
        with gzip.open(root/"clear.wav.gz","rb") as f:sound=f.read()
        real=httpx.AsyncClient
        with patch.dict(os.environ,{"GROQ_API_KEY":"x"*40}),patch.object(V.httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(lambda r:httpx.Response(429,headers={"retry-after":"7"})))):
            result=asyncio.run(ask.Asker(None).hear(sound,"audio/wav",quality_mode=True))
        self.assertEqual(result["why"],"full");self.assertTrue(5<=result["wait"]<=8,result)

    def test_probe_known_speech(self):
        self.assertEqual(voice_probe.wer("Clear the chart","clear the chart."),0)
        self.assertEqual(voice_probe.wer("Clear the chart","see you in trial"),round(4/3,3))
        self.assertTrue(all((voice_probe.ROOT/(name+".wav.gz")).is_file() for name in (*voice_probe.CASES,"captured")))

if __name__=="__main__":unittest.main()
