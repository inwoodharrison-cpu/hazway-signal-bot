import datetime as dt
import asyncio
import json
import tempfile
import sqlite3
import unittest
import os
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from calendar_reliability import normalize, retry_delay, cache_fresh, fetch, previous_news, FF, TE
from desk_accountability import calendar_block, ROLES
from broker_feed import BrokerFeed
from data_reliability import Archive, gap_window, merge_repair
from agent_evidence import report

NOW=dt.datetime(2026,12,16,4,tzinfo=dt.timezone.utc)
def ff_events():
    return [{"date":(NOW+dt.timedelta(hours=i)).isoformat(),"title":f"Event {i}","country":"USD","impact":"High" if i==8 else "Medium"} for i in (2,8,25)]
class Reliability(unittest.TestCase):
    def test_calendar_valid_and_invalid(self):
        self.assertEqual(len(normalize(ff_events(),FF,NOW)),3)
        e=ff_events(); e[1]["date"]="2026-12-16T12:00:00"
        with self.assertRaises(ValueError): normalize(e,FF,NOW)
        with self.assertRaises(ValueError): normalize([],FF,NOW)
        e=ff_events(); e[0]["date"]="2025-01-01T12:00:00+00:00"
        with self.assertRaises(ValueError): normalize(e,FF,NOW)
    def test_quiet_holiday_week_stays_valid_until_the_next_one_is_due(self):
        ny=dt.timezone(dt.timedelta(hours=-5)); at=lambda d,h: dt.datetime(2026,12,d,h,tzinfo=ny)
        week=[{"date":at(d,h).isoformat(),"title":f"{c} {d} {h}","country":c,"impact":"Low"} for d in (20,21,22,23) for h in (19,20) for c in ("AUD","CNY","EUR")]
        week+=[{"date":at(23,8).isoformat(),"title":t,"country":"USD","impact":"High"} for t in ("Core PCE","Final GDP","Claims")]
        week+=[{"date":at(25,8).isoformat(),"title":"Bank Holiday","country":"USD","impact":"Holiday"}]
        for d,h in ((21,9),(25,20),(26,9),(26,23),(27,14)): self.assertEqual(len(normalize(week,FF,at(d,h))),len(week),(d,h))
        for d,h in ((27,15),(27,18),(28,9)):
            with self.assertRaises(ValueError): normalize(week,FF,at(d,h))
        with self.assertRaises(ValueError): normalize(week[:15],FF,at(26,9))
        with self.assertRaises(ValueError): normalize([e for e in week if e["country"]!="USD"],FF,at(26,9))
    def test_backup_and_gate_fail_closed(self):
        items=[{"Country":"United States","Event":f"x{i}","CalendarId":str(i),"Date":(NOW+dt.timedelta(hours=i)).replace(tzinfo=None).isoformat(),"DateSpan":"0","Importance":3} for i in (2,8,25)]
        events=normalize(items,TE,NOW)
        n={"at":NOW.isoformat(),"calendar_at":NOW.isoformat(),"calendar_valid":True,"calendar_source":TE,"sources":[TE],"risk_calendar":events}
        self.assertIsNone(calendar_block(n,NOW.timestamp()))
        n["calendar_at"]=(NOW-dt.timedelta(minutes=16)).isoformat()
        self.assertIsNotNone(calendar_block(n,NOW.timestamp()))
        items[0]["DateSpan"]="1"
        with self.assertRaises(ValueError): normalize(items,TE,NOW)
    def test_retry_and_freshness(self):
        self.assertEqual(retry_delay("1800",NOW),1800)
        self.assertEqual(retry_delay(None,NOW),900)
        self.assertFalse(cache_fresh({"at":(NOW-dt.timedelta(minutes=16)).isoformat(),"source":FF,"events":ff_events()},NOW))
    def test_429_does_not_retry_and_keeps_original_time(self):
        state={"snapshot":{"source":FF,"at":(NOW-dt.timedelta(minutes=2)).isoformat(),"events":normalize(ff_events(),FF,NOW)}}
        count=[]
        def handler(req):
            count.append(str(req.url)); return httpx.Response(429,headers={"Retry-After":"1800"})
        S=SimpleNamespace(_settings_get=lambda k:state)
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                with patch("calendar_reliability.save"),patch.dict(os.environ,{"TRADING_ECONOMICS_API_KEY":""}):
                    a=await fetch(S,c,"https://example.com/calendar",{},NOW)
                    b=await fetch(S,c,"https://example.com/calendar",{},NOW+dt.timedelta(minutes=1))
                    self.assertEqual(a[2],state["snapshot"]["at"])
                    self.assertEqual(b[2],a[2])
                    self.assertEqual(len(count),1)
        asyncio.run(run())
    def test_restart_cache_never_refreshes_timestamp(self):
        at=(NOW-dt.timedelta(minutes=2)).isoformat()
        n={"at":at,"calendar_valid":True,"sources":[FF],"risk_calendar":[],"upcoming":[]}
        S=SimpleNamespace(_settings_get=lambda k:n)
        p=previous_news(S,NOW)
        self.assertEqual(p["calendar_at"],at)
        self.assertEqual(p["at"],at)
        self.assertIsNone(previous_news(S,NOW+dt.timedelta(minutes=14)))
    def test_archive_and_no_raw_public(self):
        with tempfile.TemporaryDirectory() as d:
            a=Archive(d+"/a.sqlite")
            a.capture({"timestamp":NOW.timestamp(),"received_at":NOW.timestamp(),"bid":100,"ask":101},1)
            batch=[a.queue.popleft()]
            # Archive retention is based on host clock; use a current sample.
            import time
            b=list(batch[0]); b[2]=b[3]=time.time()
            self.assertEqual(a.flush([tuple(b)]),1)
            with sqlite3.connect(a.path) as c: self.assertEqual(c.execute("SELECT count(*) FROM ticks").fetchone()[0],1)
            self.assertNotIn("bid",a.status())
    def test_observer_cannot_break_feed(self):
        b=BrokerFeed(); b.audit_capture=lambda *a: (_ for _ in ()).throw(RuntimeError())
        event={"type":"PRICE","instrument":"XAU_USD","status":"tradeable","time":NOW.isoformat(),"bids":[{"price":"100"}],"asks":[{"price":"101"}]}
        self.assertTrue(b.ingest(event,NOW.timestamp()))
        self.assertEqual(b.received,1)
    def test_gap_repair_missing_only(self):
        b=BrokerFeed(); b.history[1]=[{"time":0,"open":100,"high":101,"low":99,"close":100,"complete":True},{"time":120,"open":100,"high":101,"low":99,"close":100,"complete":True}]
        self.assertEqual(gap_window(b.history[1],180,lambda t:True),(60,120))
        def candle(t,complete=True):
            return {"time":dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat(),"mid":{"o":"100","h":"102","l":"99","c":"101"},"complete":complete}
        self.assertEqual(merge_repair(b,{"candles":[candle(0),candle(60),candle(120)]},(60,120),180),1)
        self.assertEqual(b.history[1][0]["close"],100)
        self.assertEqual(b.history_at,{})
    def test_role_assessments_empty(self):
        with sqlite3.connect(":memory:") as c:
            r=report(c); self.assertEqual(len(r["roles"]),len(ROLES))
            self.assertTrue(all(x["agreement_outcomes"]["candidate_mean_R"] is None for x in r["roles"].values()))

if __name__=="__main__": unittest.main()
