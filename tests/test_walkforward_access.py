import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, mock_open
import server as S

class WalkForwardAccess(TestCase):
    def test_public_aggregate_no_raw_trades_or_unexpected_market_values(self):
        data={"total":{"R":1.2,"paper_gbp":10120,"entry":999999.99,"scope":{"secret":1}},
              "weeks":[{"week":"2026-12-21","R":1.2,"picks":{"price":999999.99},"sl":999999.99}],
              "trades":[{"entry":999999.99,"sl":999999.99,"tp1":999999.99}],
              "hindsight":{"R":2.3,"raw":999999.99},"meta":{"built":"today","raw":999999.99},
              "raw_quote":999999.99}
        req=SimpleNamespace(cookies={})
        with patch("builtins.open",mock_open(read_data=json.dumps(data))), patch.object(S,"broker_display_enabled",return_value=True),patch.object(S,"broker_authorized",return_value=False):
            result=S.walkforward_get(req)
        value=json.loads(result.body)
        self.assertFalse(value["details_access"])
        self.assertEqual(value["result"]["total"],{"R":1.2,"paper_gbp":10120})
        self.assertEqual(value["result"]["trades"],[])
        self.assertNotIn("999999.99",result.body.decode())
        self.assertEqual(result.headers["vary"],"Cookie")
    def test_owner_can_still_see_details_and_disabled_display_blocks_access(self):
        data={"total":{"R":1},"trades":[{"entry":999999.99}]}
        req=SimpleNamespace(cookies={})
        for enabled in (True,False):
            with patch("builtins.open",mock_open(read_data=json.dumps(data))),patch.object(S,"broker_display_enabled",return_value=enabled),patch.object(S,"broker_authorized",return_value=True):
                value=json.loads(S.walkforward_get(req).body)
            self.assertEqual(value["details_access"],enabled)
            self.assertEqual(value["result"]["trades"],data["trades"] if enabled else [])
