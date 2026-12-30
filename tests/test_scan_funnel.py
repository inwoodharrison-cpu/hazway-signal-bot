"""Bounded actual scan coverage, not synthetic fills or unrecorded cycles."""
import json,sqlite3,tempfile,unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
from scanner import scan_funnel as F
NOW=1800000900
candidate={"strat":"Gold","tf":"5","side":"BUY","time":1800000000,"entry":98765.4321}
rejected={"strategy":"Gold","tf":"5","side":"BUY","time":1800000000,"entry":98765.4321}
def audit(state="published"):
    return {"detected":[candidate],"rejected":[],
      "funnel":{"version":"scan-funnel-v1","mode":"strategy_direct","armed":4,"detected":1,"timing_held":0,"timing_eligible":1,"conflict_held":0,
                "attempted":1,"published":int(state=="published"),"pending":int(state=="pending"),"held_or_error":int(state=="held")},
      "detector_counts":[{"strategy":"Gold","recent_expired":[{"side":"SELL","tf":"5","confirmed_at":1800000300,"age_s":170}]}]}
class Funnel(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/"private.sqlite"
    def init(self):
        with sqlite3.connect(self.path) as c:c.execute("CREATE TABLE training_scan_audit(at real primary key,evidence text)")
    def add(self,age,d):
        with sqlite3.connect(self.path) as c:c.execute("INSERT INTO training_scan_audit VALUES(?,?)",(NOW-age,json.dumps(d)))
    def test_absent_does_not_create_and_empty_table_not_no_candidates(self):
        self.assertIsNone(F.summary(self.path,NOW)["counts"]);self.assertFalse(self.path.exists())
        self.init();r=F.summary(self.path,NOW)
        self.assertEqual(r["state"],"no_recorded_cycles");self.assertIsNone(r["versioned_stage_counts"])
    def test_actual_pending_not_trade_dedup_legacy_coverage(self):
        self.init();self.add(10,audit("pending"));self.add(20,audit("published"))
        self.add(30,{"detected":[candidate],"rejected":[rejected]})
        self.add(40,{"detected":[],"rejected":[]})
        self.add(50,{"detected":[candidate],"rejected":[],"funnel":{"version":"scan-funnel-v1","mode":"strategy_direct"}})
        self.add(60,{"detected":[]})
        self.add(F.HOURS*3600+1,audit())
        r=F.summary(self.path,NOW);c=r["counts"];s=r["versioned_stage_counts"]
        self.assertEqual((c["stored_cycles"],c["legacy_cycles"],c["versioned_cycles"],c["invalid_versioned_cycles"],c["malformed_cycles"]),(6,2,2,1,1))
        self.assertEqual((c["distinct_detected"],c["distinct_timing_held"],c["cycles_no_detected"]),(1,1,1))
        self.assertEqual((s["attempted"],s["pending"],s["published"],s["held_or_error"]),(2,1,1,0))
        self.assertEqual((c["distinct_near_expiry_180"],c["distinct_near_expiry_300"]),(1,1))
        raw=json.dumps(r);self.assertNotIn("98765.4321",raw);self.assertNotIn("private.sqlite",raw)
    def test_arming_distinguishes_no_strategies_from_no_setup(self):
        self.init()
        def empty(session,armed):
            r=audit();r["session"]=session;r["detected"]=[]
            r["funnel"].update(armed=armed,detected=0,timing_eligible=0,attempted=0,published=0)
            return r
        self.add(1,{"session":"ASIA","armed":[],"detected":[],"rejected":[]}) # cannot infer arming
        self.add(2,empty("ASIA",0))
        self.add(3,empty("LONDON",1))
        self.add(4,empty("NEW YORK",0))
        self.add(5,dict(audit(),session="OVERLAP"))
        boundary=audit();boundary["session"]="ASIA";boundary["funnel"]["armed"]=0
        self.add(6,boundary)
        self.add(7,empty("private arbitrary text",1))
        bad=empty("ASIA",0);bad["funnel"]["attempted"]=2;self.add(8,bad)
        out=F.summary(self.path,NOW);a=out["arming_coverage"]
        self.assertEqual(out["counts"]["versioned_cycles"],6)
        self.assertEqual(out["counts"]["legacy_cycles"],1)
        self.assertEqual(out["counts"]["invalid_versioned_cycles"],1)
        self.assertEqual((a["unarmed_cycles"],a["armed_cycles"],a["unarmed_no_detection"],a["armed_no_detection"]),(3,3,2,2))
        self.assertEqual((a["unarmed_detected"],a["armed_detected"]),(1,1))
        self.assertEqual(a["latest_versioned"],{"at":NOW-2,"age_s":2,"session":"ASIA","armed":0,"detected":0,"mode":"strategy_direct","state":"unarmed_no_detection"})
        self.assertEqual(a["by_session"]["ASIA"]["unarmed_cycles"],2)
        self.assertEqual(a["by_session"]["UNKNOWN"]["armed_no_detection"],1)
        self.assertNotIn("private arbitrary text",json.dumps(out))
    def test_only_legacy_never_supplies_arming(self):
        self.init();self.add(2,{"session":"ASIA","armed":[],"detected":[],"rejected":[]})
        self.assertIsNone(F.summary(self.path,NOW)["arming_coverage"])

    def test_public_funnel_route_aggregate_only(self):
        import server
        from fastapi.testclient import TestClient
        self.init()
        r=audit();r["session"]="ASIA";r["detected"]=[];r["funnel"].update(armed=0,detected=0,timing_eligible=0,attempted=0,published=0)
        self.add(10,r)
        with patch.object(server,"DB_PATH",str(self.path)),patch.object(F,"cached_summary",side_effect=lambda p:F.summary(p,NOW)):
            response=TestClient(server.app).get("/api/desk/scan-funnel")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertEqual(response.json()["arming_coverage"]["latest_versioned"]["armed"],0)
        self.assertNotIn("private.sqlite",response.text)
        self.assertNotIn("98765.4321",response.text)

    def test_bounds_and_unknown_version(self):
        self.init();self.add(10,audit());self.add(11,audit())
        with patch.object(F,"MAX_ROWS",1):
            c=F.summary(self.path,NOW)["counts"];self.assertEqual(c["uninspected_cycles"],1)
        with patch.object(F,"MAX_INSPECT_BYTES",1):
            self.assertEqual(F.summary(self.path,NOW)["counts"]["uninspected_cycles"],2)
class ConfigurationEpoch(unittest.TestCase):
    BUILD="a"*40
    def state(self):
        import strategies as SG
        S=SimpleNamespace(SIGNAL_MODE="paper",ZONE_PCT=.25,MAX_SL_PIPS=100)
        name="London breakout 15m (midpoint stop)"
        armed={s:[] for s in SG.SESSIONS};armed["LONDON"]=[name]
        st={"entry_mode":{name:"market"},"min_score":8,"max_per_day":None}
        return S,st,SG,armed

    def test_reproducible_policy_and_source_change(self):
        from scanner import config_epoch as E
        S,st,SG,armed=self.state()
        with patch.dict("os.environ",{"HAZWAY_CORE":"1","HAZWAY_FOCUS":"1","HAZWAY_STRATEGY_DIRECT":"1"}):
            a=E.stamp(S,st,SG,armed,build=self.BUILD)
            self.assertTrue(E.valid_stamp(a))
            self.assertEqual(a,E.stamp(S,{**st,"quote":98765.4321,"clock":123,"min_score":999},SG,armed,build=self.BUILD))
            self.assertNotEqual(a,E.stamp(S,st,SG,armed,build="b"*40))
            self.assertNotEqual(a,E.stamp(S,st,SG,{**armed,"LONDON":[]},build=self.BUILD))
            S.ZONE_PCT=.30
            self.assertNotEqual(a,E.stamp(S,st,SG,armed,build=self.BUILD))
            S.ZONE_PCT=.25
            with patch.dict("os.environ",{"HAZWAY_FOCUS":"0"}):
                self.assertNotEqual(a,E.stamp(S,st,SG,armed,build=self.BUILD))
            self.assertIsNone(E.stamp(S,st,SG,armed,build="dev"))
            self.assertEqual(S.SIGNAL_MODE,"paper")

    def test_first_receipt_immutable_and_old_unknown(self):
        from scanner import config_epoch as E
        import strategy_direct as SD
        con=sqlite3.connect(":memory:");self.addCleanup(con.close)
        S=SimpleNamespace(db=lambda:con)
        a={"version":E.VERSION,"id":"a"*64};b={"version":E.VERSION,"id":"b"*64}
        sig=dict(candidate,_scan_config_epoch=a)
        SD.record(S,sig,"rejected","held")
        SD.record(S,dict(sig,_scan_config_epoch=b),"rejected","held again",first_receipt_epoch=b,receipt_epoch_changed=False)
        row=json.loads(con.execute("SELECT evidence FROM strategy_direct_cases").fetchone()[0])
        self.assertEqual(row["first_receipt_epoch"],a)
        self.assertTrue(row["receipt_epoch_changed"])
        old=dict(candidate,time=candidate["time"]-300)
        SD.record(S,old,"rejected","legacy")
        SD.record(S,dict(old,_scan_config_epoch=b),"rejected","later")
        rows=[json.loads(x[0]) for x in con.execute("SELECT evidence FROM strategy_direct_cases ORDER BY confirmed_at")]
        self.assertNotIn("first_receipt_epoch",rows[0])
        self.assertNotIn("receipt_epoch_changed",rows[0])

    def test_aggregate_endpoint_known_unknown_and_changed(self):
        import server
        from fastapi.testclient import TestClient
        from scanner import config_epoch as E
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"private.sqlite"
            with sqlite3.connect(path) as c:
                c.execute("CREATE TABLE training_scan_audit(at real primary key,evidence text)")
                for i,epoch in enumerate([None,"a"*64,"b"*64,"malformed"]):
                    row=audit()
                    if epoch is not None:row["config_epoch"]={"version":E.VERSION,"id":epoch,"secret":98765.4321}
                    c.execute("INSERT INTO training_scan_audit VALUES(?,?)",(NOW-i-1,json.dumps(row)))
            with patch.object(server,"DB_PATH",str(path)),patch.object(F,"cached_summary",side_effect=lambda p:F.summary(p,NOW)):
                reply=TestClient(server.app).get("/api/desk/scan-funnel")
            self.assertEqual(reply.status_code,200)
            e=reply.json()["config_epoch_coverage"]
            self.assertEqual((e["known_cycles"],e["unknown_cycles"],e["distinct_epochs"]),(2,2,2))
            self.assertIsNone(e["latest_epoch"])
            self.assertNotIn("98765.4321",reply.text)
            self.assertNotIn("secret",reply.text)

if __name__=="__main__":unittest.main()
