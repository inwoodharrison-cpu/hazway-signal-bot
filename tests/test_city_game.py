import unittest
import city_desk as C


def row(i, status, **extra):
    return {"id": i, "status": status, "side": "BUY", "entry": 4000.0, "sl": 3991.0, "tp1": 4018.0,
            "tp2": 4027.0, "setup": "x", **extra}


class Game(unittest.TestCase):
    def test_totals_and_open_trade(self):
        g = C.game([row(4, "OPEN", be80_bar=123), row(3, "SL"), row(2, "BE0"), row(1, "TP2")])
        self.assertEqual((g["closed"], g["wins"], g["r"]), (3, 1, 1.5))
        self.assertEqual(g["trades"][0]["id"], 4)
        self.assertTrue(g["trades"][0]["risk_free"])

    def test_empty(self):
        self.assertEqual(C.game([]), {"closed": 0, "wins": 0, "r": 0, "trades": []})


if __name__ == "__main__":
    unittest.main()
