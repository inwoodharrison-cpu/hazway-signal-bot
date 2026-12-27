import ast
import datetime as dt
import os
import sqlite3
from pathlib import Path
import types
import unittest
from unittest.mock import patch
from market_feed import FeedManager

ROOT=Path(__file__).resolve().parent.parent

class ReadinessPolicy(unittest.TestCase):
    def test_exclusive_oanda_no_failover(self):
        with patch.dict(os.environ, {"FEED_ORDER":"oanda"}):
            f=FeedManager()
        with patch.object(f,"_provider",return_value=(None,"unavailable")) as provider:
            self.assertIsNone(f.select(100))
            provider.assert_called_once_with("oanda",100)
        self.assertEqual(f.order,["oanda"])
        self.assertIsNone(f.active)
    def test_daily_cap_paper_only(self):
        tree=ast.parse((ROOT/"agents.py").read_text())
        hedge=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="hedge")
        class Weekday(dt.datetime):
            @classmethod
            def now(cls,tz=None):
                return cls(2026,12,15,10,0,tzinfo=tz)
        env=dict(dt=types.SimpleNamespace(datetime=Weekday,timezone=dt.timezone),NEWS={})
        exec(compile(ast.Module(body=[hedge],type_ignores=[]),str(ROOT/"agents.py"),"exec"),env)
        with sqlite3.connect(":memory:") as con:
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, status TEXT, side TEXT, setup TEXT, received TEXT)")
            con.executemany("INSERT INTO signals(status,side,setup,received) VALUES('TP2','SELL','other','2026-12-15T08:00:00+00:00')",[()]*11)
            s=types.SimpleNamespace(SIGNAL_MODE="paper",MAX_SL_PIPS=80,db=lambda:con)
            sig=dict(side="BUY",risk_pips=60,setup="test",tf="5")
            self.assertIsNone(env["hedge"](s,sig,{"max_per_day":10}))
            s.SIGNAL_MODE="live"
            self.assertIn("daily cap",env["hedge"](s,sig,{"max_per_day":10}))
    def test_empty_scan_reports_head(self):
        source=(ROOT/"agents.py").read_text()
        self.assertIn('timing-eligible; monitoring',source)
        ast.parse(source)

if __name__=="__main__":
    unittest.main()
