import unittest
from agent_market_data import validated_snapshot,select_snapshot

NOW=60060
def rows(px=2500):
    return [dict(time=t,open=px,high=px+.1,low=px-.1,close=px,complete=True)
            for t in range(NOW-1000*60,NOW,60)]
def quote(px=2500):
    return dict(price=px,timestamp=NOW,status="STREAMING",streaming=True)
class Broker:
    def __init__(self,fresh=True):
        self.fresh=fresh
        self.history={1:rows(2501)}
    def snapshot(self,now):
        return {"fresh":self.fresh,"quote":quote(2501)}

class AgentMarketDataTests(unittest.TestCase):
    def test_source_isolation_and_fallback(self):
        primary={"quote":quote(),"minutes":rows()}
        b=Broker()
        s=select_snapshot(b,primary,NOW)
        self.assertEqual(s["source"],"OANDA practice")
        self.assertEqual(s["minutes"][-1]["close"],2501)
        b.fresh=False
        s=select_snapshot(b,primary,NOW)
        self.assertEqual(s["source"],"Twelve Data")
        self.assertEqual(s["minutes"][-1]["close"],2500)
        self.assertIsNone(select_snapshot(b,None,NOW))

    def test_fail_closed_on_stale_gap_and_partial(self):
        self.assertIsNone(validated_snapshot("x",dict(quote(),timestamp=NOW-16),rows(),[],NOW))
        self.assertIsNone(validated_snapshot("x",quote(),rows()[:-3],[],NOW))
        missing=rows(); del missing[-10]
        self.assertIsNone(validated_snapshot("x",quote(),missing,[],NOW))
        b=Broker()
        b.history[1][-1]["complete"]=False
        b.history[1][-2]["complete"]=False
        self.assertIsNone(select_snapshot(b,None,NOW))
