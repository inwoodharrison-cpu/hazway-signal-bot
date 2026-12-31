import json
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from scanner import ask, ask_knowledge as K

class Knowledge(unittest.TestCase):
    def test_project_index_is_bounded_and_no_secrets(self):
        d=K.project("callmic voice")
        self.assertTrue(any(x["file"]=="quant/callmic.js" for x in d["modules"]))
        self.assertLessEqual(len(d["modules"]),8)
        self.assertTrue(all("path" not in x or ".env" not in x["path"] for x in d["modules"]))
        self.assertEqual(d["real_order_permission"],"none")

    def test_platform_index_lists_real_section_destinations(self):
        d=K.project("all sections")
        self.assertEqual(len(d["sections"]),12)
        ids={r["id"]:r["path"] for r in d["sections"]}
        self.assertEqual(ids["auto"],"/scanner#auto")
        self.assertEqual(ids["signal"],"/gold")
        self.assertEqual(ids["orderflow"],"/quant#orderflow")
        self.assertEqual(ids["replay"],"/quant#replay")
        self.assertEqual(ids["jarvis"],"/quant#jarvis")
        self.assertTrue(all(r["path"].startswith("/") and not r["path"].startswith("//") and "/api/" not in r["path"] for r in d["sections"]))
        self.assertNotIn("real money", str(d["sections"]))
        self.assertEqual(d["real_order_permission"],"none")

    def test_exact_bar_no_forming_candle(self):
        bars=[[i*60,2700+i,2701+i,2699+i,2700.5+i,1] for i in range(101)]
        m=SimpleNamespace(bars={1:bars},quote={},source="oanda")
        sc=SimpleNamespace(src=SimpleNamespace(markets={"XAUUSD":m}),digits=lambda s:2)
        d=K.technical(sc,{"market":"XAUUSD","timeframe":1},now=6001)
        self.assertEqual(d["last_bar_t_open_high_low_close"][0],5940)
        self.assertEqual(d["technical"]["bias"],"bullish")
        r=K.technical(sc,{"market":"XAUUSD","timeframe":1,"bar_utc":"1970-01-01T01:40:00+00:00"},now=6001)
        self.assertIsNone(r["bar_t_open_high_low_close"])

    def test_evidence_keeps_proven_and_research_distinct(self):
        v={"lab":{"trials":700,"strategies":[{"name":"Test","train":{"n":500},"unseen":{"n":100},"paper":{"n":1},"proven":False}]}}
        got=K.strategy(v,"test")
        self.assertEqual(got["strategies"][0]["paper"]["n"],1)
        self.assertFalse(got["strategies"][0]["proven"])
        mock_data={"mode":"shadow","variants":{"sdp_test|structural":{"closed":3,"observed":4},"sdp_test2|fixed":{"closed":1,"observed":3}}}
        with patch.object(K.gold_guard,"entry_research_view",return_value=mock_data):
            got=K.gold_research(SimpleNamespace(S=SimpleNamespace(db=None)),{"topic":"entry"},v)
        self.assertEqual(got["variants"][0]["closed"],3)
        self.assertIn("not account P&L",got["note"])

    def test_orderflow_local_read_without_model_or_side_effects(self):
        for q in ("What's the order flow status?","Is the footprint working?","Is server order-flow data live?"):
            self.assertTrue(K.local_orderflow_question(q),q)
        for q in ("What does order flow mean?","Draw a footprint","Show order flow and clear chart","Is order flow bullish?","Tell me if order flow is working then place a trade"):
            self.assertFalse(K.local_orderflow_question(q),q)
        from scanner import orderflow_status as OF
        snapshot={"venue_evidence":{"state":"partial_recent_window","recent":{"receipt_checked_minutes":3,"expected_completed_minutes":60}},
                  "prospective":{"counts":{"frozen":1,"uninspected_cases":2}}}
        sc=SimpleNamespace(S=SimpleNamespace(DB_PATH="synthetic"))
        with patch.object(OF,"cached_summary",return_value=snapshot) as read,patch.object(ask,"ready",return_value=False):
            r=asyncio.run(ask.Asker(sc).ask("Is the footprint working?",[],now=123))
            self.assertTrue(r["ok"]);self.assertEqual(r["model"],"local-read-only")
            self.assertIn("3 of 60",r["text"]);self.assertIn("not OANDA or COMEX",r["text"])
            self.assertIn("not verified",r["text"]);read.assert_called_once_with("synthetic",123000)
        unavailable=K.local_orderflow_answer(SimpleNamespace(S=SimpleNamespace()))
        self.assertIn("unavailable",unavailable)
        self.assertNotIn("0 of 60",unavailable)
        self.assertIn("not verified",unavailable)

    def test_signal_bot_coverage_local_read_only(self):
        from strategies import session_of
        from tests.test_trade_room import service,NOW
        sc=SimpleNamespace(S=service())
        sc.S.agents.SCAN_TIMING={"last":{"at":NOW-1,"signal_session":session_of(NOW),"funnel":{"version":"scan-funnel-v1","armed":0,"detected":0}}}
        q="Which Signal Bot strategies are armed?"
        self.assertTrue(K.local_signal_coverage_question(q))
        self.assertFalse(K.local_signal_coverage_question("Which Signal Bot strategies are armed and buy gold"))
        with patch.object(ask,"ready",return_value=False):
            result=asyncio.run(ask.Asker(sc).ask(q,[],now=NOW))
        self.assertEqual(result["model"],"local-read-only")
        self.assertIn("zero armed strategies",result["text"])
        self.assertIn("Gold Auto",result["text"])

    def test_trade_room_local_answers_and_tool_scope(self):
        from tests.test_trade_room import service,NOW
        sc=SimpleNamespace(S=service())
        q="What's the current AMD stage?"
        self.assertTrue(K.local_trade_room_question(q))
        self.assertTrue(K.local_trade_room_question("What POI are we watching now?"))
        for unsafe in ("Draw the current POI","What is current AMD and buy gold","Open Trade Room","What is an order block?"):
            self.assertFalse(K.local_trade_room_question(unsafe),unsafe)
        with patch.object(ask,"ready",return_value=False):
            result=asyncio.run(ask.Asker(sc).ask(q,[],now=NOW))
        self.assertEqual(result["model"],"local-read-only")
        self.assertIn("AMD:",result["text"])
        self.assertIn("Research only",result["text"])
        context=K.trade_room_context(sc,NOW)
        self.assertEqual(context["state"],"streaming")
        self.assertNotIn("charts",context)
        self.assertIn("scanner",context)
        self.assertEqual(context["poi"]["selected"]["provenance"],"canonical scanner zone")
        self.assertIn("shared_plan",context["targets"])
        self.assertIn("trade_room_context",{t["function"]["name"] for t in ask.TOOLS})
        sc.S.BROKER.snapshot=lambda now:{"fresh":False}
        self.assertIn("unavailable",K.local_trade_room_answer(sc,NOW+3,q))

    def test_native_quote_heatmap_status_and_local_answer_without_model(self):
        for q in ("Is the heatmap working?","Is the OANDA quote liquidity heatmap live?","What's the liquidity heatmap coverage?","How many samples of heatmap data have we collected?"):
            self.assertTrue(K.local_orderflow_question(q),q)
        for q in ("Show me the heatmap","Draw the liquidity heatmap","What is a heatmap?","Is the heatmap bullish?","Is the heatmap working and draw supply zones"):
            self.assertFalse(K.local_orderflow_question(q),q)
        from scanner import orderflow_status as OF
        snapshot={"venue_evidence":{"state":"not_initialized"},"prospective":{"state":"not_initialized"}}
        status={"version":"oanda-quoted-liquidity-v1","state":"observed","sample_count":339,
                "sample_interval_s":5,"history_window_s":2100,"raw":{"price":98765.4321}}
        broker=SimpleNamespace(liquidity_status=lambda stamp:status)
        sc=SimpleNamespace(S=SimpleNamespace(DB_PATH="synthetic",BROKER=broker))
        with patch.object(OF,"cached_summary",return_value=snapshot),patch.object(ask,"ready",return_value=False):
            got=asyncio.run(ask.Asker(sc).ask("Is the heatmap working?",[],now=123))
            data=K.orderflow_status(sc,123)
        self.assertEqual(got["model"],"local-read-only")
        self.assertIn("339 retained samples",got["text"]);self.assertIn("up to 35 minutes",got["text"])
        self.assertIn("not exchange resting orders or executed volume",got["text"])
        self.assertIn("no initialized retained venue evidence",got["text"])
        self.assertNotIn("98765.4321",got["text"]);self.assertNotIn("raw",data["oanda_quoted_liquidity"])
        self.assertNotIn("oanda_quoted_liquidity",snapshot)
        status["state"]="unavailable"
        stale=K.local_orderflow_answer(SimpleNamespace(S=SimpleNamespace(BROKER=broker)),now=123)
        self.assertIn("currently unavailable",stale);self.assertIn("339 retained samples are not a live reading",stale)
        for bad in (True,-1,99999,"339"):
            status["sample_count"]=bad
            self.assertNotIn("sample_count",K.native_heatmap_status(sc,123))
        self.assertEqual(K.native_heatmap_status(SimpleNamespace(S=SimpleNamespace()),123)["state"],"unavailable")

    def test_signal_bot_funnel_local_answer_without_model(self):
        self.assertTrue(K.local_funnel_question("Why isn't the Gold Signal Bot trading?"))
        self.assertFalse(K.local_funnel_question("Why is gold going up?"))
        self.assertFalse(K.local_funnel_question("Why isn't Auto trading?"))
        from scanner import scan_funnel as F
        r={"hours":3,"counts":{"valid_cycles":40,"cycles_no_detected":36,"distinct_detected":3,"distinct_timing_held":1},
           "versioned_stage_counts":{"published":1,"pending":1}}
        sc=SimpleNamespace(S=SimpleNamespace(DB_PATH="fixture"))
        with patch.object(F,"cached_summary",return_value=r),patch.object(ask,"ready",return_value=False):
            got=asyncio.run(ask.Asker(sc).ask("Why isn't the Gold Signal Bot trading?",[],now=123))
        self.assertEqual(got["model"],"local-read-only")
        self.assertIn("36 had no fresh",got["text"])
        self.assertIn("Arming evidence is unavailable",got["text"])
        self.assertIn("1 published receipts and 1 waiting",got["text"])
        self.assertIn("Hazway Auto is separate",got["text"])

    def test_funnel_answer_explains_latest_unarmed_session(self):
        from scanner import scan_funnel as F
        r={"hours":3,"counts":{"valid_cycles":40,"cycles_no_detected":40,"distinct_detected":0,"distinct_timing_held":0},
           "versioned_stage_counts":{"published":0,"pending":0},
           "arming_coverage":{"unarmed_cycles":12,"armed_no_detection":2,
                             "latest_versioned":{"session":"ASIA","armed":0,"detected":0,"age_s":25}}}
        sc=SimpleNamespace(S=SimpleNamespace(DB_PATH="fixture"))
        with patch.object(F,"cached_summary",return_value=r):
            text=K.local_funnel_answer(sc,now=123)
        self.assertTrue(text.startswith("The latest versioned Signal Bot scan (ASIA, 25s ago) recorded zero strategies armed"))
        self.assertIn("2 had armed strategies but no detections",text)
        self.assertIn("Older cycles do not establish arming",text)
        self.assertIn("Hazway Auto is separate",text)

    def test_london_input_and_detector_receipt_local_answer(self):
        self.assertTrue(K.local_funnel_question("Show me the London midpoint input coverage"))
        self.assertFalse(K.local_funnel_question("Is London going bullish?"))
        from scanner import scan_funnel as F
        r={"hours":3,"counts":{"valid_cycles":40,"cycles_no_detected":40,"distinct_detected":0,"distinct_timing_held":0},
           "versioned_stage_counts":{"published":0,"pending":0},
           "arming_coverage":{"unarmed_cycles":12,"armed_no_detection":28,
                             "latest_versioned":{"session":"LONDON","armed":1,"detected":0,"age_s":4}},
           "detector_observation_coverage":{"known_cycles":7,"unknown_cycles":33,
                  "latest":{"counts":{"raw":1,"expired":1,"eligible":0,"entry":98765.4321}}},
           "london_midpoint_input_coverage":{"latest":{"at":1798617000,"coverage":{
                  "state":"aligned_inputs_available","range_aligned_m15":28,"range_expected_m15":28,
                  "london_contiguous_m15":3,"london_due_m15":3,"first_possible_confirmation_at":1798614900,
                  "entry":98765.4321}}}}
        sc=SimpleNamespace(S=SimpleNamespace(DB_PATH="fixture"))
        with patch.object(F,"cached_summary",return_value=r),patch.object(ask,"ready",return_value=False):
            got=asyncio.run(ask.Asker(sc).ask("Show me the London midpoint input coverage",[],now=123))
        self.assertEqual(got["model"],"local-read-only")
        text=got["text"]
        for part in ("1 raw outputs, 1 expired, 0 fresh","repeated historical detections, not missed trades",
                     "7 with evidence, 33 unknown","Asia 28/28 M15 aligned","London 3/3 due M15 contiguous",
                     "not a trade","alignment does not prove a setup"):
            self.assertIn(part,text)
        self.assertNotIn("98765.4321",text)
        r["london_midpoint_input_coverage"]["latest"]["coverage"].update(
            state="london_prefix_input_incomplete",london_contiguous_m15=1)
        self.assertIn("London inputs incomplete", self._funnel_fixture_answer(F,sc,r))
        r["detector_observation_coverage"]["latest"]["counts"]=None
        r["london_midpoint_input_coverage"]["latest"]["coverage"]=None
        unavailable=self._funnel_fixture_answer(F,sc,r)
        self.assertIn("Detailed counts are unavailable",unavailable)
        self.assertIn("London midpoint input coverage is unavailable",unavailable)
        self.assertNotIn("0 raw outputs",unavailable)

    def test_overlap_input_coverage_reports_causal_counts_not_prices(self):
        self.assertTrue(K.local_funnel_question("Show me the overlap zone input coverage"))
        self.assertFalse(K.local_funnel_question("Draw an overlap supply zone"))
        from scanner import scan_funnel as F
        cv={"state":"aligned_inputs_available","zone_state":"first_encounters_without_rejection",
            "session_due_m5":7,"session_contiguous_m5":7,"detector_h1":15,"aligned_detector_h1":15,
            "zone_pool":5,"waiting":3,"broken":1,"touch_no_rejection":1,"rejection_build_held":0,
            "rejection_built":0,"spaced_rejections":0,"risk_cap_rejections":0,"price":98765.4321}
        r={"hours":3,"counts":{"valid_cycles":4,"cycles_no_detected":4,"distinct_detected":0,"distinct_timing_held":0},
           "versioned_stage_counts":{"published":0,"pending":0},
           "overlap_sd_input_coverage":{"version":"overlap-sd-zone-input-v1","latest":{"at":1798632000,"coverage":cv}}}
        sc=SimpleNamespace(S=SimpleNamespace(DB_PATH="fixture"))
        with patch.object(F,"cached_summary",return_value=r),patch.object(ask,"ready",return_value=False):
            got=asyncio.run(ask.Asker(sc).ask("Show me the overlap zone input coverage",[],now=123))
        self.assertEqual(got["model"],"local-read-only")
        for part in ("7/7 due M5 contiguous","15/15 detector H1 buckets aligned","5 zones inspected","3 waiting",
                     "1 first touches without rejection","not a count of unique missed opportunities"):
            self.assertIn(part,got["text"])
        self.assertNotIn("98765.4321",got["text"])
        cv["waiting"]=None
        self.assertIn("Zone encounter evidence is unavailable",self._funnel_fixture_answer(F,sc,r))
        cv["state"]="bad"
        self.assertIn("Overlap S/D input and reaction coverage is unavailable",self._funnel_fixture_answer(F,sc,r))

    def _funnel_fixture_answer(self,F,sc,row):
        with patch.object(F,"cached_summary",return_value=row):
            return K.local_funnel_answer(sc,now=123)

    def test_agent_evidence_tool_separate_current_and_legacy(self):
        import tempfile,sqlite3
        with tempfile.TemporaryDirectory() as directory:
            path=directory+"/test.db"
            with sqlite3.connect(path) as conn:conn.execute("CREATE TABLE unrelated(x)")
            sc=SimpleNamespace(S=SimpleNamespace(db=lambda:sqlite3.connect(path),DESK_TRANSFERS=[]))
            g=K.lookup(sc,"desk_status",{"area":"agent_evidence","role":"listener"},{})
            self.assertEqual(g["role_coverage"]["registered_roles"],25)
            self.assertEqual(g["role_coverage"]["roles_with_current_directional_outcomes"],0)
            self.assertEqual(g["requested_role"]["votes_recorded"],0)
            self.assertIn("not independent",g["role_coverage"]["scope"])

    def test_tools_wired_and_json_is_valid(self):
        names={t["function"]["name"] for t in ask.TOOLS}
        self.assertTrue({"chart_technical","gold_research","strategy_evidence","gold_drivers","desk_status","project_knowledge","orderflow_status"}<=names)
        got=json.loads(ask.Asker(None).look({"function":{"name":"project_knowledge","arguments":json.dumps({"query":"gold research"})}},{}))
        self.assertTrue(got["modules"])
        self.assertEqual(got["real_order_permission"],"none")

if __name__=="__main__":unittest.main()
