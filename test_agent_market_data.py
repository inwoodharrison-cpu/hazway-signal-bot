import unittest
from agent_market_data import validated_snapshot,select_snapshot

NOW=60000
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
        self.assertIsNone(select_snapshot(b,primary,NOW))  # unlabeled cache is not OANDA evidence
        primary["provider"]="twelve_data";primary["quote"]["provider"]="twelve_data"
        self.assertIsNone(select_snapshot(b,primary,NOW))
        primary["provider"]="oanda";primary["quote"]["provider"]="oanda"
        s=select_snapshot(b,primary,NOW)
        self.assertEqual(s["source"],"OANDA practice")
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

    def test_scheduled_reopen_gap(self):
        from datetime import datetime, timezone
        now=int(datetime(2026,12,14,23,5,tzinfo=timezone.utc).timestamp())
        from agent_market_data import scheduled_closed
        candles=[dict(time=t,open=2500,high=2501,low=2499,close=2500)
                 for t in range(now-1200*60,now,60) if not scheduled_closed(t)]
        q=dict(quote(),timestamp=now)
        self.assertIsNotNone(validated_snapshot("x",q,candles,[],now))
        del candles[-2]
        self.assertIsNone(validated_snapshot("x",q,candles,[],now))

    def test_oanda_metal_reopen_window(self):
        from datetime import datetime, timezone
        from agent_market_data import scheduled_closed
        now=int(datetime(2026,12,14,23,12,tzinfo=timezone.utc).timestamp())
        candles=[dict(time=t,open=2500,high=2501,low=2499,close=2500)
                 for t in range(now-1200*60,now,60) if not scheduled_closed(t,"OANDA practice")]
        q=dict(quote(),timestamp=now)
        self.assertIsNotNone(validated_snapshot("OANDA practice",q,candles,[],now))
        self.assertIsNone(validated_snapshot("Dukascopy",q,candles,[],now))
        del candles[-2]
        self.assertIsNone(validated_snapshot("OANDA practice",q,candles,[],now))
