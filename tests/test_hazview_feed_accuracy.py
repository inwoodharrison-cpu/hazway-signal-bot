"""Synthetic provider checks for authoritative bars and S5 sample semantics."""
import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
import quant_app as q

class HazViewFeedTests(unittest.TestCase):
    def setUp(self):
        self.app=FastAPI()
        q.install(self.app)
        self.client=TestClient(self.app)

    def test_provider_completion_in_csv_header_and_live(self):
        snapshot={"rows":{60:(100,102,99,101,10,True),120:(101,104,100,103,15,True),180:(103,105,102,104,3,False)},"source":"OANDA","at":195}
        with patch.object(q,"series",return_value=snapshot):
            reply=self.client.get("/quant/data/xau1.csv")
            self.assertEqual(reply.headers["X-Completed-Through"],"120")
            self.assertEqual(reply.headers["X-Price-Fetched-At"],"195")
            self.assertEqual(reply.text.splitlines()[0],"time,open,high,low,close,volume")
            live=self.client.get("/quant/live?sym=XAUUSD&res=1&since=180&overlap=1").json()
            self.assertEqual(live["fetched_at"],195)
            self.assertEqual([r[0] for r in live["rows"]],[120,180])
            self.assertEqual([r[6] for r in live["rows"]],[True,False])

    def test_s5_never_includes_forming_or_invalid_candle(self):
        q.TICKS.clear()
        rows=[{"time":100,"bid":{"c":"100"},"ask":{"c":"102"},"complete":True},
              {"time":105,"bid":{"c":"103"},"ask":{"c":"102"},"complete":True},
              {"time":110,"bid":{"c":"101"},"ask":{"c":"103"},"complete":False}]
        with patch.object(q.OD,"raw",return_value=rows):
            self.assertEqual(q.ticks("XAUUSD",now=112),[[100,100,102]])
        rows[-1]["complete"]=True
        with patch.object(q.OD,"raw",return_value=rows):
            self.assertEqual(q.ticks("XAUUSD",now=116),[[100,100,102],[110,101,103]])
        q.TICKS.clear()

    def test_fetch_failure_does_not_fake_success_timestamp(self):
        q.CACHE[("XAUUSD",5)]={"rows":{300:(100,101,99,100,10,True)},"source":"OANDA","at":600}
        with patch.object(q,"_load",side_effect=RuntimeError("offline")):
            snapshot=q._fetch(("XAUUSD",5),1000)
        self.assertEqual(snapshot["at"],600)
        self.assertGreater(snapshot["retry_after"],1000)
        q.CACHE.clear()

if __name__=="__main__":
    unittest.main()
