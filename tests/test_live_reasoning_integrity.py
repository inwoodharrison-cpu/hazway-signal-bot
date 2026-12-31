"""Live displayed radar reasoning must retain its data and privacy boundaries."""
import sqlite3
import json
import types
import unittest
from contextlib import contextmanager
from unittest.mock import Mock,patch
import trading_intelligence as TI
from desk_market_projection import public_snapshot

NOW=1798704000
def quote(**overrides):
    return dict(provider="oanda",status="STREAMING",streaming=True,price=3500.2,bid=3500.,ask=3500.4,timestamp=NOW-1)|overrides
class ReasoningIntegrity(unittest.TestCase):
    def setUp(self):
        @contextmanager
        def db():
            c=sqlite3.connect(":memory:")
            try:
                c.execute("CREATE TABLE signals(side,status,entry,sl)")
                yield c
            finally:c.close()
        self.s=types.SimpleNamespace(db=db,shared_quote=Mock(return_value=quote()),
            desk_roster=lambda:{"roles":{"notifier":{"evidence":{"state":"connection verified"}}}},
            agents=types.SimpleNamespace(NEWS={},SCAN_TIMING={},INTEL={}),
            STREAM=types.SimpleNamespace(shadow_report=lambda:{}))
        self.live={"state":"observed","at":NOW-60,"price":3500.,"trends":{"5":"BUY"},
                   "opportunities":[{"family":"test","stage":"research confirmed"}],"levels":[{"name":"test","price":3500.}],"ranges":{"asia":{"high":3500.}}}
    def status(self,q=None,view=None):
        if q is not None:self.s.shared_quote.return_value=q
        with patch.object(TI,"LATEST",self.live if view is None else view),patch.object(TI.time,"time",return_value=NOW),patch("opportunity_review.report",return_value={"tracks":[]}),patch("desk_accountability.calendar_block",return_value=None):
            return TI.status(self.s)
    def test_spread_is_existing_quote_difference_no_raw_two_sided_prices(self):
        out=self.status()
        self.s.shared_quote.assert_called_once_with(include_spread=True)
        self.assertEqual(out["risk"]["spread_state"],"observed")
        self.assertAlmostEqual(out["risk"]["spread_usd"],.4)
        self.assertEqual(out["risk"]["spread_age_s"],1)
        self.assertNotIn("bid",out["quote"])
        self.assertNotIn("ask",out["quote"])
        pub=public_snapshot(out)
        self.assertNotIn("spread_usd",pub["risk"])
        self.assertNotIn("0.4",pub["risk"]["spread"])
        self.assertEqual(pub["risk"]["spread_state"],"observed")
    def test_stale_or_wrong_source_disables_current_opportunity_only(self):
        for q in (quote(timestamp=NOW-16),quote(status="STALE",streaming=False),quote(provider="twelve_data"),quote(price=True),quote(timestamp=NOW+4)):
            with self.subTest(q=q):
                out=self.status(q)
                self.assertEqual(out["radar"]["state"],"feed unavailable")
                self.assertEqual(out["radar"]["opportunities"],[])
                self.assertEqual(out["radar"]["levels"],[])
                self.assertEqual(out["radar"]["trends"],{})
        self.assertEqual(self.live["state"],"observed")
        self.assertEqual(len(self.live["opportunities"]),1)
    def test_missing_or_invalid_spread_does_not_invent_spread_or_block_price_research(self):
        for q in (quote(bid=None),quote(ask=3499.),quote(bid=True),quote(ask=float("nan"))):
            with self.subTest(q=q):
                out=self.status(q)
                self.assertEqual(out["radar"]["state"],"observed")
                self.assertEqual(out["risk"]["spread_state"],"unavailable")
                self.assertIsNone(out["risk"]["spread_usd"])
    def test_market_closed_and_old_candle_do_not_present_active_research(self):
        closed=self.status(quote(status="MARKET CLOSED",streaming=False))
        self.assertEqual(closed["radar"]["state"],"market closed")
        self.assertFalse(closed["radar"]["opportunities"])
        old=self.status(quote(),dict(self.live,at=NOW-151))
        self.assertEqual(old["radar"]["state"],"stale")
        self.assertFalse(old["radar"]["opportunities"])
        self.assertIsNone(old["radar"]["price"])

