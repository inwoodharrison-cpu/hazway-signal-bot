import asyncio
import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
from scanner import trade_questions as T, jarvis_brain as J
from scanner.ask import Asker

AT=dt.datetime(2026,12,31,4,5,tzinfo=dt.timezone.utc).timestamp()
def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()

class TradeQuestions(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=os.path.join(self.temp.name,"test.db")
        self.sc=NS(S=NS(db=lambda:sqlite3.connect(self.path)),live_bridge=lambda now:None)
        with self.sc.S.db() as c:
            c.execute("CREATE TABLE signals(received TEXT,symbol TEXT,status TEXT)")
            c.execute("CREATE TABLE scanner_paper(opened REAL,sym TEXT,status TEXT)")
            day=dt.datetime(2026,12,31,tzinfo=dt.timezone.utc).timestamp()
            c.executemany("INSERT INTO signals VALUES(?,?,?)",[(iso(day-1),"XAUUSD","OPEN"),(iso(day),"XAUUSD","TP1"),(iso(AT-60),"XAUUSD","SL"),(iso(AT+60),"XAUUSD","OPEN"),(iso(AT-40),"EURUSD","OPEN")])
            c.executemany("INSERT INTO scanner_paper VALUES(?,?,?)",[(day-60,"XAUUSD","OPEN"),(AT-80,"XAUUSD","OPEN"),(AT-50,"XAUUSD","TARGET"),(AT+5,"XAUUSD","OPEN"),(AT-10,"EURUSD","OPEN")])
    def test_phrases_and_book_separation(self):
        for phrase in ("Have we made any trades?","Did the bot take any trades today?","How many trades have we taken?","Any trades this morning?","Have we got any trades?"):
            q=T.classify(phrase,AT);self.assertIsNotNone(q,phrase)
            out=T.activity(self.sc,q,"owner",AT)
            self.assertEqual(out["signal"]["count"],2)
            self.assertEqual(out["auto"]["count"],2)
            self.assertIn("not broker fills",T.answer(self.sc,q,"owner",AT))
        self.assertIsNone(T.classify("Why haven't we made any trades?",AT))
        self.assertIsNone(T.classify("How many trades should I take per day?",AT))
        self.assertIsNone(T.classify("Open a trade",AT))
        self.assertIsNone(T.classify("How many trades won the backtest?",AT))
    def test_no_account_leak_or_future_records(self):
        q=T.classify("Have we made any trades?",AT)
        p=T.activity(self.sc,q,"public",AT)
        self.assertEqual(p["signal"]["count"],2)
        self.assertIsNone(p["auto"]);self.assertIsNone(p["broker"])
        self.assertIn("sign in",T.answer(self.sc,q,"public",AT))
        y=T.activity(self.sc,T.classify("Any trades yesterday?",AT),"owner",AT)
        self.assertEqual(y["signal"]["count"],1)
        q=T.classify("Any open trades?",AT)
        self.assertTrue(q["open_now"])
        self.assertEqual(T.activity(self.sc,q,"owner",AT)["auto"]["count"],2)
    def test_missing_book_not_false_zero(self):
        with self.sc.S.db() as c:c.execute("DROP TABLE scanner_paper")
        q=T.classify("Any trades today?",AT)
        self.assertIn("Auto paper trade count is unavailable",T.answer(self.sc,q,"owner",AT))
    def test_both_voice_paths_use_same_verified_data(self):
        with patch("scanner.trade_questions.time.time",return_value=AT),patch.object(J,"_llm",new=AsyncMock()) as llm:
            chart=asyncio.run(Asker(self.sc).ask("Have we made any trades?",[],now=AT,voice=True))
            desk=asyncio.run(J.ask(self.sc,"owner","Have we made any trades?"))
            self.assertTrue(chart["ok"])
            self.assertEqual(chart["text"],desk["answer"])
            self.assertIsNone(desk["action"]);llm.assert_not_awaited()
    def test_owner_general_question_reuses_hazview_asker(self):
        self.sc.asker=NS(ask=AsyncMock(return_value={"ok":True,"text":"Shared, verified answer."}))
        with patch.object(J,"_llm",new=AsyncMock()) as llm:
            got=asyncio.run(J.ask(self.sc,"owner","Explain the logic of this platform",[],active_symbol="XAUUSD",active_timeframe=15))
            self.assertEqual(got["answer"],"Shared, verified answer.")
            self.sc.asker.ask.assert_awaited_once();llm.assert_not_awaited()
            self.assertTrue(self.sc.asker.ask.call_args.kwargs["voice"])
