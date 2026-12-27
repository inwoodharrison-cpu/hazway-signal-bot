import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import quant_app


class QuantAppTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        quant_app.install(app)
        self.client = TestClient(app)

    def test_page_and_every_script_it_names_are_served(self):
        page = self.client.get("/quant")
        self.assertEqual(page.status_code, 200)
        import re
        for name in re.findall(r'(?:src|href)="([a-z]+\.(?:js|css))"', page.text):
            self.assertEqual(self.client.get("/quant/" + name).status_code, 200, name)
        for name in ("lib/sdp-levels.txt", "lib/sdp-v7.txt", "worker.js"):
            self.assertEqual(self.client.get("/quant/" + name).status_code, 200, name)

    def test_nothing_outside_the_app_folder_is_served(self):
        for name in ("..%2Fserver.py", "%2E%2E/server.py", "lib/..%2F..%2Fserver.py", "quant_app.py"):
            self.assertNotEqual(self.client.get("/quant/" + name).status_code, 200, name)

    def test_unknown_market_is_refused_without_inventing_prices(self):
        self.assertEqual(self.client.get("/quant/data/NOPE_15.csv").status_code, 404)

    def test_failed_feed_gives_an_error_not_made_up_candles(self):
        with patch.object(quant_app, "_duka", side_effect=RuntimeError("down")), \
             patch.object(quant_app, "_yahoo", side_effect=RuntimeError("down")):
            quant_app.CACHE.clear()
            reply = self.client.get("/quant/data/XAUUSD_15.csv")
        self.assertGreaterEqual(reply.status_code, 400)


if __name__ == "__main__":
    unittest.main()
