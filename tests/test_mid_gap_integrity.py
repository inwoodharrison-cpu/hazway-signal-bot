import asyncio
import datetime as dt
import json
import sqlite3
import unittest
from unittest.mock import patch

import gap_fill as G
import paper_v2 as V
import signal_tracking as T

BASE=int(dt.datetime(2027,1,12,10,tzinfo=dt.timezone.utc).timestamp())
HOLE=BASE+600
NOW=BASE+3600
def bar(t,p=4000.,**kw):
    return dict(time=t,open=p,high=p+.5,low=p-.5,close=p,**kw)
def signal(**kw):
    return {**dict(received=dt.datetime.fromtimestamp(BASE+10,dt.timezone.utc).isoformat(),status="OPEN",
                    side="BUY",entry=4000.,sl=3990.,tp1=4020.,tp2=4030.,tracking_version=T.VERSION,upd_bar=None,
                    risk_pips=100.,raw="{}"),**kw}
def pending(side="BUY"):
    sign=1 if side=="BUY" else -1
    return dict(side=side,entry=4000.,sl=4000.-sign*10,paper_v2={"cancel_level":4000.+sign*20})
def fill_bar(t,side="BUY"):
    return bar(t,3999.8 if side=="BUY" else 4000.2)

class MIDGap(unittest.TestCase):
    def setUp(self):
        G._bars.clear();G._settled.clear();G._seen.clear();G._conflicts.clear();G._last_try=0
        self.addCleanup(self.setUp_cleanup)
    def setUp_cleanup(self):
        G._bars.clear();G._settled.clear();G._seen.clear();G._conflicts.clear();G._last_try=0
    def request(self,rows,now=NOW):
        return asyncio.run(G.fill(HOLE,now,fetch=lambda a,b:rows))
    def test_fetch_native_mid_and_preserves_invalid_row_presence(self):
        payload=[{"time":str(HOLE),"mid":{"o":"4000","h":"4001","l":"3999","c":"4000"},"complete":True},
                 {"time":str(HOLE+60),"mid":{},"complete":True},
                 {"time":str(HOLE+120),"mid":{"o":"4000"},"complete":False}]
        with patch("oanda_data.raw",return_value=payload) as get:
            rows=G._fetch(BASE,NOW)
        get.assert_called_once_with("XAU_USD","M1",BASE,NOW,price="M")
        self.assertEqual(rows[0]["open"],"4000")
        self.assertIsNone(rows[1]["open"]);self.assertFalse(rows[2]["complete"])
    def test_conflicting_fetch_never_settles_and_cannot_resurrect(self):
        truth=[bar(t) for t in range(BASE-600,NOW,60) if t!=HOLE]
        self.assertTrue(self.request(truth+[bar(HOLE,3980),bar(HOLE,4000)]))
        self.assertNotIn(HOLE,G.settled())
        self.assertNotIn(HOLE,{b["time"] for b in G.merged(truth,NOW)})
        self.assertEqual(T.evaluate(signal(),G.merged(truth,NOW),NOW,G.settled()),{"state":"data_gap","missing_minute":HOLE})
        self.assertTrue(self.request(truth+[bar(HOLE,3980)],NOW+G.RETRY_S))
        self.assertNotIn(HOLE,{b["time"] for b in G.merged(truth,NOW+G.RETRY_S)})
        self.assertNotIn(HOLE,G.settled())
    def test_live_rows_revoke_absence_and_same_basis_conflict_quarantined(self):
        truth=[bar(t) for t in range(BASE-600,NOW,60) if t!=HOLE]
        self.assertTrue(self.request(truth));self.assertIn(HOLE,G.settled())
        live=truth+[bar(HOLE,3980)]
        self.assertIn(HOLE,{b["time"] for b in G.merged(live,NOW)})
        self.assertNotIn(HOLE,G.settled())
        self.assertTrue(self.request(truth+[bar(HOLE,4000)],NOW+G.RETRY_S))
        self.assertNotIn(HOLE,{b["time"] for b in G.merged(live,NOW+G.RETRY_S)})
        self.assertNotIn(HOLE,G.settled())
    def test_returned_invalid_or_incomplete_is_not_absence(self):
        truth=[bar(t) for t in range(BASE-600,NOW,60) if t!=HOLE]
        self.assertTrue(self.request(truth+[{"time":HOLE,"complete":True}]))
        self.assertNotIn(HOLE,G.settled())
        self.assertTrue(self.request(truth,NOW+G.RETRY_S))
        self.assertNotIn(HOLE,G.settled())
        self.assertTrue(self.request(truth+[bar(HOLE,3980)],NOW+2*G.RETRY_S))
        self.assertEqual(T.evaluate(signal(),G.merged(truth,NOW+2*G.RETRY_S),NOW+2*G.RETRY_S,G.settled())["status"],"SL")
    def test_duplicate_live_conflict_with_no_repair_is_gap(self):
        rows=[bar(t) for t in range(BASE-600,NOW,60) if t!=HOLE]
        merged=G.merged(rows+[bar(HOLE),bar(HOLE,3990)],NOW)
        self.assertNotIn(HOLE,{b["time"] for b in merged})
        self.assertNotIn(HOLE,G.settled())
    def test_no_extra_repair_requests_within_throttle(self):
        fetch=unittest.mock.Mock(return_value=[bar(HOLE)])
        self.assertTrue(asyncio.run(G.fill(HOLE,NOW,fetch)))
        self.assertFalse(asyncio.run(G.fill(HOLE,NOW+1,fetch)))
        self.assertEqual(fetch.call_count,1)

