import datetime as dt
import sqlite3
import unittest
import research_inbox as R

NOW=dt.datetime(2026,12,29,tzinfo=dt.timezone.utc)
CLAIM=dict(strategy="Test strategy",settings={"b":2,"a":1},source="submitted dataset",
           market_when_tested="XAUUSD",sharpe_2021_25="1.5",trades=40,verdict="PROVEN")

class ResearchInbox(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.row_factory=sqlite3.Row
        self.con.execute("CREATE TABLE research(id INTEGER PRIMARY KEY,date_tested TEXT,strategy TEXT,settings TEXT,source TEXT,market TEXT,sharpe_is REAL,sharpe_oos REAL,return_oos REAL,maxdd_oos REAL,trades INTEGER,verdict TEXT)")
        R.schema(self.con)

    def test_new_claim_and_duplicate(self):
        claim=R.normalize(CLAIM,NOW.date())
        with self.con:
            a=R.store(self.con,claim,NOW)
            b=R.store(self.con,R.normalize({**CLAIM,"settings":{"a":1,"b":2},"sharpe_2021_25":1.5},NOW.date()),NOW)
        self.assertEqual((a,b),((1,False),(1,True)))
        row=R.recent(self.con,10)[0]
        self.assertEqual(row["claimed_verdict"],"PROVEN")
        self.assertEqual(row["verdict"],R.UNVERIFIED)
        self.assertEqual(row["sharpe_oos"],1.5)
        self.assertEqual(row["validation_state"],"unverified")
        self.assertEqual(self.con.execute("SELECT count(*) FROM research").fetchone()[0],1)

    def test_invalid_data_rejected_before_storage(self):
        for patch in ({"sharpe_2021_25":"invalid"},{"sharpe_2021_25":float("nan")},
                      {"trades":True},{"trades":4.5},{"trades":-1},{"source":None},
                      {"strategy":""},{"market_when_tested":[]},{"date_tested":"2026-12-30"}):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                R.normalize({**CLAIM,**patch},NOW.date())
        self.assertEqual(R.recent(self.con,10),[])

    def test_old_rows_retained_and_labelled(self):
        self.con.execute("INSERT INTO research(strategy,verdict) VALUES('legacy','proven')")
        row=R.recent(self.con,5)[0]
        self.assertEqual(row["validation_state"],"legacy_unverified")
        self.assertEqual(row["claimed_verdict"],"proven")
        self.assertEqual(row["verdict"],R.UNVERIFIED)
        self.assertEqual(self.con.execute("SELECT verdict FROM research").fetchone()[0],"proven")

    def test_transaction_rolls_back_receipt_on_failed_insert(self):
        self.con.execute("CREATE TRIGGER reject_research BEFORE INSERT ON research BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(sqlite3.IntegrityError),self.con:
            R.store(self.con,R.normalize(CLAIM,NOW.date()),NOW)
        self.assertEqual(self.con.execute("SELECT count(*) FROM research_receipts").fetchone()[0],0)

class Endpoint(unittest.IsolatedAsyncioTestCase):
    async def test_key_and_input_errors_do_not_store_or_report_success(self):
        import json
        from unittest.mock import patch, Mock
        from fastapi import HTTPException
        import server
        class Request:
            def __init__(self, raw): self.raw=raw
            async def stream(self): yield self.raw
        with patch.dict("os.environ",{"RESEARCH_KEY":"test-only"}),patch.object(server,"db",Mock()) as db,patch.object(server,"mark",Mock()) as mark:
            for raw, code in ((b"[]",400),(b"\xff",400),(b"x"*(R.MAX_BODY+1),413),
                              (json.dumps({"key":"wrong"}).encode(),401),
                              (b'{"key":"\\ud800"}',401),
                              (json.dumps({"key":"test-only",**CLAIM,"trades":True}).encode(),422)):
                with self.subTest(code=code),self.assertRaises(HTTPException) as error:
                    await server.research(Request(raw))
                self.assertEqual(error.exception.status_code,code)
            db.assert_not_called()
            mark.assert_not_called()

    async def test_endpoint_success_is_idempotent_and_unverified(self):
        import json
        from unittest.mock import patch, Mock
        import server
        class Request:
            async def stream(self): yield json.dumps({"key":"test-only",**CLAIM}).encode()
        test=ResearchInbox()
        test.setUp()
        self.addCleanup(test.doCleanups)
        with patch.dict("os.environ",{"RESEARCH_KEY":"test-only"}),patch.object(server,"db",return_value=test.con),patch.object(server,"mark",Mock()) as mark:
            first=await server.research(Request())
            second=await server.research(Request())
            self.assertEqual(first["research_id"],second["research_id"])
            self.assertFalse(first["duplicate"])
            self.assertTrue(second["duplicate"])
            self.assertEqual(first["validation_state"],"unverified")
            self.assertEqual(server.research_rows()[0]["verdict"],R.UNVERIFIED)
            mark.assert_called_once()
