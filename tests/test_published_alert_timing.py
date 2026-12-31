"""Delivery-only timing regression tests; no external notifications."""
import datetime as dt
import json
import unittest
import strong_policy as P
import paper_v2 as V

def row(sig, at, status="OPEN"):
    return dict(raw=json.dumps(sig),status=status,received=dt.datetime.fromtimestamp(at,dt.timezone.utc).isoformat())
def minute(at, low=3998, high=4001):
    return dict(time=at,open=4000,high=high,low=low,close=4000,complete=True)
def q(at, px=3999.5):
    return dict(status="STREAMING",streaming=True,timestamp=at,price=px)

class PublishedAlertTiming(unittest.TestCase):
    def setUp(self):
        self.sig=dict(side="BUY",tf="5",time=900,entry=4000,sl=3993,tp1=4014,tp2=4021)
        self.confirm=[minute(x) for x in range(900,1200,60)]
    def test_equal_target_explicit_single_is_delivery_only(self):
        sig={**self.sig,"tp2":4014,"paper_v2":{"exit":"single"}}
        self.assertEqual(P.timing_block(sig,self.confirm,1205,q(1205),.25),"invalid stop or target geometry")
        self.assertEqual(P.published_timing_block(row(sig,1201),self.confirm,1205,q(1205),.25),(None,5))
        self.assertEqual(P.published_timing_block(row({**sig,"paper_v2":{}},1201),self.confirm,1205,q(1205),.25)[0],"invalid stop or target geometry")
    def test_pending_uses_filled_minute_after_original_expires(self):
        sig={**self.sig,"strat":"London ORB 15m (retest)"}
        self.assertIsNone(V.apply(sig))
        sig["pending_fill_version"]=V.FILL_VERSION
        fill=1800
        current=fill+65
        actual=row(sig,fill+59)
        mins=[minute(fill,low=sig["entry"]-.5)]
        ok=P.published_timing_block(actual,mins,current,q(current,sig["entry"]-.1),.25)
        self.assertEqual(ok,(None,5))
        self.assertEqual(P.published_timing_block(actual,mins,fill+240,q(fill+240,sig["entry"]-.1),.25)[0],"confirmation unclosed or expired")
        self.assertEqual(P.published_timing_block(actual,[],current,q(current,sig["entry"]-.1),.25)[0],"confirmed spot history unavailable")
        self.assertEqual(P.published_timing_block(row(sig,fill+59,"SL"),mins,current,q(current,sig["entry"]-.1),.25)[0],"committed paper entry no longer open")
        self.assertEqual(P.published_timing_block(actual,[minute(fill,low=sig["sl"]-.1)],current,q(current,sig["entry"]-.1),.25)[0],"stop or TP1 already touched in fill minute")
        self.assertEqual(P.published_timing_block(actual,mins,current,q(current,sig["entry"]+1),.25)[0],"price outside original entry zone")
    def test_pending_requires_version_and_timestamp(self):
        sig={**self.sig,"strat":"London ORB 15m (retest)"}
        V.apply(sig)
        self.assertEqual(P.published_timing_block(row(sig,1859),[],1861,q(1861),.25)[0],"committed fill evidence unavailable")
        sig["pending_fill_version"]=V.FILL_VERSION
        self.assertEqual(P.published_timing_block(row(sig,1800),[],1861,q(1861),.25)[0],"invalid committed fill timestamp")

if __name__=="__main__":
    unittest.main()
