"""Non-executing synthetic lifecycle acceptance against explicit source plans."""
import datetime as dt
import json
import unittest
from unittest.mock import patch
from scanner import book as B
from scanner import paper_plan_contract as P
from scanner import demo_plan_lifecycle as D
import signal_tracking as S

START=1798614000
NOW=START-1
def auto(profile=B.GOLD_PARTIAL_PROFILE,**extra):
    row={"sym":"XAUUSD","origin":"gold","source":"oanda","status":"OPEN","side":"BUY","entry":2000.,"stop":1992.,
         "target":2040.,"partial_at":START-120,"partial_profile":profile,"partial_be":1.0,"partial_tiers":0.0,
         "opened":START-121,"close_by":START+3600,"trail":None,"lock":None,"manual_target":None,"best":None,"mark_at":NOW-1}
    row.update(extra);return row
def signal(mode="part",**extra):
    row={"symbol":"XAUUSD","status":"OPEN","side":"BUY","entry":2000.,"sl":1992.,"tp1":2016.,"tp2":2040.,
         "raw":json.dumps({"paper_v2":{"exit":mode}}),"received":dt.datetime.fromtimestamp(START-60,dt.timezone.utc).isoformat(),
         "tracking_version":S.VERSION,"be80_bar":None}
    row.update(extra);return row
def q(offset,price):return {"kind":"quote","at":START+offset,"price":str(price)}
def bar(offset,o,h,l,c):return dict(kind="bar",at=START+offset,open=str(o),high=str(h),low=str(l),close=str(c))
def run(p,events,now,total="0.04"):
    return D.replay(p,total=total,minimum="0.01",maximum="10",step="0.01",start=START,now=START+now,events=events)

