import time, unittest
from unittest import mock
import server


class LiveStream(unittest.TestCase):
    def quote(self, owner, broker=None, state="connected", duka=None, display=True):
        with mock.patch.object(server.BROKER, "quote", broker), mock.patch.object(server.BROKER, "state", state), \
             mock.patch.object(server.FEED, "quote", lambda name: duka), mock.patch.object(server, "broker_display_enabled", lambda: display):
            return server.stream_quote(owner)

    def test_other_markets_stream_to_the_owner_only(self):
        from types import SimpleNamespace as N
        quote = {"mid": 25000.5, "ts": time.time(), "received_at": time.time(), "streaming": True, "tradeable": True}
        scanner = N(src=N(markets={"NAS100": N(source="oanda", quote=quote)}))
        with mock.patch.object(server, "SCANNER", scanner, create=True), mock.patch.object(server, "broker_display_enabled", lambda: True):
            self.assertEqual(server.stream_quote(True, "NAS100")["price"], 25000.5)
            self.assertIsNone(server.stream_quote(False, "NAS100"))
            quote["received_at"] -= 60
            self.assertIsNone(server.stream_quote(True, "NAS100"))

    def test_gold_never_falls_back_to_secondary_stream(self):
        from types import SimpleNamespace as N
        q = {"mid": 3500, "ts": time.time(), "received_at": time.time(), "streaming": True, "tradeable": True}
        scanner = N(src=N(markets={"XAUUSD": N(source="oanda", quote=q)}))
        with mock.patch.object(server, "SCANNER", scanner, create=True):
            self.assertIsNone(self.quote(True, broker=None))
            self.assertIsNone(self.quote(True, self.row(3500), state="connecting"))

    def test_recent_reception_does_not_make_an_old_tick_fresh(self):
        q = self.row(3500, age=60)
        q["received_at"] = time.time()
        self.assertIsNone(self.quote(True, q))
        q = self.row(float("nan"))
        self.assertIsNone(self.quote(True, q))

    def test_secondary_markets_are_oanda_only_and_strictly_fresh(self):
        from types import SimpleNamespace as N
        q = {"mid": 25000, "ts": time.time(), "received_at": time.time(), "streaming": True, "tradeable": True}
        market = N(source="kraken", quote=q)
        scanner = N(src=N(markets={"NAS100": market}))
        with mock.patch.object(server, "SCANNER", scanner, create=True), mock.patch.object(server, "broker_display_enabled", lambda: True):
            self.assertIsNone(server.stream_quote(True, "NAS100"))
            market.source = "oanda"
            q["ts"] -= 60
            self.assertIsNone(server.stream_quote(True, "NAS100"))
        with mock.patch.object(server, "broker_display_enabled", lambda: False):
            self.assertIsNone(server.stream_quote(True, "NAS100"))

    def test_the_stream_sends_each_change_once(self):
        import asyncio, json
        prices = iter([{"sym": "XAUUSD", "price": p, "timestamp": t} for p, t in ((1, 1), (1, 1), (2, 2), (2, 2), (3, 3))])
        async def connected(): return False
        async def read():
            with mock.patch.object(server, "stream_quote", lambda owner, sym: next(prices, {"sym": sym, "price": 3, "timestamp": 3})), \
                 mock.patch.object(server, "broker_authorized", lambda r: False):
                body = (await server.live_stream(mock.Mock(is_disconnected=connected), "XAUUSD,nonsense")).body_iterator
                got = [await body.__anext__() for _ in range(4)]
                await body.aclose()
                return got
        got = asyncio.run(read())
        self.assertEqual([json.loads(x[6:])["price"] for x in got[1:]], [1, 2, 3])

    def row(self, price, age=0):
        return {"price": price, "timestamp": time.time() - age, "received_at": time.time() - age}

    def test_owner_gets_the_broker_price(self):
        self.assertEqual(self.quote(True, self.row(3600.5))["source"], "OANDA")

    def test_public_never_gets_the_licensed_price(self):
        self.assertIsNone(self.quote(False, self.row(3600.5)))

    def test_stale_or_disconnected_prices_are_not_sent(self):
        self.assertIsNone(self.quote(True, self.row(3600.5, age=60)))
        self.assertIsNone(self.quote(True, self.row(3600.5), state="connecting"))


if __name__ == "__main__":
    unittest.main()
