"""Stored geometry price-level outcome reporting; no rewrite or live orders."""
import json,sqlite3,datetime as dt,types,unittest
import signal_tracking as T
from paper_v2 import FILL_VERSION
import agents
from unittest.mock import patch

AT=1800000030
BAR=1800000060
NOW=BAR+120

def sample(**kw):
    return dict({"id":1,"received":dt.datetime.fromtimestamp(AT,dt.timezone.utc).isoformat(),"side":"BUY","entry":2000.,"sl":1992.,"tp1":2014.,"tp2":2024.,"risk_pips":80.,"raw":"{}","upd_bar":BAR,"r_out":None,"tracking_version":T.VERSION,"tracking_state":"modelled_transition","status":"TP2","setup":"anything"},**kw)

class Audit(unittest.TestCase):
    def test_tp1_rate_is_separate_and_exact_200(self):
        rows=[sample(id=1,tp1=2020.,tp2=2030.,status="TP1"),
              sample(id=2,tp1=2020.,tp2=2030.,status="BE"),
              sample(id=3,tp1=2020.,tp2=2030.,status="SL"),
              sample(id=4,tp1=2020.,tp2=2030.,status="OPEN"),
              sample(id=5,tp1=2020.,tp2=2030.,status="TP2",tracking_version=T.LEGACY_VERSION),
              sample(id=6,tp1=2014.,tp2=2024.,status="TP2")]
        a=T.tp1_audit(rows,NOW)
        self.assertEqual(a["exact_200"]["hits"],2)
        self.assertEqual(a["exact_200"]["misses"],1)
        self.assertEqual(a["exact_200"]["pending"],1)
        self.assertEqual(a["exact_200"]["unverified"],1)
        self.assertEqual(a["exact_200"]["hit_rate"],.6667)
        self.assertEqual(a["exact_200"]["including_pending_lower_bound"],.5)
        self.assertEqual(a["all_planned"]["hits"],3)
        self.assertEqual(len(a["strategies"]),1)
    def test_stored_plan_not_current_named_config(self):
        r=sample(setup="Hazway SDP 5m (swing 7)")
        self.assertAlmostEqual(T.model_result(r,NOW)[0],2.375-.25/8,places=6)
        r["status"]="BE"
        self.assertAlmostEqual(T.model_result(r,NOW)[0],.875-.25/8,places=6)
        r["status"]="SL"
        self.assertAlmostEqual(T.model_result(r,NOW)[0],-1-.25/8,places=6)
    def test_single_sell_and_time_exit(self):
        r=sample(side="SELL",sl=2008,tp1=1976,tp2=1976,raw=json.dumps({"paper_v2":{"exit":"single"}}))
        self.assertAlmostEqual(T.model_result(r,NOW)[0],3-.25/8,places=6)
        r.update(status="EOD",raw=json.dumps({"paper_v2":{"exit":"eod"}}),r_out=.5)
        self.assertAlmostEqual(T.model_result(r,NOW)[0],.5-.25/8,places=6)
        r["r_out"]=None
        self.assertEqual(T.model_result(r,NOW),(None,"missing_eod_model_r"))
    def test_unclassified_and_pending_same_minute_stop(self):
        for patch_ in ({"tracking_version":None},{"tracking_state":"data_gap"},{"tp2":float("nan")},{"risk_pips":True},{"upd_bar":NOW},{"upd_bar":BAR+1},{"status":"BE","tp1":2024}):
            v,why=T.model_result(sample(**patch_),NOW)
            self.assertIsNone(v);self.assertIsNotNone(why)
        same=sample(status="SL",upd_bar=BAR-60)
        self.assertEqual(T.model_result(same,NOW),(None,"invalid_settlement_clock"))
        same["raw"]=json.dumps({"paper_v2":{"pending":True,"exit":"part"}})
        self.assertEqual(T.model_result(same,NOW),(None,"legacy_pending_fill_basis"))
        same["raw"]=json.dumps({"paper_v2":{"pending":True,"exit":"part"},"pending_fill_version":FILL_VERSION})
        self.assertAlmostEqual(T.model_result(same,NOW)[0],-1-.25/8,places=6)
    def test_summary_and_legacy_display_remain_distinct(self):
        c=sqlite3.connect(":memory:");self.addCleanup(c.close);c.row_factory=sqlite3.Row
        rows=[sample(),sample(id=2,tracking_version=None),sample(id=3,status="EOD",r_out=None,raw=json.dumps({"paper_v2":{"exit":"eod"}}),tp1=2024)]
        c.execute("CREATE TABLE signals(id integer,status text,received text,side text,entry real,sl real,tp1 real,tp2 real,risk_pips real,raw text,upd_bar integer,r_out real,tracking_version text,tracking_state text,setup text)")
        cols=list(rows[0]);c.executemany("INSERT INTO signals("+",".join(cols)+") VALUES("+",".join("?" for _ in cols)+")",[[r[k] for k in cols] for r in rows])
        before=c.total_changes
        a=T.summary(c,NOW)["modeled_result_audit"]
        self.assertEqual((a["current_closed"],a["legacy_closed"],a["classifiable"],a["unclassified"]),(2,1,1,1))
        self.assertAlmostEqual(a["modeled_net_R"],2.3438,places=4)
        with patch.object(T.time,"time",return_value=NOW):
            record=agents.track_record(types.SimpleNamespace(db=lambda:c))
        self.assertEqual(record["closed"],2) # existing all-time legacy report unchanged
        self.assertEqual(record["modeled_result_audit"],a)
        self.assertEqual(c.total_changes,before)

if __name__=="__main__":unittest.main()
