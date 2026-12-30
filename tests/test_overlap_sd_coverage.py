"""Actual overlap detector traversal diagnostics; no rerun, no price projection."""
import datetime as dt
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import strategies as SG
from scanner import detector_coverage as D
from scanner import scan_funnel as F

START=int(dt.datetime.combine(dt.date(2026,12,30),dt.time(12),D.UK).timestamp())
STAMP=START+2*3600+21

def candles(start=START,end=START+2*3600):
    return [dict(time=t,open=p,high=p+1,low=p-1,close=p)
        for t in range(start-24*3600,end,300) for p in [2020. if t<start else 2000.]]

def zone(known,top,bot,a=2):
    return dict(type="D",known=known,top=top,bot=bot,a=a)

def sample():
    old=START-300
    return [
        zone(old,1900.,1890.),                       # waiting
        zone(old-3600,2015.,2001.),                       # broken
        zone(old-2*3600,2001.,1990.),                       # touch but no rejection
        zone(old-3*3600,1999.5,1995.),                      # valid rejection
        zone(old-4*3600,1999.5,1999.,.1),                    # too small for make()
        zone(old-5*3600,1999.5,1994.),                      # valid but spaced out
        zone(START+3600-300,1900.,1890.),             # newly known, waiting
        zone(old-6*3600,2021.,2018.),             # consumed before overlap
    ]

def actual_trace(c=None):
    c=c if c is not None else candles()
    trace={}
    with patch.object(SG,"_sd_zones",return_value=sample()) as p:
        out=SG.signals(D.OVERLAP,c,"market",diagnostic=trace)
        assert p.call_count==1
        plain=SG.signals(D.OVERLAP,c,"market")
        assert out==plain
    return out,trace

def receipt(coverage=None,armed=D.OVERLAP):
    r={"detected":[],"rejected":[],"session":"OVERLAP","armed":[armed],
       "funnel":{"version":"scan-funnel-v1","mode":"strategy_direct","armed":1,"detected":0,"timing_held":0,
                 "timing_eligible":0,"conflict_held":0,"attempted":0,"published":0,"pending":0,"held_or_error":0},
       "detector_counts_version":D.COUNT_VERSION,"detector_counts":[{"strategy":armed,"raw":1,"duplicate":0,"expired":1,"future":0,"session_excluded":0,"eligible":0}]}
    if coverage is not None:r["overlap_sd_input"]=coverage
    return r

class Overlap(unittest.TestCase):
    def test_actual_traversal_and_no_decision_change(self):
        out,trace=actual_trace()
        self.assertEqual(len(out),1)
        report=D.overlap_input(candles(),STAMP,trace)
        self.assertIsNotNone(report)
        self.assertEqual((report["session_due_m5"],report["session_present_m5"],report["session_contiguous_m5"]),(24,24,24))
        self.assertEqual((report["detector_h1"],report["aligned_detector_h1"]),(26,26))
        self.assertEqual((report["zones_observed"],report["zones_live_at_session_start"],report["zones_new_in_session"],report["zone_pool"]),(8,6,1,7))
        self.assertEqual((report["waiting"],report["broken"],report["touch_no_rejection"],report["rejection_build_held"],report["rejection_built"]),(2,1,1,1,2))
        self.assertEqual((report["spaced_rejections"],report["risk_cap_rejections"]),(1,1))
        self.assertEqual(report["zone_state"],"rejections_survived_detector_cap")
        self.assertEqual(D.valid_overlap_input(report,STAMP),report)
        self.assertNotIn("1999.",json.dumps(report))

    def test_actual_scan_path_reports_one_detector_pass(self):
        import agents
        counts={}
        with patch.object(SG,"_sd_zones",return_value=sample()) as p:
            found=agents.scan_candidates(candles(),None,{"OVERLAP":[D.OVERLAP]},set(),{},set(),STAMP,counts)
            self.assertEqual(p.call_count,1)
        self.assertEqual(found,[]) # the earlier overlap candidate is expired
        self.assertEqual((counts[D.OVERLAP]["raw"],counts[D.OVERLAP]["expired"]),(1,1))
        coverage=counts[D.OVERLAP]["overlap_input"]
        self.assertEqual(coverage["risk_cap_rejections"],1)
        self.assertEqual(D.valid_overlap_input(coverage,STAMP),coverage)

    def test_gapped_and_future_or_duplicate_inputs(self):
        c=candles()
        # Missing due M5 candle, not a no-touch observation or a feed fault.
        c=[x for x in c if x["time"]!=START+3600+300]
        out,trace=actual_trace(c)
        report=D.overlap_input(c,STAMP,trace)
        self.assertEqual((report["state"],report["session_present_m5"],report["session_contiguous_m5"]),("overlap_input_incomplete",23,13))
        self.assertEqual(report["detector_h1"],25)
        self.assertIsNone(D.overlap_input(c+[dict(c[-1])],STAMP,trace))
        self.assertIsNone(D.overlap_input(c+[dict(c[-1],time=START+7200)],STAMP,trace))
        self.assertIsNone(D.overlap_input(c,START-1,trace))

    def test_dst_and_unobserved_zone_pool(self):
        for day in (dt.date(2026,6,30),dt.date(2026,12,30)):
            start=int(dt.datetime.combine(day,dt.time(12),D.UK).timestamp())
            c=candles(start,start+300)
            tr={}
            plain=SG.signals(D.OVERLAP,c)
            self.assertEqual(SG.signals(D.OVERLAP,c,diagnostic=tr),plain)
            r=D.overlap_input(c,start+300,tr)
            self.assertEqual(r["session_due_m5"],1)
            self.assertEqual(r["zone_pool"],0)
            self.assertEqual(r["zone_state"],"no_unconsumed_observed_zones")
            self.assertEqual(D.valid_overlap_input(r,start+300),r)

    def test_corrupt_receipts_unknown_not_zero_and_private_projection(self):
        _,trace=actual_trace()
        good=D.overlap_input(candles(),STAMP,trace)
        self.assertEqual(D.valid_overlap_input(dict(good,secret=99999.876),STAMP),good)
        self.assertIsNone(D.valid_overlap_input(dict(good,zone_pool=999),STAMP))
        self.assertIsNone(D.overlap_input(candles(),STAMP,dict(trace,spaced_times=[START+300])))
        self.assertIsNone(D.overlap_input(candles(),STAMP,dict(trace,zone_events=trace["zone_events"]+[trace["zone_events"][0]])))
        self.assertIsNone(D.valid_overlap_input(dict(good,risk_cap_rejections=999),STAMP))
        self.assertIsNone(D.valid_overlap_input(dict(good,zone_state="invented"),STAMP))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"db.sqlite"
            with sqlite3.connect(path) as con:
                con.execute("CREATE TABLE training_scan_audit(at real primary key,evidence text)")
                for t,r in [(STAMP,receipt(dict(good,secret=99999.876))),
                            (STAMP-1,receipt()),(STAMP-2,receipt(dict(good,zone_pool=9))),
                            (STAMP-3,receipt(good,"another strategy"))]:
                    con.execute("INSERT INTO training_scan_audit VALUES(?,?)",(t,json.dumps(r)))
            result=F.summary(path,STAMP+1)["overlap_sd_input_coverage"]
            self.assertEqual((result["known_cycles"],result["unknown_cycles"]),(1,2))
            self.assertEqual(result["latest"]["coverage"],good)
            self.assertEqual(result["armed_no_detection_zone_states"],{"rejections_survived_detector_cap":1,"unavailable":2})
            self.assertNotIn("99999.876",json.dumps(result))

if __name__=="__main__":unittest.main()
