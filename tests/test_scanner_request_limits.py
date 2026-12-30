"""Offline scanner JSON and public Jarvis request limits."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
from scanner.service import _body,_limited_body

class Request:
    def __init__(self,*chunks,headers=None):
        self.chunks=chunks;self.read=0
        self.headers=headers if headers is not None else {"content-type":"application/json"}
        self.client=SimpleNamespace(host="127.0.0.1")
    async def stream(self):
        for chunk in self.chunks:
            self.read+=1
            yield chunk

class ScannerRequestLimits(unittest.IsolatedAsyncioTestCase):
    async def test_stream_stops_before_overflow_body_is_consumed(self):
        req=Request(b"x"*10,b"x"*11,b"not consumed")
        with self.assertRaises(HTTPException) as e: await _limited_body(req,20)
        self.assertEqual(e.exception.status_code,413)
        self.assertEqual(req.read,2)

    async def test_mt5_trailing_nul_and_json_object_supported(self):
        self.assertEqual(await _body(Request(b'{"x":',b'1}\x00'),131072),{"x":1})
        for raw in (b"[]",b"null",b'"text"',b"{"):
            with self.assertRaises(HTTPException) as e:await _body(Request(raw),2048)
            self.assertEqual(e.exception.status_code,400)
        with self.assertRaises(HTTPException) as e:await _body(Request(b"{}",headers={}),2048)
        self.assertEqual(e.exception.status_code,415)

    async def test_public_voice_api_limits_before_work(self):
        import server as S
        from scanner import jarvis
        ask=next(r.endpoint for r in S.app.routes if getattr(r,"path",None)=="/api/scanner/jarvis/ask")
        tts=next(r.endpoint for r in S.app.routes if getattr(r,"path",None)=="/api/scanner/jarvis/tts" and "POST" in r.methods)
        headers={"x-hazway-request":"1"}
        req=Request(b"x"*65537,b"unused",headers=headers)
        with self.assertRaises(HTTPException) as e:await ask(req)
        self.assertEqual((e.exception.status_code,req.read),(413,1))
        req=Request(b"null",headers=headers)
        with self.assertRaises(HTTPException) as e:await ask(req)
        self.assertEqual(e.exception.status_code,400)
        req=Request(b"{}",headers={"x-hazway-request":"1","origin":"http://localhost.attacker.invalid"})
        with self.assertRaises(HTTPException) as e:await ask(req)
        self.assertEqual((e.exception.status_code,req.read),(403,0))
        req=Request(b"x"*8193,headers=headers);req.method="POST"
        with patch.object(jarvis,"allow_tts",return_value=True):
            with self.assertRaises(HTTPException) as e:await tts(req)
        self.assertEqual(e.exception.status_code,413)
