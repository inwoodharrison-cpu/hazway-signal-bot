import unittest,sqlite3,tempfile,os,time
from unittest.mock import patch
import hazway_push as P

class PushTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=os.path.join(self.tmp.name,"test.db")
        self.db=lambda:sqlite3.connect(self.path)
        P.init(self.db)
        self.sub={"endpoint":"https://web.push.apple.com/Qtest","keys":{"auth":P.b64(b"a"*16),"p256dh":P.keys(self.db)[1]}}
    def tearDown(self): self.tmp.cleanup()
    async def test_delivery_receipt_and_dedup(self):
        device=P.register(self.db,self.sub)
        with patch("pywebpush.webpush") as send:
            result=await P.publish(self.db,"paper:1","PAPER","Test",device=device)
            self.assertEqual(result["results"],["push service accepted"])
            self.assertEqual(send.call_count,1)
            again=await P.publish(self.db,"paper:1","PAPER","Test")
            self.assertEqual(again["results"],["duplicate prevented"])
            self.assertEqual(send.call_count,1)
        with self.db() as con:
            receipt=con.execute("SELECT receipt FROM hazway_push_delivery").fetchone()[0]
        self.assertTrue(P.receipt(self.db,receipt))
        self.assertFalse(P.receipt(self.db,"x"*43))
        self.assertEqual(P.status(self.db)["delivery_last_24h"],{"device receipt":1})
    async def test_entry_gate(self):
        P.register(self.db,self.sub)
        def block(): raise RuntimeError("stale")
        with patch("pywebpush.webpush") as send:
            result=await P.publish(self.db,"paper:2","PAPER","Test",preflight=block)
            self.assertEqual(result["results"],["held: entry no longer valid"])
            send.assert_not_called()
    def test_keys_and_endpoint(self):
        key=P.keys(self.db)
        P.init(self.db)
        self.assertEqual(key,P.keys(self.db))
        self.assertTrue(P.valid_subscription(self.sub))
        for url in ["http://web.push.apple.com/x","https://127.0.0.1/x","https://web.push.apple.com.evil.net/x","https://web.push.apple.com:444/x","https://user@web.push.apple.com/x"]:
            self.assertFalse(P.valid_subscription({**self.sub,"endpoint":url}))
        P.remove(self.db,P.register(self.db,self.sub))
        self.assertEqual(P.status(self.db)["subscribed_devices"],0)
