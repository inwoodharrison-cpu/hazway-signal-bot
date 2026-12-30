import unittest
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.responses import HTMLResponse,Response
from fastapi.testclient import TestClient

import workspace_manifest as W

class Workspace(unittest.TestCase):
    def test_curated_real_routes(self):
        rows=W.catalogue()["modules"]
        self.assertEqual(len(rows),len({r["id"] for r in rows}))
        self.assertTrue({"live","brain","auto","room","chart","screener","command","os","city","coach","lots","orderflow","replay","settings","jarvis","groups"} <= {r["id"] for r in rows})
        self.assertTrue(all(r["href"].startswith("/") and not r["href"].startswith("//") and "/api/" not in r["href"] for r in rows))
        self.assertTrue(all(r["owner"] for r in rows if r["href"].startswith("/quant")))
        self.assertTrue(all(r["href"].startswith("/scanner#") for r in rows if r["native"]))
        self.assertNotIn("/scanner",W.FRAME_PATHS)
    def test_headers_and_api(self):
        app=FastAPI()
        @app.get("/quant")
        def q():return HTMLResponse("<h1>chart</h1>")
        @app.get("/scanner")
        def s():return HTMLResponse("<h1>scanner</h1>",headers={"X-Frame-Options":"DENY"})
        @app.get("/command")
        def c():return HTMLResponse("<h1>command</h1>",headers={"X-Frame-Options":"DENY"})
        @app.get("/api/live-stream")
        def stream():return Response("data: {}\n\n",media_type="text/event-stream")
        W.install(SimpleNamespace(app=app));client=TestClient(app)
        r=client.get("/api/workspace/modules");self.assertEqual(r.status_code,200);self.assertEqual(r.json()["version"],"hazway-workspace-v1")
        self.assertEqual(client.get("/quant").headers["x-frame-options"],"SAMEORIGIN")
        self.assertEqual(client.get("/quant").headers["content-security-policy"],"frame-ancestors 'self'")
        self.assertEqual(client.get("/scanner").headers["x-frame-options"],"DENY")
        self.assertEqual(client.get("/command").headers["x-frame-options"],"DENY")
        self.assertNotIn("x-frame-options",client.get("/api/live-stream").headers)
        self.assertEqual(client.get("/api/live-stream").text,"data: {}\n\n")

if __name__=="__main__":unittest.main()
