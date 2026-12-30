"""Offline route tests; no Telegram, broker or production network requests."""
import json
import time
import unittest
from collections import deque
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
import server


class Request:
    headers = {}
    client = SimpleNamespace(host="127.0.0.1")

    def __init__(self, *chunks):
        self.chunks = chunks
        self.read = 0

    async def stream(self):
        for chunk in self.chunks:
            self.read += 1
            yield chunk


class WebhookSecurity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.intel = {}
        self.seen = deque(maxlen=100)
        self.context = [
            patch.object(server, "TV_IP_ONLY", False),
            patch.object(server, "mark"),
            patch.object(server, "TV", {}),
            patch.object(server, "SEEN", self.seen),
            patch.object(server.agents, "INTEL", self.intel),
        ]
        for ctx in self.context:
            ctx.start()
            self.addCleanup(ctx.stop)

    def payload(self, secret):
        return json.dumps({"secret": secret, "symbol": "XAUUSD", "tf": "5", "side": "BUY",
                           "entry": 2000, "sl": 1992, "tp1": 2008, "tp2": 2016,
                           "risk_pips": 8/server.PIP, "time": time.time()}).encode()

    async def rejected(self, expected, request, secret):
        with patch.object(server, "SECRET", secret):
            with self.assertRaises(HTTPException) as e:
                await server.webhook(request)
        self.assertEqual(e.exception.status_code, expected)
        self.assertEqual(self.intel, {})
        self.assertEqual(len(self.seen), 0)

    async def test_default_or_missing_secret_fails_closed_before_reading(self):
        for configured in ("", "change-me", " CHANGE-ME "):
            request = Request(self.payload("change-me"))
            await self.rejected(503, request, configured)
            self.assertEqual(request.read, 0)

    async def test_large_chunked_body_stops_before_third_chunk(self):
        request = Request(b"x"*10000, b"x"*6001, b"should not read")
        await self.rejected(413, request, "private-example-secret")
        self.assertEqual(request.read, 2)

    async def test_non_object_invalid_and_wrong_secrets_rejected(self):
        for raw in (b"[]", b"null", b"\"hello\"", b"{"):
            await self.rejected(400, Request(raw), "private-example-secret")
        for wrong in ("change-me", None, 5, "\ud800"):
            await self.rejected(401, Request(self.payload(wrong)), "private-example-secret")

    async def test_configured_secret_keeps_evidence_only_flow(self):
        req = Request(self.payload("private-example-secret"))
        with patch.object(server, "SECRET", "private-example-secret"):
            result = await server.webhook(req)
        self.assertEqual(result["mode"], "evidence only; independent scanner approval required")
        self.assertIn("tradingview_candidate", self.intel)
        self.assertNotIn("secret", self.intel["tradingview_candidate"])


class DiskDiagnosticSecurity(unittest.TestCase):
    def test_unauthorized_never_touches_disk(self):
        with patch.object(server,"broker_authorized",return_value=False),patch("shutil.disk_usage") as usage:
            with self.assertRaises(HTTPException) as e: server.api_disk(SimpleNamespace())
            self.assertEqual(e.exception.status_code,401)
            usage.assert_not_called()

    def test_authorized_aggregate_no_private_files_or_paths(self):
        with patch.object(server,"broker_authorized",return_value=True),patch("shutil.disk_usage",return_value=SimpleNamespace(total=10*2**20,used=3*2**20,free=7*2**20)),patch("os.walk") as walk:
            x=server.api_disk(SimpleNamespace())
            d=json.loads(x.body)
            self.assertEqual((d["total_mb"],d["used_mb"],d["free_mb"]),(10,3,7))
            self.assertNotIn("folder",d);self.assertNotIn("biggest_files_mb",d)
            walk.assert_not_called()
            self.assertEqual(x.headers["cache-control"],"no-store")