class PendingIntegrity(unittest.TestCase):
    def test_missing_first_or_intervening_candle_cannot_fill_or_cancel(self):
        for side in ("BUY","SELL"):
            s=pending(side)
            self.assertEqual(V.scan_fill([fill_bar(BASE+60,side)],s,BASE,now=BASE+120),("data_gap",BASE))
            no=bar(BASE,4002 if side=="BUY" else 3998)
            self.assertEqual(V.scan_fill([no,fill_bar(BASE+120,side)],s,BASE,now=BASE+180),("data_gap",BASE+60))
            seq=[no,{**no,"time":BASE+60},fill_bar(BASE+120,side)]
            self.assertEqual(V.scan_fill(seq,s,BASE,now=BASE+180),("filled",BASE+120))
    def test_future_incomplete_and_conflicting_closed_rows_not_fills(self):
        s=pending();first=bar(BASE,4002)
        hit=fill_bar(BASE+60)
        self.assertEqual(V.scan_fill([first,hit],s,BASE,now=BASE+119),("waiting",None))
        self.assertEqual(V.scan_fill([first,{**hit,"complete":False}],s,BASE,now=BASE+120),("data_gap",BASE+60))
        self.assertEqual(V.scan_fill([first,hit,bar(BASE+60,4002)],s,BASE,now=BASE+120),("data_gap",BASE+60))
        self.assertEqual(V.scan_fill([first,hit,hit],s,BASE,now=BASE+120),("filled",BASE+60))
    def test_only_full_window_proves_expiry(self):
        s=pending();seq=[bar(t,4002) for t in range(BASE,BASE+V.PULLBACK_WINDOW,60)]
        self.assertEqual(V.scan_fill(seq,s,BASE,now=BASE+V.PULLBACK_WINDOW),("cancel","limit order expired after an hour"))
        self.assertEqual(V.scan_fill(seq[:-1],s,BASE,now=BASE+V.PULLBACK_WINDOW+300),("data_gap",BASE+V.PULLBACK_WINDOW-60))

class VersionIntegrity(unittest.TestCase):
    def test_v1_partial_resumes_cursor_but_not_current_proof(self):
        row=signal(status="TP1",tracking_version=T.LEGACY_VERSION,upd_bar=BASE+120)
        out=T.evaluate(row,[bar(BASE+180,4000),bar(BASE+240,4050)],BASE+300)
        self.assertEqual((out["status"],out["bar"]),("BE",BASE+180))
        self.assertEqual(T.transition_version(row),T.CONTINUATION_VERSION)
        self.assertEqual(T.evaluate({**row,"tracking_version":T.CONTINUATION_VERSION},[bar(BASE+180,4000)],BASE+240)["status"],"BE")
        settled={**row,"status":"BE","tracking_version":T.CONTINUATION_VERSION,"tracking_state":"modelled_transition","upd_bar":BASE+180}
        self.assertEqual(T.model_result(settled,BASE+240),(None,"legacy"))
    def test_legacy_pending_and_be_prefix_not_current(self):
        raw=json.dumps({"paper_v2":{"pending":True}})
        self.assertEqual(T.transition_version(signal(tracking_version=None,raw=raw)),T.CONTINUATION_VERSION)
        raw=json.dumps({"paper_v2":{"pending":True},"pending_fill_version":V.FILL_VERSION})
        self.assertEqual(T.transition_version(signal(tracking_version=None,raw=raw)),T.VERSION)
        self.assertEqual(T.transition_version(signal(tracking_version=None,be80_bar=BASE+120)),T.CONTINUATION_VERSION)
        self.assertEqual(T.transition_version(signal(tracking_version=T.VERSION,be80_bar=BASE+120)),T.VERSION)
    def test_old_closed_records_remain_explicit_unknown_basis(self):
        con=sqlite3.connect(":memory:");self.addCleanup(con.close);con.row_factory=sqlite3.Row
        con.execute("CREATE TABLE signals(id INTEGER,status TEXT,received TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,risk_pips REAL,raw TEXT,upd_bar INTEGER,r_out REAL,tracking_version TEXT,tracking_state TEXT)")
        s=signal(status="TP2",upd_bar=BASE+120)
        for i,v in enumerate((T.LEGACY_VERSION,T.CONTINUATION_VERSION,T.VERSION),1):
            con.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(i,s["status"],s["received"],s["side"],s["entry"],s["sl"],s["tp1"],s["tp2"],s["risk_pips"],s["raw"],s["upd_bar"],None,v,"modelled_transition"))
        before=con.total_changes
        a=T.summary(con,BASE+240)["modeled_result_audit"]
        self.assertEqual((a["current_closed"],a["legacy_closed"],a["v1_unknown_basis_closed"],a["legacy_prefix_continuation_closed"],a["classifiable"]),(1,2,1,1,1))
        self.assertEqual(con.total_changes,before)

if __name__=="__main__":unittest.main()
