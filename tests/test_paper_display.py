import unittest
from types import SimpleNamespace
from scanner.paper_display import projection
from tests import test_auto_surface_parity as surface
import datetime as dt
import city_desk
import mainframe as F

class ProjectionTests(unittest.TestCase):
    def test_quote_and_mark_independent(self):
        now=10000
        t=dict(opened=9000,source="oanda",side="SELL",live_r=1.375,mark_at=9900,valuation_at=9500)
        market=SimpleNamespace(source="oanda",quote=dict(bid=3200,ask=3201,ts=9999,tradeable=True,streaming=True,received_at=9999))
        p=projection(t,market,now,True)
        self.assertEqual((p["now"],p["quote_basis"],p["mark_status"]),(3201,"ask","stale"))
        self.assertEqual(p["mark_age_s"],500)
        for changed in (dict(ts=10001),dict(ts=9501),dict(tradeable=False),dict(received_at=9970),dict(ask=3199),dict(ask=float("nan"))):
            m=SimpleNamespace(source="oanda",quote={**market.quote,**changed})
            self.assertIsNone(projection(t,m,now,True)["now"])
        self.assertIsNone(projection(t,SimpleNamespace(source="other",quote=market.quote),now,True)["now"])
        self.assertIsNone(projection(t,market,now,False)["now"])
        self.assertEqual(projection({**t,"valuation_at":None},market,now,True)["mark_status"],"unknown_time")
        self.assertEqual(projection({**t,"live_r":None},market,now,True)["mark_status"],"unavailable")

    def test_city_auto_cohort_settlement(self):
        day=dt.datetime(2027,2,1,12,tzinfo=dt.timezone.utc)
        old=day-dt.timedelta(days=2)
        row=dict(id=1,auto_name="Auto",auto_r=1.25,closed_at=day.timestamp(),received=old.isoformat(),
                 status="MANUAL",side="BUY",entry=100,sl=99,tp1=102,tp2=102)
        view=city_desk.game([row],day)
        self.assertEqual(view["week"]["r"],1.25)
        self.assertEqual(view["month"][0]["r"],1.25)

class RouteProjection(surface.CrossSurface):
    def test_route_and_city_stale_mark(self):
        row=next(t for t in F.trades(self.S,True,now=self.now) if t["id"]==self.gold_id)
        self.assertEqual(row["quote_basis"],"ask")
        self.assertAlmostEqual(row["now"],3184.125)
        self.assertEqual(row["mark_status"],"recorded")
        m=self.sc.src.markets["XAUUSD"]
        m.quote["received_at"]=self.now-30
        for role, client in (("owner",self.owner_client),("collab",self.collab_client),("public",self.public_client)):
            snap=client.get("/api/scanner/state").json()
            lv=next(t for t in snap["live"]["trades"] if t["sym"]=="XAUUSD")
            self.assertIsNone(lv.get("now"));self.assertEqual(lv["r"],1.375)
            self.assertEqual(lv["mark_status"],"recorded")
            self.assertEqual(lv["quote_status"],"unavailable" if role=="owner" else "private")
        row=next(t for t in F.trades(self.S,True,now=self.now) if t["id"]==self.gold_id)
        self.assertIsNone(row["now"]);self.assertEqual(row["mark_source"],"recorded_auto_paper")
        self.assertEqual(self.ledger(),self.before)
