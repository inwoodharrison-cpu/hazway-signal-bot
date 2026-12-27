import datetime as dt
import sqlite3
import unittest
from types import SimpleNamespace
from scanner import gold_guard as G, book as B, engine as E

def ts(s):
    return dt.datetime.fromisoformat(s+"+00:00").timestamp()

class Gold(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.factory = lambda:self.db
        B.init(self.factory)
        G.init(self.factory)
        self.now = n = ts("2026-12-28T03:31")
        self.start = ts("2026-12-27T23:05")
        self.info = dict(session=self.start, hold=None)
        rows = [(n-960-(39-i)*900,100,102,99,100,100) for i in range(40)]
        rows[-8] = (rows[-8][0],100,102,98,100,100)
        rows[-1] = (n-960,98.3,100,97.9,99.7,100)
        bars={15:rows}
        for tf in (60,240):
            bars[tf]=[(n-60-(220-i)*60*tf,100,101,99,100,100) for i in range(220)]
        self.m=SimpleNamespace(source='oanda',bars=bars,quote=dict(ts=n,bid=99.6,ask=99.8,tradeable=True))
        self.card=dict(origin="lab",sym="XAUUSD",live=True,spread=.2,spread_atr=.03,side="BUY",source="oanda",
                       strength=88,plan=dict(entry=99.8,stop=95,target=115,tag="Pullback",ready=True,level=98))
        self.ctx=dict(now=n,rules=dict(B.rules(),live=False,max_open=4),paper_open=[],proof={},active=[],pairs={})
        self.paper=dict(open_r=0,today_r=0)
    def tearDown(self): self.db.close()
    def verdict(self): return G.decide(self.card,self.m,self.ctx,self.info,self.paper)
    def test_hours(self):
        self.assertIsNone(G.opening(self.start-1))
        self.assertEqual(G.opening(self.start),self.start)
        self.assertIsNone(G.opening(ts("2027-01-01T12:00")))
        self.assertIsNone(G.opening(ts("2026-12-28T22:30")))
        self.assertEqual(G.opening(ts("2026-07-05T22:06")),ts("2026-07-05T22:05"))
    def test_observe(self):
        m=self.m
        m.quote.update(ts=self.start,bid=110,ask=110.2)
        m.bars[15]=[(self.start-180000-i*900,100,101,99,100,20) for i in range(20,0,-1)]
        self.assertIn('15 minutes',G.observe(self.factory,m,self.start)['hold'])
        m.quote.update(ts=self.start+910)
        self.assertIn('M15',G.observe(self.factory,m,self.start+910)['hold'])
        m.quote.update(ts=self.start+1510)
        m.bars[15].append((self.start+600,110,111,109,110,20))
        self.assertIn('gap',G.observe(self.factory,m,self.start+1510)['hold'])
    def test_guard(self):
        self.assertEqual(self.verdict()['gate'],4)
        self.assertTrue(self.card["checked"])
        self.assertAlmostEqual(self.card["plan"]["gold_pips"],60)
        self.assertTrue(B.open_paper(self.factory,self.card,self.now))
        self.assertFalse(B.open_paper(self.factory,self.card,self.now))
        self.assertFalse(B.rows(self.factory,'SELECT * FROM scanner_ideas'))
    def test_short(self):
        self.m.bars[15]=[(t,200+o,200+h,200+l,200+c,v) for t,o,h,l,c,v in E.flip(self.m.bars[15])]
        self.m.quote.update(bid=100.2,ask=100.4)
        self.card.update(side='SELL')
        self.card['plan'].update(entry=100.2,stop=105,target=85)
        self.assertEqual(self.verdict()['gate'],4)
        self.assertAlmostEqual(self.card['plan']['stop'],106.2)
    def test_spread(self):
        self.card.update(spread=1)
        self.assertIn('spread',self.verdict()['why'])
    def test_stale(self):
        self.m.quote['ts']-=31
        self.assertIsNotNone(G.feed(self.m,self.now))
        self.m.source="yahoo"
        self.assertIn('OANDA',G.feed(self.m,self.now))
    def test_limit(self):
        self.card['plan']['stop']=89
        self.assertIn('100',self.verdict()['why'])
    def test_london(self):
        self.card['plan']['tag']='London ORB'
        self.assertIn('London',self.verdict()['why'])
    def test_risk(self):
        self.ctx['killed']=True
        self.assertIn('kill',self.verdict()['why'])
        self.assertFalse(self.card.get('checked'))
    def test_weekend(self):
        self.ctx['now']=self.start+2100
        self.assertTrue(B.risk_block(self.card,self.ctx))
        self.assertIsNone(B.risk_block(self.card,self.ctx,gold_observation=True))
        self.card["sym"]="EURUSD"
        self.assertTrue(B.risk_block(self.card,self.ctx,gold_observation=True))
    def test_replay(self):
        for _ in range(2): G.review(self.factory,self.card,self.m,self.now,'blocked')
        self.m.quote.update(bid=94,ask=94.2,ts=self.now+5)
        G.advance(self.factory,self.m,self.now+5)
        rows=B.rows(self.factory,'SELECT * FROM gold_review')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['status'],'STOP')
        self.assertLess(rows[0]['r'],0)
        self.assertFalse(B.rows(self.factory,'SELECT * FROM scanner_paper'))
    def test_signal_policy(self):
        sc=SimpleNamespace(src=SimpleNamespace(markets={"XAUUSD":self.m}),gold_status=self.info,scan_finished=self.now)
        sig=dict(symbol="XAUUSD",entry=99.8,sl=93.8,side="BUY")
        self.assertIsNone(G.signal_block(sc,sig,self.now))
        for stop in (95,89,101):
            sig['sl']=stop
            self.assertIsNotNone(G.signal_block(sc,sig,self.now))
    def test_failed_break(self):
        self.m.bars[15][-1]=(self.now-960,99,103,98,100,100)
        self.assertIn('failed breakout',self.verdict()['why'])
    def test_paper_latch(self):
        self.paper["today_r"]=-50
        self.assertIn('daily stop',self.verdict()['why'])
    def test_duplicate(self):
        self.ctx['paper_open']=[dict(sym="XAUUSD",side="SELL")]
        self.assertIn("already",self.verdict()["why"])
    def test_hold(self):
        self.info['hold']='watching open'
        self.assertEqual(self.verdict()['why'],'watching open')
    def test_calendar(self):
        self.card['held']='USD calendar'
        self.assertEqual(self.verdict()['why'],'USD calendar')
