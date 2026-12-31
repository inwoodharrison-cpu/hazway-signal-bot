"""Production audit logic, tested without contacting the deployed service."""
import copy
import unittest
from tools import platform_health_audit as A
from strategies import session_of

STAMP=1798704000
class AuditTests(unittest.TestCase):
    def fixture(self):
        rows={p:{"status":200,"html":True} for p in A.PAGES}
        rows.update({p:{"status":200,"data":{}} for p in A.STATUS})
        rows.update({p:{"status":v[0]} for p,v in A.OWNER_GATES.items()})
        def put(p,**x): rows[p]["data"]=x
        put("/health",ok=True,build="abc",signal_mode="paper",db_persistent=True,db_path=None,faults=[],
            feed={"scanner_live":False,"auto_live":False,"ea_allow_real_default":False,"gold_quote":{"age_s":1}})
        put("/api/workspace/modules",modules=list(A.MODULES))
        put("/api/scanner/state",ready=True,error=False,auto_live=False,gold_mode=True,ts=STAMP,
            session={"open":True,"label":"GOLD OPEN · "+session_of(STAMP)},
            signal_coverage={"state":"armed","session":session_of(STAMP),"sampled_at":STAMP,"armed":1,"detected":0})
        put("/api/desk/feed",feed={"active":"oanda","active_for_s":900},quote_status="STREAMING",scanner={"candles_age_s":12})
        put("/api/desk/candidates",publication=False,activation=False,count=5,last_due_receipt={"checkpoint":STAMP-120,"due":5,"checked":5,"errors":0,"checked_ids":list("abcde")})
        put("/api/desk/roles",roles={"listener":{"worker":"feed","worker_state":"running"}},total=1,registered_worker_loops=1)
        put("/api/desk/push-status",subscribed_devices=1)
        put("/api/desk/orderflow-status",live_source_validation="not_verified")
        return rows

    def test_healthy_paper_desk_does_not_equate_zero_detected_to_failure(self):
        out=A.evaluate(self.fixture(),now=STAMP,expected_build="abc")
        self.assertFalse(out["failures"],out)
        self.assertIn("no failures",out["state"])
        self.assertTrue(any("order flow" in w for w in out["warnings"]))
        self.assertTrue(any("Phone display" in w for w in out["warnings"]))

    def test_actual_failures_reported(self):
        x=self.fixture()
        x["/health"]["data"]["feed"]["auto_live"]=True
        x["/api/desk/feed"]["data"]["quote_status"]="STALE"
        x["/api/desk/candidates"]["data"]["last_due_receipt"]["checked_ids"]=["a","a"]
        x["/api/replay/days"]["status"]=200
        x["/api/desk/intelligence"]["data"]={"quote":{"price":3137.125},"risk":{"spread_usd":.35}}
        out=A.evaluate(x,now=STAMP,expected_build="wrong")
        for word in ("Paper-only","streaming","receipt IDs","owner gate","Unexpected deployed","private quote","owner-only spread"):
            self.assertTrue(any(word in f for f in out["failures"]),out)

    def test_market_closed_and_new_restart_not_mislabeled_data_failure(self):
        x=self.fixture()
        x["/api/scanner/state"]["data"].update(ready=False,session={"open":False,"label":"GOLD CLOSED"})
        x["/api/desk/feed"]["data"]["quote_status"]="MARKET CLOSED"
        x["/api/desk/candidates"]["data"]["last_due_receipt"]=None
        self.assertFalse(A.evaluate(x,now=STAMP)["failures"])
        x=self.fixture()
        x["/api/desk/feed"]["data"]["feed"]["active_for_s"]=90
        x["/api/desk/candidates"]["data"]["last_due_receipt"]=None
        out=A.evaluate(x,now=STAMP)
        self.assertFalse(out["failures"])
        self.assertTrue(any("receipt yet" in w for w in out["warnings"]))
