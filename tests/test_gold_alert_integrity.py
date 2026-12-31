import datetime as dt,sqlite3,tempfile,unittest
from types import SimpleNamespace
from unittest.mock import patch
from scanner import alerts as A, book as B, sources as SRC
NOW=int(dt.datetime(2026,12,31,14,0,tzinfo=dt.timezone.utc).timestamp())
def q(t=NOW):
    return {"bid":2500.,"ask":2500.3,"ts":t,"tradeable":True,"streaming":True,"received_at":t}

class GoldAlerts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=lambda:sqlite3.connect(self.tmp.name+"/db")
        B.init(self.db)
        with self.db() as con:con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
        self.m=SimpleNamespace(source="oanda",quote=q())
        self.sc=SimpleNamespace(S=SimpleNamespace(db=self.db,SIGNAL_MODE="paper"),gold_mode=True,bridge=None,src=SimpleNamespace(markets={"XAUUSD":self.m},status={"oanda":"live"}))
        self.w=A.Watch(self.sc,NOW)
    def tearDown(self):self.tmp.cleanup()
    def test_gold_fresh_no_kraken_requirement(self):
        self.assertEqual(self.w.check(NOW),[])
        now=NOW+660;self.m.quote=q(now)
        self.assertEqual(self.w.check(now),[])
        self.assertNotIn("prices",self.w.st)
    def test_only_gold_open_outage_and_recovery_alert(self):
        now=NOW+660
        alerts=self.w.check(now);self.assertTrue(any("Live Gold prices have stopped" in x for x in alerts))
        self.assertEqual(self.w.check(now+1),[])
        self.m.quote=q(now+2)
        self.assertTrue(any("Live Gold prices are back" in x for x in self.w.check(now+2)))
    def test_scheduled_closure_not_outage_or_fake_recovery(self):
        with patch("agent_market_data.scheduled_closed",return_value=True):
            self.assertEqual(self.w.check(NOW+660,scanned=False),[])
            self.w.st["prices"]=True;self.w.st["scan"]=True
            self.assertEqual(self.w.check(NOW+900,scanned=False),[])
        self.assertFalse(self.w.st.get("prices"));self.assertFalse(self.w.st.get("scan"))
        self.assertEqual(self.w.check(NOW+901,scanned=False),[])
    def test_invalid_two_sided_and_future_rest_refused(self):
        rest={**q(),"streaming":False}
        self.assertTrue(SRC.quote_live(rest,NOW))
        for x in ({**rest,"ts":NOW+4},{**rest,"ask":2499},{**rest,"bid":float("nan")},{**rest,"ask":None},{**rest,"ts":float("inf")}):
            self.assertFalse(SRC.quote_live(x,NOW))
    def test_no_unknown_as_zero_and_gbp_only_summary(self):
        with self.db() as con:
            # One fresh mark and one absent mark; no sum of both implied.
            for i,(mark,r) in enumerate(((NOW-30,1.5),(None,-2.))):
                con.execute("INSERT INTO scanner_paper(opened,sym,side,setup,status,source,entry,stop,target,live_r,valuation_at) VALUES(?, 'XAUUSD','BUY',?,'OPEN','oanda',2500,2490,2530,?,?)",(NOW-600,'fixture'+str(i),r,mark))
        self.sc.bridge={"at":NOW,"day_start":1000.,"equity":1010.,"demo":True,"currency":"USD"}
        msg=self.w.summary(NOW,dt.datetime.fromtimestamp(NOW,A.UK))
        self.assertIn("1 fresh marks",msg)
        self.assertIn("+1.50R on fresh marks",msg)
        self.assertIn("unknown marks excluded",msg)
        self.assertIn("GBP amount unavailable",msg)
        self.assertNotIn("10.00 USD",msg)
