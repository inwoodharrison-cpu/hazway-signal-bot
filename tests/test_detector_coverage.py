"""Bounded report-only detector observation and timestamp coverage tests."""
import datetime as dt
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from scanner import detector_coverage as D
from scanner import scan_funnel as F

def session(day=dt.date(2026,12,30)):
    start=int(dt.datetime.combine(day,dt.time(0),D.UK).timestamp())
    finish=int(dt.datetime.combine(day,dt.time(7),D.UK).timestamp())
    return start,finish

def rows(a,b):
    return [{"time":t,"entry":98765.4321} for t in range(a,b,D.M5)]

def count_row(raw=7):
    return {"strategy":D.LONDON,"raw":raw,"expired":5,"duplicate":1,"future":0,
            "session_excluded":1,"eligible":0,"recent_expired":[]}

def receipt(coverage=None,counts=None,versioned=True):
    out={"detected":[],"rejected":[],"session":"LONDON","armed":[D.LONDON],
      "funnel":{"version":"scan-funnel-v1","mode":"strategy_direct","armed":1,"detected":0,
                  "timing_held":0,"timing_eligible":0,"conflict_held":0,"attempted":0,
                  "published":0,"pending":0,"held_or_error":0},
      "detector_counts":[count_row() if counts is None else counts]}
    if versioned:out["detector_counts_version"]=D.COUNT_VERSION
    if coverage is not None:out["london_midpoint_input"]=coverage
    return out

class InputProof(unittest.TestCase):
    def test_only_due_closed_bar_constituents_and_first_confirmation(self):
        a,b=session()
        future=rows(a,b+4*D.M15)
        waiting=D.london_input(future,b+D.M15-1)
        self.assertEqual((waiting["range_expected_m15"],waiting["range_aligned_m15"],
                          waiting["london_due_m15"],waiting["london_contiguous_m15"],waiting["state"]),
                         (28,28,0,0,"waiting_first_london_close"))
        self.assertEqual(waiting["first_possible_confirmation_at"],b+D.M15)
        due=D.london_input(rows(a,b),b+D.M15)
        self.assertEqual((due["london_due_m15"],due["london_contiguous_m15"],due["state"]),
                         (1,0,"london_prefix_input_incomplete"))
        complete=D.london_input(future,b+2*D.M15)
        self.assertEqual((complete["london_due_m15"],complete["london_contiguous_m15"],complete["state"]),
                         (2,2,"aligned_inputs_available"))
        self.assertNotIn("98765.4321",json.dumps(complete))
        self.assertEqual(D.valid_input(complete,b+2*D.M15),complete)

    def test_missing_duplicate_off_grid_and_prefix_gap(self):
        a,b=session(); full=rows(a,b+3*D.M15);stamp=b+3*D.M15
        for bad in (full[1:],full+[dict(full[5])],full[:5]+[dict(full[5],time=full[5]["time"]+60)]+full[6:]):
            c=D.london_input(bad,stamp)
            self.assertEqual((c["range_aligned_m15"],c["state"]),(27,"range_input_incomplete"))
        # Full first London bar, absent constituent in second, full third
        n=(b-a)//D.M5+D.M15//D.M5
        c=D.london_input(full[:n]+full[n+1:],stamp)
        self.assertEqual((c["london_due_m15"],c["london_contiguous_m15"],c["state"]),
                         (3,1,"london_prefix_input_incomplete"))

    def test_dst_counts_and_elapsed_cutoff(self):
        for day,expected in [(dt.date(2026,3,29),24),(dt.date(2026,6,30),28),(dt.date(2026,10,25),32)]:
            a,b=session(day);stamp=b+4*3600
            c=D.london_input(rows(a,b+4*3600),stamp)
            self.assertEqual((c["range_expected_m15"],c["range_aligned_m15"],
                              c["london_due_m15"],c["london_contiguous_m15"],c["state"]),
                             (expected,expected,12,12,"window_elapsed"))
            self.assertTrue(c["window_elapsed"])
            self.assertEqual(D.valid_input(c,stamp),c)

    def test_unavailable_and_malformed_receipt_projection(self):
        a,b=session();stamp=b+D.M15
        self.assertIsNone(D.london_input(rows(a,b),b-1))
        self.assertIsNone(D.london_input([None],stamp))
        c=D.london_input(rows(a,b+D.M15),stamp)
        self.assertEqual(D.valid_input(dict(c,secret=98765.4321),stamp),c)
        self.assertIsNone(D.valid_input(dict(c,london_due_m15=999),stamp))
        self.assertIsNone(D.valid_input(dict(c,state="fake"),stamp))
        self.assertIsNone(D.valid_input(None,stamp))

    def test_active_counts_only_and_unknown_legacy(self):
        r=receipt();r["detector_counts"].append(dict(count_row(),strategy="other",raw=99999))
        self.assertEqual(D.active_counts(r,D.active_names(r,1))["raw"],7)
        self.assertIsNone(D.active_counts(r,D.active_names(r,2)))
        self.assertIsNone(D.active_counts(receipt(versioned=False),{D.LONDON}))
        self.assertIsNone(D.active_counts(receipt(counts=count_row(8)),{D.LONDON}))
        r["detector_counts"].append(count_row())
        self.assertIsNone(D.active_counts(r,{D.LONDON}))

class AggregateProof(unittest.TestCase):
    def test_new_and_legacy_receipts_unknown_and_bounded_private_fields(self):
        a,b=session(); now=b+2*D.M15+20
        stamp=b+2*D.M15+10; good=D.london_input(rows(a,b+2*D.M15),stamp)
        bad=D.london_input(rows(a+300,b+2*D.M15),stamp-1)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"private.sqlite"
            with sqlite3.connect(path) as con:
                con.execute("CREATE TABLE training_scan_audit(at real primary key,evidence text)")
                for t,r in [(stamp,receipt(dict(good,secret=98765.4321))),
                            (stamp-1,receipt(bad)),
                            (stamp-2,receipt(versioned=False)),
                            (stamp-3,receipt(dict(good,london_due_m15=999),count_row(8)))]:
                    con.execute("INSERT INTO training_scan_audit VALUES(?,?)",(t,json.dumps(r)))
            out=F.summary(path,now)
            obs=out["detector_observation_coverage"]
            self.assertEqual((obs["known_cycles"],obs["unknown_cycles"]),(2,2))
            self.assertEqual((obs["candidate_cycle_counts"]["raw"],obs["candidate_cycle_counts"]["expired"]),(14,10))
            latest=out["london_midpoint_input_coverage"]
            self.assertEqual((latest["known_cycles"],latest["unknown_cycles"]),(2,2))
            self.assertEqual(latest["armed_no_detection_states"],
                             {"aligned_inputs_available":1,"range_input_incomplete":1,"unavailable":2})
            self.assertEqual(latest["latest"]["coverage"],good)
            self.assertEqual(out["arming_coverage"]["armed_no_detection"],4)
            raw=json.dumps(out)
            self.assertNotIn("98765.4321",raw);self.assertNotIn("private.sqlite",raw)
            self.assertNotIn("secret",raw)

if __name__=="__main__":unittest.main()
