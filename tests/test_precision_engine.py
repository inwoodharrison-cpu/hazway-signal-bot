import sqlite3,json,unittest
from precision_engine import execution,retest,regime,macro_context,target_variant,evidence,advance,report,VERSION
from test_strategy_direct import candidate,rows,T,Publication
from strong_policy import closed_minutes, complete_fives
import strategy_direct as SD

def quote(px,now=T+30,**kwargs):
    return dict(price=px,timestamp=now,streaming=True,status="STREAMING",**kwargs)

class Precision(unittest.TestCase):
    def test_wait_then_closed_retest(self):
        s=candidate()
        self.assertEqual(retest(s,rows(),T+30,quote(2000.5),.25,False)["state"],"watch")
        self.assertEqual(retest(s,rows(),T+30,quote(1999.5),.25,True)["state"],"watch")
        b=dict(time=T,open=1999.2,high=1999.9,low=1999.1,close=1999.7)
        self.assertEqual(retest(s,rows()+[b],T+70,quote(1999.6,T+70),.25,True)["state"],"retest confirmed")
        self.assertEqual(retest(s,rows()+[b],T+151,quote(1999.6,T+151),.25,True)["state"],"invalid")
        self.assertEqual(retest(s,rows(),T+30,quote(2009),.25,True)["state"],"invalid")
    def test_spread_and_chase(self):
        s={**candidate(),"sl":1994,"risk_pips":60}
        self.assertEqual(execution(s,quote(1999.8,bid=1999.6,ask=2000,provider="oanda"),T+30)["state"],"passed")
        self.assertEqual(execution(s,quote(1999.8,bid=1999,ask=2000.5,provider="oanda"),T+30)["state"],"held")
        self.assertEqual(execution(s,quote(2000.4,bid=2000.3,ask=2000.5,provider="oanda"),T+30)["state"],"held")
        self.assertEqual(execution(s,quote(1999.8,provider="oanda"),T+30)["state"],"held")
    def test_macro_freshness(self):
        m={"markets":[{"key":"dxy","closed_at":T,"source":"context"},{"key":"silver","closed_at":T+90},{"key":"us10y","closed_at":T-9999}]}
        x=macro_context(m,T+30)["markets"]
        self.assertEqual(x["dxy"]["state"],"available")
        self.assertNotEqual(x["silver"]["state"],"available")
        self.assertNotEqual(x["us10y"]["state"],"available")
    def test_structural_targets_frozen(self):
        s={**candidate(),"sl":1994,"tp1":2012,"tp2":2018}
        g={"nearest_opposition":[{"tf":15,"price":2008},{"tf":60,"price":2014}]}
        self.assertEqual(target_variant(s,g),{"entry":2000,"sl":1994,"tp1":2007.75,"tp2":2013.75})
        self.assertIsNone(target_variant(s,{"nearest_opposition":[{"tf":15,"price":2002}]}))
    def test_regime_no_future(self):
        m=[dict(time=t,open=2000+(t-T)/6000,close=2000+(t-T+60)/6000,high=2000+(t-T)/6000+1,low=2000+(t-T)/6000-1) for t in range(T-300*97,T,60)]
        a=regime(m,T); self.assertEqual(a["state"],"trending")
        self.assertEqual(a,regime(m+[dict(time=T,open=2000,close=3000,high=3000,low=2000)],T))
        self.assertNotEqual(regime(m[:-5],T)["confirmed_at"],T)
    def test_incomplete_bar_explicitly_excluded(self):
        self.assertEqual(closed_minutes([dict(time=T-60,open=1,high=2,low=1,close=2,complete=False)],T),[])
    def test_conflicting_completed_minutes_are_order_independent_gaps(self):
        candles=[dict(time=t,open=2000,high=2001,low=1999,close=2000) for t in range(T-300,T,60)]
        conflicting={**candles[-1],"close":2001}
        for batch in (candles+[conflicting], [conflicting]+candles, candles+[conflicting,candles[-1]]):
            clean=closed_minutes(batch,T)
            self.assertEqual(clean,candles[:-1])
            self.assertEqual(complete_fives(clean),[])
    def test_identical_duplicates_and_incomplete_updates_are_harmless(self):
        b=dict(time=T-60,open=2000,high=2001,low=1999,close=2000)
        self.assertEqual(closed_minutes([b,{**b,"close":2001,"complete":False},dict(b)],T),[b])
    def test_malformed_or_fractional_timestamp_cannot_become_a_closed_minute(self):
        b=dict(time=T-60,open=2000,high=2001,low=1999,close=2000)
        self.assertEqual(closed_minutes([None,7,{**b,"time":b["time"]+.5},{**b,"time":True},b],T),[b])
    def test_paired_research(self):
        con=sqlite3.connect(":memory:"); SD.schema(con)
        s=candidate(); p=evidence(s,rows(),{},quote(1999.5),None,T+30)
        d={"signal":s,"mandatory":{"precision":p},"state":"rejected"}
        con.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,NULL)",("x",T,json.dumps(d)))
        m=[dict(time=T+i*60,open=2000,high=2001,low=1999,close=2000) for i in range(1,6)]
        m[1].update(high=2013,close=2012)
        advance(con,m,T+360)
        x=report(con); self.assertEqual(x["candidates"],1); self.assertEqual(x["recent"][0]["outcomes"]["original"]["status"],"TP2")
        self.assertEqual(con.execute("SELECT COUNT(*) FROM precision_outcomes").fetchone()[0],3)
        con.close()

class GateIntegration(Publication):
    async def test_bidask_hold_no_notification(self):
        self.quote.update(provider="oanda",bid=1998.5,ask=2000.5)
        self.assertFalse(await self.call()); self.assertEqual(self.count(),0)
        self.assertNotIn("notify",self.ledger_events)
