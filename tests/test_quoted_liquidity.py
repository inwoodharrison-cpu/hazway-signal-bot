"""Quote liquidity is a display-only native provider sample, never trade/depth evidence."""
import datetime as dt
import os,time,unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from broker_feed import BrokerFeed,quote_liquidity_buckets,LIQUIDITY_MAX_SAMPLES
from broker_access import issue_session
import server as S

def event(t,q=100):
    return {"type":"PRICE","instrument":"XAU_USD","status":"tradeable",
            "time":dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat(),
            "bids":[{"price":"2700","liquidity":q},{"price":"2699.95","liquidity":200}],
            "asks":[{"price":"2700.10","liquidity":70}]}

class QuotedLiquidity(unittest.TestCase):
    def setUp(self):
        self.b=BrokerFeed();self.b.state="connected";self.b.environment="practice";self.now=int(time.time())-20

    def test_only_sample_valid_observed_buckets_and_bound(self):
        t=self.now
        self.assertTrue(self.b.ingest(event(t),t))
        self.assertTrue(self.b.ingest(event(t+1),t+1))
        self.assertTrue(self.b.ingest(event(t+1),t+2))
        self.assertEqual(self.b.liquidity_status(t+2)["sample_count"],1)
        self.assertTrue(self.b.ingest(event(t+9),t+9))
        s=self.b.liquidity_snapshot(t+9,after=t,expected_epoch=self.b.liquidity_epoch)
        self.assertEqual(s["samples"][0]["bids"],[[2700.,100.],[2699.95,200.]])
        self.assertEqual(s["samples"][0]["asks"],[[2700.1,70.]])
        self.assertTrue(self.b.ingest(event(t+10,None),t+10)) # price not invalidated
        self.assertEqual(self.b.liquidity_status(t+10)["state"],"unavailable")
        for i in range(1,LIQUIDITY_MAX_SAMPLES+10):
            stamp=t+10+i*5
            self.assertTrue(self.b.ingest(event(stamp),stamp))
        self.assertLessEqual(len(self.b.quoted_liquidity),LIQUIDITY_MAX_SAMPLES)
        self.assertEqual(self.b.liquidity_status(stamp+20)["state"],"unavailable")
        epoch=self.b.liquidity_epoch;self.b.reset_liquidity()
        self.assertNotEqual(epoch,self.b.liquidity_epoch)
        self.assertEqual(self.b.liquidity_status(stamp)["sample_count"],0)

    def test_malformed_sides_never_fabricate_depth(self):
        for q in (True,None,float("nan"),float("inf"),-2):
            self.assertIsNone(quote_liquidity_buckets(event(self.now,q)))
        e=event(self.now);e["bids"][1]["price"]=True;self.assertIsNone(quote_liquidity_buckets(e))
        e=event(self.now);e["bids"].reverse();self.assertIsNone(quote_liquidity_buckets(e))
        e=event(self.now);e["asks"][0]["price"]="2600";self.assertIsNone(quote_liquidity_buckets(e))
        e=event(self.now);e["asks"]=[];self.assertIsNone(quote_liquidity_buckets(e))

    def test_authorization_and_public_counts_only(self):
        t=int(time.time())-2;self.b.ingest(event(t),t)
        password="synthetic-owner-password-123456"
        owner=issue_session(password,time.time())
        client=TestClient(S.app)
        with patch.dict(os.environ,{"OANDA_CHART_ACCESS_PASSWORD":password,"OANDA_CHART_DISPLAY":"1"}),patch.object(S,"BROKER",self.b):
            for cookies in ({},{"hazway_broker_session":"invalid"},{"hazway_collab":"invalid"}):
                r=client.get("/api/chart-quoted-liquidity",cookies=cookies)
                self.assertEqual(r.status_code,403);self.assertEqual(r.headers["cache-control"],"private, no-store")
                self.assertNotIn("samples",r.json())
            r=client.get("/api/chart-quoted-liquidity",cookies={"hazway_broker_session":owner})
            self.assertEqual(r.status_code,200);self.assertEqual(r.headers["vary"],"Cookie")
            self.assertEqual(r.json()["samples"][0]["bids"][0],[2700.,100.])
            r=client.get("/api/chart-quoted-liquidity",params={"epoch":self.b.liquidity_epoch,"after":t},cookies={"hazway_broker_session":owner})
            self.assertEqual(r.json()["samples"],[])
            r=client.get("/api/chart-quoted-liquidity",params={"epoch":"old-epoch","after":t+99},cookies={"hazway_broker_session":owner})
            self.assertEqual(len(r.json()["samples"]),1)
            # The public status helper has exact count-only keys, no prices or private IDs.
            self.assertEqual(set(self.b.liquidity_status()),{"version","state","sample_count","sample_interval_s","history_window_s"})
            self.assertNotIn("quoted_liquidity",self.b.snapshot())
            with patch.dict(os.environ,{"OANDA_CHART_DISPLAY":"0"}):
                self.assertEqual(client.get("/api/chart-quoted-liquidity",cookies={"hazway_broker_session":owner}).status_code,403)
if __name__=="__main__":unittest.main()
