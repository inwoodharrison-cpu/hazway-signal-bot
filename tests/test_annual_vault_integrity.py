import datetime as dt
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import agents
import feeds
import oanda_history as OH
import strategies

UTC=dt.timezone.utc
ASOF=dt.datetime(2026,12,29,12,tzinfo=UTC)

def bar(t,px=2000):
    return dict(time=int(t),open=px,high=px+1,low=px-1,close=px)

class AnnualIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Synthetic unit fixture only: 23 hours per weekday, enough warm-up.
        start=dt.datetime(2025,11,29,tzinfo=UTC)
        end=ASOF.replace(hour=0)
        cls.rows=[]
        t=start
        while t<end:
            if t.weekday()<5:
                cls.rows.extend(bar(t.timestamp()+i*300) for i in range(276))
            t+=dt.timedelta(days=1)

    def run_screen(self,rows,signals,sim=lambda *a:[],lineup=None,fallback=None):
        with patch.object(OH,"gold_5m",return_value=rows), \
             patch.object(feeds,"spot_candles",return_value=fallback), \
             patch.object(strategies,"LINEUP",lineup or {"fixture":(None,{},5)}), \
             patch.object(strategies,"signals",side_effect=signals), \
             patch.object(agents,"sim",side_effect=sim):
            return agents.validate_year(as_of=ASOF)

    def test_final_price_perturbation_does_not_change_earlier_prices(self):
        captures=[]
        def capture(name,cc):
            captures.append((cc[0]["close"],cc[-1]["close"]))
            return []
        a=self.run_screen(self.rows,capture)
        first=captures[:]; captures.clear()
        rows=self.rows[:-1]+[bar(self.rows[-1]["time"],2200)]
        b=self.run_screen(rows,capture)
        self.assertEqual(first[:3],captures[:3])
        self.assertEqual(first[0],(2000,2000))
        self.assertEqual(captures[-1][-1],2200)
        self.assertEqual(a["meta"]["window_start"],b["meta"]["window_start"])
        self.assertEqual(a["meta"]["integrity_version"],OH.ANNUAL_INTEGRITY)
        self.assertTrue(all(x["coverage_ratio"]>=.85 for x in a["meta"]["coverage"].values()))

    def test_partial_year_or_missing_month_cannot_be_called_annual(self):
        with self.assertRaisesRegex(RuntimeError,"coverage unavailable"):
            self.run_screen(self.rows[-22000:],lambda *a:[])
        lo=int(dt.datetime(2026,4,1,tzinfo=UTC).timestamp())
        hi=int(dt.datetime(2026,5,1,tzinfo=UTC).timestamp())
        missing=[x for x in self.rows if not lo<=x["time"]<hi]
        with self.assertRaisesRegex(RuntimeError,"coverage unavailable"):
            self.run_screen(missing,lambda *a:[])
        # Independent fallback dataset is allowed and clearly labelled BID,
        # never stitched to the partial midpoint dataset.
        r=self.run_screen(self.rows[-20000:],lambda *a:[],fallback=self.rows)
        self.assertEqual(r["meta"]["price_basis"],"bid")

    def test_conflicts_incomplete_and_future_rows_are_not_evidence(self):
        t=self.rows[0]["time"]
        self.assertEqual(OH.closed_fives([bar(t),bar(t)],t,t+300),[bar(t)])
        self.assertEqual(OH.closed_fives([bar(t),{**bar(t,2300),"complete":False},bar(t+300)],t,t+300),[bar(t)])
        with self.assertRaisesRegex(ValueError,"conflicting"):
            OH.closed_fives([bar(t),bar(t,2100)],t,t+300)

    def test_error_quarter_cannot_pass_even_with_other_profitable_quarters(self):
        calls=[0]
        def sig(name,cc):
            calls[0]+=1
            if calls[0]==2: raise RuntimeError("synthetic failed detector")
            return [{"time":cc[len(cc)//2+i]["time"]} for i in range(6)]
        r=self.run_screen(self.rows,sig,lambda c,sigs:[(1.0,x["time"]) for x in sigs])
        v=r["strategies"]["fixture"]
        self.assertEqual(v["status"],"incomplete")
        self.assertEqual(v["trades"],18)
        self.assertFalse(v["pass"])
        self.assertEqual([q["status"] for q in v["years"].values()],["ok","error","ok","ok"])
        self.assertIsNone(list(v["years"].values())[1]["R"])

    def test_quarter_tail_and_unsupported_m1_not_scored(self):
        def sig(name,cc):
            if name=="minute": self.fail("M1 strategy supplied only M5 history")
            return [{"time":cc[len(cc)//2]["time"]},{"time":cc[-1]["time"]}]
        def sim(cc,sigs):
            self.assertEqual(len(sigs),1)
            return [(1.0,sigs[0]["time"])]
        r=self.run_screen(self.rows,sig,sim,lineup={"fixture":(None,{},5),"minute":(None,{},1)})
        self.assertEqual(r["strategies"]["fixture"]["trades"],4)
        self.assertTrue(all(q["tail_excluded"]==1 for q in r["strategies"]["fixture"]["years"].values()))
        self.assertEqual(r["strategies"]["minute"]["status"],"incomplete")
        self.assertFalse(r["strategies"]["minute"]["pass"])

    def test_legacy_advisory_is_neutral_existing_gate_unchanged(self):
        old={"meta":{"data":"OANDA monthly rebased"},"strategies":{"fixture":{"pass":True,"sessions":{"ASIA":{"pass":True}}}}}
        with patch.object(agents,"VAULT",old):
            self.assertFalse(agents.vault_ok("fixture","ASIA"))
            self.assertTrue(agents._vault_gate_ok("fixture","ASIA"))
        new={"meta":{"integrity_version":OH.ANNUAL_INTEGRITY},"strategies":{"fixture":{"integrity_version":OH.ANNUAL_INTEGRITY,"status":"complete","pass":True,"sessions":{"ASIA":{"pass":True}}}}}
        with patch.object(agents,"VAULT",new):
            self.assertTrue(agents.vault_ok("fixture","ASIA"))
        with tempfile.TemporaryDirectory() as d:
            S=types.SimpleNamespace(DB_PATH=str(Path(d)/"signals.db"))
            agents._save_annual_vault(S,old,new)
            self.assertEqual(json.loads((Path(d)/"vault_legacy_pre_integrity.json").read_text()),old)
            self.assertEqual(json.loads((Path(d)/"vault_live.json").read_text()),new)

    def test_provider_pagination_conflicting_completed_candle_raises(self):
        now=dt.datetime.now(UTC)
        t=(int((now-dt.timedelta(days=1)).timestamp())//300)*300
        def quote(ts,px):
            return {"time":dt.datetime.fromtimestamp(ts,UTC).isoformat().replace("+00:00","Z"),
                    "complete":True,"mid":{"o":str(px),"h":str(px+1),"l":str(px-1),"c":str(px)},"volume":10}
        pages=iter([{"candles":[quote(t,2000)]},{"candles":[quote(t,2100),quote(t+300,2000)]}])
        with self.assertRaisesRegex(RuntimeError,"conflicting"):
            OH.gold_5m(3,getter=lambda *a:next(pages),cfg={"fixture":True})
