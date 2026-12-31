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
        self.assertTrue(P.receipt(self.db,receipt,False))
        self.assertFalse(P.receipt(self.db,"x"*43))
        self.assertEqual(P.status(self.db)["delivery_last_24h"],{"device receipt":1})
    async def test_device_scoped_receipt_and_main_worker(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import hazway_notifications as N
        from types import SimpleNamespace
        device=P.register(self.db,self.sub)
        host=SimpleNamespace(app=FastAPI(),db=self.db,broker_authorized=lambda req:req.headers.get("test-owner")=="1")
        N.install(host)
        client=TestClient(host.app)
        sw=client.get("/hazway-sw.js")
        self.assertEqual(sw.status_code,200)
        self.assertEqual(sw.headers["Service-Worker-Allowed"],"/")
        self.assertIn("/scanner#workspace-gold",sw.text)
        self.assertIn("/scanner#auto",sw.text)
        self.assertNotIn("addEventListener('fetch'",sw.text)
        self.assertEqual(client.post("/notifications/device-status",json={"device":device}).status_code,401)
        headers={"test-owner":"1","X-Hazway-Request":"1"}
        result=client.post("/notifications/device-status",json={"device":device},headers=headers).json()
        self.assertEqual(result,{"registered":True,"last_test":None})
        with patch("pywebpush.webpush"):
            await P.publish(self.db,"test:abc","Hazway test","TEST ONLY",device=device)
        state=client.post("/notifications/device-status",json={"device":device},headers=headers).json()
        self.assertEqual(state["last_test"]["state"],"push service accepted")
        self.assertNotIn(self.sub["endpoint"],str(state))
        with self.db() as con:
            tok=con.execute("SELECT receipt FROM hazway_push_delivery WHERE event='test:abc'").fetchone()[0]
        self.assertTrue(P.receipt(self.db,tok,False))
        self.assertEqual(P.device_status(self.db,device)["last_test"]["state"],"device receipt")
        self.assertEqual(P.device_status(self.db,"x"*64),{"registered":False,"last_test":None})

    async def test_delayed_and_legacy_receipts_distinguished_idempotent(self):
        device=P.register(self.db,self.sub)
        with patch("pywebpush.webpush"):
            await P.publish(self.db,"test:late","Test","TEST",device=device)
            await P.publish(self.db,"test:legacy","Test","TEST",device=device)
        with self.db() as con:tokens=dict(con.execute("SELECT event,receipt FROM hazway_push_delivery"))
        self.assertTrue(P.receipt(self.db,tokens["test:late"],True))
        self.assertTrue(P.receipt(self.db,tokens["test:late"],False))
        self.assertTrue(P.receipt(self.db,tokens["test:legacy"]))
        self.assertEqual(P.status(self.db)["delivery_last_24h"],{"device receipt: delayed":1,"device receipt: timing unverified":1})
    async def test_queue_delay_expires_without_sending(self):
        P.register(self.db,self.sub)
        with patch("pywebpush.webpush") as send:
            result=await P.publish(self.db,"test:expired","Test","TEST",ttl=0)
        self.assertEqual(result["results"],["expired before delivery"])
        send.assert_not_called()
    async def test_delayed_thread_cannot_send_unusable_entry(self):
        import asyncio
        P.register(self.db,self.sub);clock=[time.time()]
        async def queued(fn):
            clock[0]+=31
            return fn()
        with patch.object(P.time,"time",side_effect=lambda:clock[0]),patch.object(asyncio,"to_thread",side_effect=queued),patch("pywebpush.webpush") as send:
            result=await P.publish(self.db,"signal:queued","PAPER","Test",ttl=30)
        self.assertEqual(result["results"],["expired before delivery"])
        send.assert_not_called()
    async def test_transport_rechecks_after_queue_delay(self):
        import asyncio
        P.register(self.db,self.sub)
        calls=[]
        async def queued(fn):
            calls.append("queued")
            return fn()
        def check():self.assertEqual(calls,["queued"])
        with patch.object(asyncio,"to_thread",side_effect=queued),patch("pywebpush.webpush") as send:
            result=await P.publish(self.db,"test:queued","Test","TEST",preflight=check,ttl=30)
        self.assertEqual(result["results"],["push service accepted"])
        self.assertLessEqual(send.call_args.kwargs["ttl"],30)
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