class Lifecycle(unittest.TestCase):
    def test_auto_ohlc_target_is_not_partial_quote_is_and_duplicate(self):
        p=P.auto_plan(auto(),now=NOW)
        r=run(p,[bar(0,2000,2032,1999,2002)],900)
        self.assertEqual((r["state"],r["remaining_steps"]),("pending",4))
        a=q(901,2017);r=run(p,[bar(0,2000,2032,1999,2002),a,a,q(902,2000)],902)
        self.assertEqual((r["state"],r["reason"],r["duplicates_ignored"]),("completed","stop",1))
        self.assertEqual([e["kind"] for e in r["events"]],["target","target","stop"])
        self.assertEqual([e["step_units"] for e in r["events"]],[1,1,2])
        self.assertEqual([e["price"] for e in r["events"]],["2008","2016","2000"])
        self.assertEqual(B.stop_now(auto(partial_tiers=2.)),float(r["stop"]))
        self.assertEqual(r["remaining_steps"],0)
        self.assertFalse(r["activation"])

    def test_auto_gap_stop_no_bar_target_inference(self):
        p=P.auto_plan(auto(),now=NOW)
        b=bar(0,1988,2032,1987,2001)
        r=run(p,[b],900)
        self.assertEqual(r["reason"],"stop")
        self.assertEqual(r["events"],[{"kind":"stop","at":START+900,"price":"1988","step_units":4}])
        row=auto(last_bar=START,spread=0,live_r=0)
        actual=B.paper_step(row,[(START,1988,2032,1987,2001)],None,START+900,executable_bars=True)
        self.assertEqual((actual[0],actual[1]),("STOP",1988))

    def test_auto_old_profile_and_sell_exact_targets(self):
        row=auto(B.GOLD_PARTIAL_PROFILE_OLD,side="SELL",stop=2008.)
        p=P.auto_plan(row,now=NOW)
        r=run(p,[q(1,1970)],1,total="0.05")
        self.assertEqual(r["reason"],"targets")
        self.assertEqual([e["step_units"] for e in r["events"]],[2,2,1])
        self.assertEqual([float(e["price"]) for e in r["events"]],[t["price"] for t in B.partial_info(row)["targets"]])

    def test_signal_stop_first_and_tp2_compared_to_tracker(self):
        row=signal();p=P.signal_plan(row,now=NOW,be80_enabled=False)
        for b,expected in [(bar(0,2000,2040,1990,2002),"SL"),(bar(0,2000,2040,1999,2002),"TP2")]:
            r=run(p,[b],60,total="0.02")
            actual={"time":b["at"],**{k:float(b[k]) for k in ("open","high","low","close")}}
            initial={"time":START-60,"open":2000.,"high":2001.,"low":1999.,"close":2000.}
            with patch("agents.trading_bar",return_value=True),patch.object(S,"be80_on",return_value=False):
                self.assertEqual(S.evaluate(row,[initial,actual],START+60)["status"],expected)
            self.assertEqual(r["reason"],"stop" if expected=="SL" else "targets")
            self.assertEqual(sum(x["step_units"] for x in r["events"]),2)

    def test_signal_be_next_bar_not_same_bar(self):
        p=P.signal_plan(signal(),now=NOW,be80_enabled=False)
        bars=[bar(0,2000,2017,1999,2000),bar(60,2000,2002,1999,2001)]
        r=run(p,bars,120,total="0.02")
        self.assertEqual([e["kind"] for e in r["events"]],["target","stop"])
        self.assertEqual(r["events"][-1]["price"],"2000")
        self.assertEqual(r["reason"],"stop")

    def test_deadline_autoflow_uses_first_open_and_signal_eod(self):
        p=P.auto_plan(auto(close_by=START+900),now=NOW)
        r=run(p,[bar(0,2000,2001,1999,2000),bar(900,2003,2010,2001,2004)],1800)
        self.assertEqual(r["reason"],"deadline")
        self.assertEqual(r["events"][0]["price"],"2003")
        row=auto(close_by=START+900,last_bar=START,spread=0,live_r=0)
        actual=B.paper_step(row,[(START,2000,2001,1999,2000),(START+900,2003,2010,2001,2004)],None,START+1800,executable_bars=True)
        self.assertEqual((actual[0],actual[1]),("TIME",2003))
        s=P.signal_plan(signal("eod",tp1=2040.),now=NOW,be80_enabled=False)
        # Replay only last synthetic minute before the actual described deadline.
        end=int(s["deadline"]["at"]);start=end-60
        b=dict(kind="bar",at=start,open="2000",high="2001",low="1999",close="2001")
        r=D.replay(s,total="0.01",minimum="0.01",maximum="10",step="0.01",start=start,now=end,events=[b])
        self.assertEqual(r["reason"],"deadline")
        self.assertEqual(r["events"][0]["price"],"2001")

    def test_terminal_prefix_invariance_and_malformed_pending_prefix(self):
        p=P.auto_plan(auto(),now=NOW)
        events=[q(1,2033)]
        r=run(p,events,100)
        self.assertEqual(r["reason"],"targets")
        # Irrelevant unused suffix even if malformed or future; corrections
        # to consumed evidence need an explicitly corrected replay.
        self.assertEqual(run(p,events+[None,q(100000,2000),q(1,1900)],100),r)
        pending=run(p,[q(1,2009),{"kind":"quote","at":2,"price":"NaN"}],2)
        self.assertEqual(pending["state"],"unresolved")
        self.assertEqual(len(pending["events"]),1)
        self.assertEqual(pending["remaining_steps"],3)
        # Cannot infer a deadline close over an omitted completed bucket.
        deadline=P.auto_plan(auto(close_by=START+900),now=NOW)
        self.assertEqual(run(deadline,[bar(900,2003,2010,2001,2004)],1800)["reason"],"missing_completed_bar")

    def test_missing_future_duplicate_and_incompatible_fail_closed(self):
        p=P.auto_plan(auto(),now=NOW)
        self.assertEqual(run(p,[q(901,2020)],901)["reason"],"missing_completed_bar")
        self.assertEqual(run(p,[q(1,2001),q(1,2002)],1)["reason"],"conflicting_duplicate")
        self.assertEqual(run(p,[bar(0,2000,2002,1999,2001)],899)["reason"],"unclosed_or_future_event")
        self.assertEqual(run(p,[],900)["state"],"unresolved")
        self.assertEqual(run(p,[q(1,2020)],1,total="0.01")["state"],"rejected")
        runner=P.auto_plan(auto(B.GOLD_RUN_PROFILE),now=NOW)
        self.assertEqual(run(runner,[],1)["state"],"rejected")
        p["trail"]={"mode":"distance","distance":"1"}
        self.assertEqual(run(p,[],1)["state"],"rejected")

if __name__=="__main__":unittest.main()
