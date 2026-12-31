import unittest
from broker_feed import BrokerFeed
from data_reliability import merge_repair
def row(t="1970-01-01T00:01:00Z",close="100",complete=True):
    return {"time":t,"complete":complete,"mid":{"o":"100","h":"102","l":"98","c":close}}
class BrokerHistoryIntegrity(unittest.TestCase):
    def test_conflicting_payload_withheld_until_two_matching_clean_observations(self):
        b=BrokerFeed()
        self.assertTrue(b.ingest_history(1,{"candles":[row(),row(close="101")]},180))
        self.assertEqual(b.history[1],[])
        self.assertEqual(b.history_conflict_count,1)
        b.ingest_history(1,{"candles":[row(close="101")]},181)
        self.assertEqual(b.history[1],[])
        b.ingest_history(1,{"candles":[row(close="101")]},182)
        self.assertEqual(b.history[1][0]["close"],101)
    def test_confirmed_never_downgraded_by_partial_and_revision_requires_confirmation(self):
        b=BrokerFeed();b.ingest_history(1,{"candles":[row()]},180)
        b.ingest_history(1,{"candles":[row(close="101",complete=False)]},181)
        self.assertTrue(b.history[1][0]["complete"]);self.assertEqual(b.history[1][0]["close"],100)
        b.ingest_history(1,{"candles":[row(close="101")]},182)
        self.assertEqual(b.history[1],[])
        b.ingest_history(1,{"candles":[row(close="101")]},183)
        self.assertEqual(b.history[1][0]["close"],101)
    def test_future_close_and_fractional_start_are_not_confirmed(self):
        b=BrokerFeed()
        self.assertFalse(b.ingest_history(1,{"candles":[row("1970-01-01T00:01:00.500Z")]},180))
        self.assertTrue(b.ingest_history(1,{"candles":[row()]},90))
        self.assertFalse(b.history[1][0]["complete"])
    def test_repair_does_not_override_quarantine(self):
        b=BrokerFeed();b.ingest_history(1,{"candles":[row(),row(close="101")]},180)
        self.assertEqual(merge_repair(b,{"candles":[row(close="101")]},(60,120),180),0)
        self.assertEqual(b.history[1],[])
