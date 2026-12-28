"""Collab mode: another trader can watch signals and the risk panel. Approve and control stay with the owner."""
import hashlib
import os
import sqlite3
import tempfile
import time
import unittest

from scanner import book as B
from scanner import collab

NOW = 1798038120.0


class Memory:
    def __init__(self):
        self.f = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
    def __call__(self):
        c = sqlite3.connect(self.f); c.row_factory = sqlite3.Row; return c
    def close(self):
        os.unlink(self.f)


class Module(unittest.TestCase):
    def setUp(self):
        self.db = Memory(); collab.init(self.db); B.init(self.db)
    def tearDown(self): self.db.close()

    def test_invite_is_hashed_one_use_and_owner_wins(self):
        got = collab.invite(self.db, "Alex", NOW)
        self.assertEqual(got["path"], "/scanner/join")
        self.assertGreaterEqual(len(got["code"]), 16)
        with self.db() as con:
            stored = con.execute("SELECT code_hash FROM scanner_collab_invite").fetchone()[0]
        self.assertEqual(stored, hashlib.sha256(got["code"].encode()).hexdigest())
        self.assertIsNone(collab.accept(self.db, "nope", NOW))
        self.assertIsNone(collab.accept(self.db, got["code"], NOW + collab.INVITE_TTL + 1))
        sess = collab.accept(self.db, got["code"], NOW)
        self.assertIsNotNone(sess); self.assertEqual(sess["label"], "Alex")
        self.assertIsNone(collab.accept(self.db, got["code"], NOW + 1))
        self.assertTrue(collab.session_ok(self.db, sess["token"], NOW))
        self.assertEqual(collab.role(True, sess["token"], self.db, NOW), "owner")
        self.assertEqual(collab.role(False, sess["token"], self.db, NOW), "collab")
        self.assertEqual(collab.role(False, "", self.db, NOW), "public")
        listing = collab.listing(self.db, NOW)
        self.assertEqual(listing["watching"][0]["label"], "Alex")
        self.assertTrue(collab.revoke(self.db, listing["watching"][0]["id"], NOW))
        self.assertIsNone(collab.session_ok(self.db, sess["token"], NOW))


from tests.test_scanner import Service


class Routes(unittest.TestCase):
    H = {"x-hazway-request": "1"}

    def setUp(self):
        self.host = Service("test_scan_and_privacy")
        self.host.setUp()
        self.addCleanup(self.host.tearDown)
        self.sc, self.news = self.host.sc, self.host.news

    def client(self):
        return self.host.client()

    def waiting(self, **k):
        return self.host.waiting(**k)

    def owner(self):
        c = self.client(); c.cookies.set("ok", "1"); return c

    def test_public_stays_blind_collab_sees_signals_not_approve(self):
        self.sc.compute(NOW, self.news)
        pub, own, watch = self.sc.view(False), self.sc.view(True), self.sc.view(False, role="collab")
        self.assertNotIn("px", pub["longs"][0]); self.assertNotIn("px", watch["longs"][0]); self.assertIn("px", own["longs"][0])
        self.assertEqual(watch["role"], "collab"); self.assertFalse(watch["private"]); self.assertFalse(watch["can"]["approve"]); self.assertFalse(watch["can"]["control"])
        self.assertTrue(own["can"]["approve"]); self.assertTrue(own["can"]["invite"])
        self.assertIn("paper", watch); self.assertIn("rules", watch); self.assertNotIn("mt5", watch)
        iid = self.waiting()
        watch = self.sc.view(False, role="collab")
        self.assertTrue(watch["ideas"]); self.assertNotIn("id", watch["ideas"][0]); self.assertNotIn("px", watch["ideas"][0])
        self.assertEqual(self.sc.view(True)["ideas"][0]["id"], iid)

    def test_invite_join_and_owner_only_commands(self):
        self.sc.compute(NOW, self.news)
        H = self.H
        self.assertEqual(self.client().get("/scanner/join").status_code, 200)
        self.assertEqual(self.client().post("/api/scanner/collab/invite", json={"label": "Sam"}, headers=H).status_code, 401)
        own = self.owner()
        self.assertEqual(own.post("/api/scanner/collab/invite", json={"label": "Sam"}).status_code, 403)
        inv = own.post("/api/scanner/collab/invite", json={"label": "Sam"}, headers=H).json()
        self.assertTrue(inv["ok"]); self.assertIn("code", inv)
        guest = self.client()
        joined = guest.post("/scanner/join", data={"code": inv["code"]}, follow_redirects=False)
        self.assertEqual(joined.status_code, 303)
        token = joined.cookies.get(collab.COOKIE)
        self.assertTrue(token)
        guest.cookies.set(collab.COOKIE, token)
        st = guest.get("/api/scanner/state").json()
        self.assertEqual(st["role"], "collab"); self.assertNotIn("px", st["longs"][0]); self.assertIn("paper", st); self.assertNotIn("mt5", st)
        self.assertFalse(st["can"]["approve"]); self.assertEqual(guest.post("/api/scanner/decide", json={"id": "x", "answer": "yes"}, headers=H).status_code, 401)
        self.assertEqual(guest.post("/api/scanner/control", json={"bot": "scanner", "cmd": "pause"}, headers=H).status_code, 401)
        self.assertEqual(guest.post("/api/scanner/kill", json={"on": True}, headers=H).status_code, 401)
        self.assertEqual(guest.post("/api/scanner/collab/invite", json={"label": "x"}, headers=H).status_code, 401)
        both = self.client(); both.cookies.set("ok", "1"); both.cookies.set(collab.COOKIE, token)
        self.assertEqual(both.get("/api/scanner/state").json()["role"], "owner")
        sid = own.get("/api/scanner/state").json()["collab"]["watching"][0]["id"]
        self.assertTrue(own.post("/api/scanner/collab/revoke", json={"id": sid}, headers=H).json()["ok"])
        self.assertEqual(guest.get("/api/scanner/state").json()["role"], "public")
        self.assertNotIn("px", guest.get("/api/scanner/state").json()["longs"][0])


if __name__ == "__main__":
    unittest.main()
