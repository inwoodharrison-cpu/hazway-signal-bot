import json,sqlite3,unittest
from unittest.mock import patch
from scanner import target_study as T

AT=1798686600
def bar(t,o=3500.,hi=3502.,lo=3499.,c=3501.):
    return dict(time=t,open=o,high=hi,low=lo,close=c,complete=True)
def sig():
    return dict(strat="Fixture zone",tf="1",side="BUY",time=AT-60,entry=3500.,sl=3492.,tp1=3516.,tp2=3524.,risk_pips=80)
def quote():
    return dict(provider="oanda",streaming=True,timestamp=AT+2,bid=3499.85,ask=3500.15)
def planned():
    s=sig();return {**s,"quality_policy":{}}
def prep():
    with patch.object(T.Q,"plan",return_value=(planned(),{"state":"passed"})):
        return T.prepare([sig()],[],quote(),AT+3)[0]

class ProspectiveTarget(unittest.TestCase):
    def test_candidate_needs_actual_fresh_quote_not_historical_reconstruction(self):
        with patch.object(T.Q,"plan",return_value=(planned(),{})):
            self.assertEqual(T.prepare([sig()],[],{},AT+3)[0][1]["phase"],"held")
            self.assertEqual(T.prepare([sig()],[],quote(),AT+76)[0][1]["phase"],"held")
            key,s=prep()
            self.assertEqual(s["phase"],"awaiting_entry")
            self.assertEqual(s["first"],AT+60)
            self.assertFalse(s["armed_for_publication"])
            self.assertEqual(s["cap_pips"],100)
    def test_entry_waits_for_next_closed_minute_and_dedup(self):
        key,s=prep();c=sqlite3.connect(":memory:");T.save(c,[(key,s)],AT+3)
        T.save(c,[(key,s)],AT+4)
        T.advance(c,[bar(AT)],AT+60)
        state=json.loads(c.execute("SELECT state FROM prospective_target_cases").fetchone()[0])
        self.assertNotIn("entered",state)
        T.advance(c,[bar(AT),bar(AT+60)],AT+120)
        state=json.loads(c.execute("SELECT state FROM prospective_target_cases").fetchone()[0])
        self.assertTrue(state["entered"])
        self.assertEqual(state["entry_at"],AT+60)
        self.assertEqual(set(state["variants"]),{"baseline","100","110","120","130"})
        report=T.report(c,AT+120);self.assertEqual(report["candidates"],1)
        self.assertEqual(report["entered"],1)
        self.assertNotIn("entry",json.dumps(report["groups"]))
    def test_stop_first_and_gap_unknown(self):
        _,s=prep()
        first=s["first"];x=T.advance_state(s,{first:bar(first,3500,3535,3489,3500)},first+60)
        self.assertEqual(x["phase"],"finished")
        self.assertTrue(all(v["status"].startswith("SL") and not v["tp1_hit"] for v in x["variants"].values()))
        _,s=prep();first=s["first"]
        x=T.advance_state(s,{first:bar(first)},first+60)
        x=T.advance_state(x,{first+120:bar(first+120)},first+180)
        self.assertEqual(x["phase"],"finished")
        self.assertTrue(all(v["status"]=="data_gap_unknown" for v in x["variants"].values()))
    def test_target_hit_banks_partial_while_runner_breaks_even(self):
        _,s=prep();first=s["first"]
        x=T.advance_state(s,{first:bar(first,3500,3511,3499.5,3510)},first+60)
        v=x["variants"]["100"]
        self.assertTrue(v["tp1_hit"])
        self.assertEqual(v["status"],"BE")
        self.assertAlmostEqual(v["net_R"],.4*10/x["risk"],places=5)
        self.assertFalse(x["variants"]["130"]["tp1_hit"])
    def test_wide_only_if_all_four_align(self):
        with patch.object(T.Q,"plan",return_value=(None,{"reason":"requires more than 100 pips"})),patch("timeframe_review.review",return_value={"strict_shadow_eligible":False}):
            self.assertEqual(T.prepare([sig()],[],quote(),AT+3)[0][1]["phase"],"held")
        with patch.object(T.Q,"plan",return_value=(None,{"reason":"requires more than 100 pips"})),patch.object(T.Q,"research_plan",return_value=(planned(),{})),patch("timeframe_review.review",return_value={"strict_shadow_eligible":True}):
            s=T.prepare([sig()],[],quote(),AT+3)[0][1]
            self.assertEqual(s["cap_pips"],200)
            self.assertEqual(s["alignment"],"four_timeframes_aligned")
if __name__=="__main__":unittest.main()
