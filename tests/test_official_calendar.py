import datetime as dt
import unittest
from official_calendar import *
from desk_accountability import calendar_block
NOW=dt.datetime(2026,7,1,12,tzinfo=UTC)
def vevent(title,when):
    return f"BEGIN:VEVENT\nUID:a\nDTSTART;TZID=US-Eastern:{when}\nSUMMARY:{title}\nEND:VEVENT\n"
class OfficialTests(unittest.TestCase):
    def tearDown(self): STATE.clear()
    def test_bls_timezones_and_whitelist(self):
        body="BEGIN:VCALENDAR\nPRODID:Bureau of Labor Statistics\n"+vevent("Employment Situation","20260702T083000")+vevent("Employment Situation of Veterans","20260703T100000")+vevent("Consumer Price Index","20260714T083000")+"END:VCALENDAR"
        r=parse_bls(body,NOW)
        self.assertEqual(len(r),2); self.assertEqual(r[0]["time"],"2026-07-02T12:30+00:00")
        self.assertEqual(r[0]["actual"],"")
        with self.assertRaises(ValueError): parse_bls(body.replace("US-Eastern","Unknown"),NOW)
    def test_bea_exact_utc(self):
        data={k:{"release_dates":["2026-07-02T12:30:00+00:00","2026-07-31T12:30:00+00:00"]} for k in BEA_MAJOR}
        self.assertEqual(len(parse_bea(data,NOW)),3)
        data["Gross Domestic Product"]["release_dates"]=["2026-07-02T12:30:00"]
        with self.assertRaises(ValueError):parse_bea(data,NOW)
    def test_fed_accessible_columns(self):
        body='<html>Federal Reserve July 2026 Release Date(s):<h4>FOMC Meetings</h4><div class="panel-body"><div class="row"><div class="col-xs-2"><p>2:00 p.m.</p></div><div class="col-xs-7"><p>FOMC Minutes</p></div><div class="col-xs-3"><p>8</p></div></div></div></html>'
        r=parse_fed(body,2026,7,NOW,"https://www.federalreserve.gov/")
        self.assertEqual(r[0]["time"],"2026-07-08T18:00+00:00")
        with self.assertRaises(ValueError):parse_fed(body.replace("2:00 p.m.","TBD"),2026,7,NOW,"url")
    def test_primary_unavailable_never_cleared(self):
        n={"calendar_valid":False,"calendar_source":None,"calendar_at":None,"sources":[]}
        self.assertIsNotNone(calendar_block(n,NOW.timestamp()))
    def test_official_risk_respects_freshness_and_original_gate(self):
        at=NOW.timestamp()
        e={**event(BLS,"Consumer Price Index",NOW+dt.timedelta(minutes=10),"High",URLS[BLS]),"verified_at":at}
        n={"calendar_source":"Forex Factory","calendar_at":NOW.isoformat(),"calendar_valid":True,"sources":["Forex Factory"],"risk_calendar":[],"official_calendar":{"events":[e]}}
        self.assertIn("official USD release",calendar_block(n,at))
        n["official_calendar"]["events"][0]["verified_at"]=at-TTL-1
        self.assertIsNone(calendar_block(n,at))
        n["official_calendar"]["events"][0]["verified_at"]=at+1
        self.assertIsNone(calendar_block(n,at))
    def test_attach_preserves_primary_and_removes_stale(self):
        at=NOW.timestamp(); primary={"title":"Forex Factory event","time":(NOW+dt.timedelta(hours=1)).isoformat()}
        STATE[BLS]={"verified_at":at,"events":[event(BLS,"Employment Situation",NOW+dt.timedelta(minutes=45),"High",URLS[BLS])]}
        n=attach({"city_calendar":[primary],"calendar_valid":True},at)
        self.assertEqual(len(n["city_calendar"]),2)
        n=attach(n,at+TTL+1)
        self.assertEqual(n["city_calendar"],[primary])
        self.assertTrue(n["calendar_valid"])
if __name__=="__main__": unittest.main()
