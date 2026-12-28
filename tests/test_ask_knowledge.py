import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from scanner import ask, ask_knowledge as K

class Knowledge(unittest.TestCase):
    def test_project_index_is_bounded_and_no_secrets(self):
        d=K.project("callmic voice")
        self.assertTrue(any(x["file"]=="quant/callmic.js" for x in d["modules"]))
        self.assertLessEqual(len(d["modules"]),8)
        self.assertTrue(all("path" not in x or ".env" not in x["path"] for x in d["modules"]))
        self.assertEqual(d["real_order_permission"],"none")

    def test_exact_bar_no_forming_candle(self):
        bars=[[i*60,2700+i,2701+i,2699+i,2700.5+i,1] for i in range(101)]
        m=SimpleNamespace(bars={1:bars},quote={})
        sc=SimpleNamespace(src=SimpleNamespace(markets={"XAUUSD":m}),digits=lambda s:2)
        d=K.technical(sc,{"market":"XAUUSD","timeframe":1},now=6001)
        self.assertEqual(d["last_bar_t_open_high_low_close"][0],5940)
        self.assertEqual(d["technical"]["bias"],"bullish")
        r=K.technical(sc,{"market":"XAUUSD","timeframe":1,"bar_utc":"1970-01-01T01:40:00+00:00"},now=6001)
        self.assertIsNone(r["bar_t_open_high_low_close"])

    def test_evidence_keeps_proven_and_research_distinct(self):
        v={"lab":{"trials":700,"strategies":[{"name":"Test","train":{"n":500},"unseen":{"n":100},"paper":{"n":1},"proven":False}]}}
        got=K.strategy(v,"test")
        self.assertEqual(got["strategies"][0]["paper"]["n"],1)
        self.assertFalse(got["strategies"][0]["proven"])
        mock_data={"mode":"shadow","variants":{"sdp_test|structural":{"closed":3,"observed":4},"sdp_test2|fixed":{"closed":1,"observed":3}}}
        with patch.object(K.gold_guard,"entry_research_view",return_value=mock_data):
            got=K.gold_research(SimpleNamespace(S=SimpleNamespace(db=None)),{"topic":"entry"},v)
        self.assertEqual(got["variants"][0]["closed"],3)
        self.assertIn("not account P&L",got["note"])

    def test_tools_wired_and_json_is_valid(self):
        names={t["function"]["name"] for t in ask.TOOLS}
        self.assertTrue({"chart_technical","gold_research","strategy_evidence","gold_drivers","desk_status","project_knowledge"}<=names)
        got=json.loads(ask.Asker(None).look({"function":{"name":"project_knowledge","arguments":json.dumps({"query":"gold research"})}},{}))
        self.assertTrue(got["modules"])
        self.assertEqual(got["real_order_permission"],"none")

if __name__=="__main__":unittest.main()
