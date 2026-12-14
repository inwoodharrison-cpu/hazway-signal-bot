import unittest
from entry_timing import entry_gate, closed_minutes, confirmation_time

def bar(t, close=100, high=None, low=None):
    return dict(time=t,open=close,close=close,high=close if high is None else high,low=close if low is None else low)

class TimingTests(unittest.TestCase):
    def setUp(self):
        self.sig=dict(time=0,tf="5",side="BUY",entry=100,sl=96,tp1=108)
    def check(self, rows, now=365, sig=None):
        return entry_gate(sig or self.sig, rows, now)
    def test_fresh(self): self.assertIsNone(self.check([bar(240),bar(300,99.5)])[0])
    def test_unclosed(self): self.assertEqual(self.check([bar(240)],299)[0],"confirmation candle still forming")
    def test_expired(self): self.assertEqual(self.check([bar(420)],451)[0],"signal expired")
    def test_chase(self): self.assertEqual(self.check([bar(300,100.1)])[0],"price outside original entry zone")
    def test_falling_knife(self): self.assertEqual(self.check([bar(300,98.9)])[0],"price outside original entry zone")
    def test_hit_stop(self): self.assertEqual(self.check([bar(300,99.5,100,95)])[0],"stop or TP1 already touched")
    def test_hit_target(self): self.assertEqual(self.check([bar(300,99.5,108,99)])[0],"stop or TP1 already touched")
    def test_missing_minute(self): self.assertEqual(self.check([bar(360)],420)[0],"missing post-confirmation minutes")
    def test_sell(self):
        s=dict(self.sig,side="SELL",sl=104,tp1=92)
        self.assertIsNone(self.check([bar(300,100.5)],sig=s)[0])
        self.assertEqual(self.check([bar(300,99.9)],sig=s)[0],"price outside original entry zone")
    def test_timeframe(self): self.assertEqual(confirmation_time(dict(time=600,tf="15")),900)
    def test_minute_confirmation(self): self.assertEqual(confirmation_time(dict(time=60,tf="1")),120)
    def test_duplicate_and_forming(self): self.assertEqual(len(closed_minutes([bar(0),bar(0),bar(60)],70)),1)
    def test_stale_feed(self): self.assertEqual(self.check([bar(240)],430)[0],"stale price feed")

if __name__ == "__main__": unittest.main()