class JarvisFallbackIntegrity(unittest.TestCase):
    def test_current_gold_quote_uses_authoritative_source_not_old_market_cache(self):
        from scanner import jarvis_brain as J
        ts=NOW//3600*3600
        bars=[[ts-(24-i)*3600,3500+i,3501+i,3499+i,3500+i] for i in range(24)]
        market=types.SimpleNamespace(sym="XAUUSD",source="oanda",quote={"mid":9999},bars={60:bars})
        sc=types.SimpleNamespace(src=types.SimpleNamespace(markets={"XAUUSD":market}),S=types.SimpleNamespace(shared_quote=Mock(return_value=quote())),
             view=lambda private,role:{"ready":True,"gold_mode":True,"signal_coverage":{"state":"armed","session":"LONDON","armed":1,"detected":0,"strategies":["London ORB"]},"candidate_registry":{"count":5,"activation":False}})
        with patch.object(J.time,"time",return_value=NOW),patch.object(J,"city_state",return_value={}),patch.object(J,"repo_index",return_value={}):
            ctx=J.build_context(sc,"owner",active_symbol="XAUUSD",active_timeframe=60)
            self.assertEqual(ctx["quotes"][0]["mid"],3500.2)
            self.assertNotIn("9999",json.dumps(ctx["quotes"]))
            self.assertIn("1 armed",J.answer_local("what strategies are running",ctx)["answer"])
            self.assertIn("5 research candidates",J.answer_local("what strategies are running",ctx)["answer"])
            sc.S.shared_quote.return_value=quote(timestamp=NOW-20)
            stale=J.build_context(sc,"owner",active_symbol="XAUUSD",active_timeframe=60)
            self.assertEqual(stale["quotes"],[])
            self.assertIn("No fresh verified Gold quote",J.answer_local("what is the gold price",stale)["answer"])

    def test_exact_timeframe_and_ema_description(self):
        from scanner import jarvis_brain as J
        ts=NOW//3600*3600
        bars=[[ts-(24-i)*3600,3500+i,3501+i,3499+i,3500+i] for i in range(24)]
        market=types.SimpleNamespace(sym="XAUUSD",source="oanda",quote={"mid":9999},bars={60:bars})
        exact=J._chart_pack({"XAUUSD":market},"XAUUSD",5,now=NOW)
        self.assertEqual(exact["tf"],5)
        self.assertIsNone(exact["analysis"])
        self.assertIn("won't substitute",exact["reason"])
        good=J._chart_pack({"XAUUSD":market},"XAUUSD",60,now=NOW)
        self.assertEqual(good["price"],3523)
        self.assertEqual(good["state"],"observed")
        a={"price":10,"ema20":9,"ema50":11,"bias":"ranging","support":[],"resistance":[]}
        answer=J.chart_say(a,"Gold","1 hour")
        self.assertIn("between the 20 and 50 EMA",answer)
        self.assertNotIn("above both",answer)

    def test_thirty_minute_query_never_uses_one_missing_constituent(self):
        from scanner import ask_knowledge as K
        from scanner import jarvis_brain as J
        end=NOW//1800*1800
        t=end-3600
        bars=[[t,3500,3501,3499,3500.2],[t+900,3500.2,3502,3499,3501],[t+1800,3501,3503,3500,3502]]
        m=types.SimpleNamespace(sym="XAUUSD",source="oanda",bars={15:bars},quote={})
        sc=types.SimpleNamespace(src=types.SimpleNamespace(markets={"XAUUSD":m}),digits=lambda s:2)
        rows=J._exact_bars(m,30,end)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0],(t,3500,3502,3499,3501))
        report=K.technical(sc,{"market":"XAUUSD","timeframe":30},now=end)
        self.assertEqual(report["last_bar_t_open_high_low_close"][0],t)
        self.assertEqual(report["technical"],{})
        self.assertFalse(report["quote_is_live"])
    def test_short_ema_is_not_mislabeled_as_ema50_and_gap_is_not_crossed(self):
        from scanner import jarvis_brain as J
        ts=NOW//3600*3600
        bars=[[ts-(24-i)*3600,3500+i,3501+i,3499+i,3500+i] for i in range(24)]
        a=J.analyze_bars(bars)
        self.assertIsNone(a["ema50"])
        self.assertIn("EMA50 needs 50",J.chart_say(a,"Gold","1 hour"))
        end=NOW//60*60
        rows=[(end-(30-i)*60,3500,3501,3499,3500) for i in range(30)]
        del rows[-7]
        tail,gap=J._recent_contiguous(rows,1,"XAUUSD")
        self.assertTrue(gap)
        self.assertEqual(len(tail),6)
