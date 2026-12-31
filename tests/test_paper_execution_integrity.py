"""Synthetic-only checks of Auto paper chronologies and published exit contracts."""
import datetime as dt
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from scanner import book as B

def ts(y,m,d,h=0,minute=0):
    return int(dt.datetime(y,m,d,h,minute,tzinfo=dt.timezone.utc).timestamp())

def row(at, low=3998):
    return (at,4000,4003,low,4001,10)

def trade(at, opened=None):
    return dict(sym="XAUUSD",side="BUY",entry=4000,stop=3993,target=4014,
                spread=.2,opened=at if opened is None else opened,last_bar=at,live_r=0.,
                close_by=at+10*86400)

def quote(at,p=4001):
    return dict(bid=p,ask=p+.2,ts=at,tradeable=True)

class PaperExecutionIntegrity(unittest.TestCase):
    def test_missing_candle_blocks_later_quote_until_backfill(self):
        at=ts(2026,12,30,12)
        t=trade(at); current=at+1805
        result=B.paper_step(t,[row(at+900)],quote(current,4015),current,require_contiguous=True)
        self.assertEqual(result[:4],("OPEN",None,None,at))
        self.assertEqual(t["paper_gap_at"],at)
        result=B.paper_step(t,[row(at,3990),row(at+900)],quote(current,4015),current,require_contiguous=True)
        self.assertEqual(result[0],"STOP")
        self.assertEqual(result[1],3993)

    def test_opened_mid_bar_and_recent_close_are_not_gaps(self):
        at=ts(2026,12,30,12); t=trade(at,at+180)
        t["last_bar"]=at+180
        now=at+601
        self.assertEqual(B.paper_step(t,[],quote(now,3992),now,require_contiguous=True)[0],"STOP")
        t=trade(at,at+180); t["last_bar"]=at+180
        self.assertEqual(B.paper_step(t,[],quote(at+1802,3992),at+1802,require_contiguous=True)[0],"STOP")

    def test_daily_reopen_bucket_is_partial_but_required(self):
        # NY regular close 16:59 = 21:59 UTC; reopen 18:05 = 23:05 UTC.
        close=ts(2026,12,28,21,45); reopen=ts(2026,12,28,23)
        t=trade(close)
        bars=[row(close),row(reopen)]
        result=B.paper_step(t,bars,None,reopen+900,require_contiguous=True)
        self.assertEqual(result[3],reopen+900)
        self.assertNotIn("paper_gap_at",t)
        t=trade(close)
        result=B.paper_step(t,[row(close),row(reopen+900)],None,reopen+1800,require_contiguous=True)
        self.assertEqual(result[3],close+900); self.assertEqual(t["paper_gap_at"],reopen)

    def test_holiday_weekend_skip_only_scheduled_closed(self):
        close=ts(2026,12,24,18,30); reopen=ts(2026,12,27,23)
        t=trade(close)
        result=B.paper_step(t,[row(close),row(reopen)],None,reopen+900,require_contiguous=True)
        self.assertEqual(result[3],reopen+900)
        self.assertNotIn("paper_gap_at",t)
        t=trade(close)
        B.paper_step(t,[row(reopen)],None,reopen+900,require_contiguous=True)
        self.assertEqual(t["paper_gap_at"],close)

    def test_partial_fill_not_committed_over_missing_history(self):
        at=ts(2026,12,30,12)
        with tempfile.TemporaryDirectory() as d:
            def db():
                con=sqlite3.connect(d+"/paper.db")
                con.row_factory=sqlite3.Row
                return con
            B.init(db)
            card=dict(sym="XAUUSD",side="BUY",origin="gold",source="oanda",strength=80,spread=.2,
                      plan=dict(tag="TEST",entry=4000,stop=3993,target=4014,rr=2,level=4000))
            t=B.open_paper(db,card,at,return_record=True)
            self.assertIn("TP1 4007.00 (25%)",B.paper_entry_alert(t,2))
            self.assertIn("TP4 4028.00 (25%)",B.paper_entry_alert(t,2))
            self.assertIn("BE after TP1",B.paper_entry_alert(t,2))
            now=at+1801
            m=SimpleNamespace(source="oanda",quote=quote(now,4030),bars={15:[row(at+900)]})
            self.assertEqual(B.track_paper(db,{"XAUUSD":m},now),[])
            self.assertEqual(B.rows(db,"SELECT * FROM scanner_paper_partial"),[])
            m.bars={15:[row(at,3990),row(at+900)]}
            self.assertEqual(B.track_paper(db,{"XAUUSD":m},now)[0]["status"],"STOP")

    def test_dst_week_latch_resumes_at_local_midnight(self):
        for d in (dt.datetime(2026,3,25,12,tzinfo=B.UK),dt.datetime(2026,10,21,12,tzinfo=B.UK)):
            monday=B.london(B.next_monday(d.timestamp()))
            self.assertEqual((monday.weekday(),monday.hour,monday.minute),(0,0,0))

if __name__=="__main__":
    unittest.main()
