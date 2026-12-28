"""Static checks and sizing examples; not a substitute for MetaEditor/real-tick testing."""
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
import unittest

SRC=(Path(__file__).resolve().parents[1]/"mt5/Hazway_Gold_Demo_v110.mq5").read_text()

def floor(v,s):
    return (v/s).to_integral_value(rounding=ROUND_FLOOR)*s

def sized(equity,risk_per_lot,step,minimum):
    d=Decimal
    size=floor(d(equity)*d(".01")/d(risk_per_lot),d(step))
    return size if size>=d(minimum) else d(0)

class DemoContract(unittest.TestCase):
    def test_hard_demo_fence_and_isolation(self):
        self.assertNotIn("InpAllowRealAccount",SRC)
        for func in ("int OnInit()", "void OnTick()", "void OnTimer()"):
            self.assertIn("ACCOUNT_TRADE_MODE_DEMO",SRC.split(func,1)[1][:300])
        self.assertIn("20270111",SRC)
        self.assertIn("HZ_demo_status.json",SRC)
    def test_size_never_round_up(self):
        self.assertIn("if(lots+1e-9<SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN)) return 0;",SRC)
        self.assertEqual(sized("50","782",".01",".01"),0)
        self.assertEqual(sized("800","782",".01",".01"),Decimal(".01"))
        self.assertEqual(sized("50","7.82",".01",".01"),Decimal(".06"))
    def test_partial_lot_step(self):
        step=Decimal(".01")
        for size,split in [(".01",False),(".03",False),(".05",True),(".10",True)]:
            v=Decimal(size); p=floor(v*Decimal(".4"),step)
            self.assertEqual(p>=step and v-2*p>=step and p==v*Decimal(".4"),split)
        self.assertIn("MathAbs(part-origVol*.4)<1e-8",SRC)
        self.assertIn("3*risk",SRC)
        self.assertIn("trade.ResultRetcode()",SRC)
    def test_entry_gate_and_stop(self):
        self.assertIn("if(SweepHold(dir,(ask+bid)/2)) return false;",SRC)
        self.assertIn("if(required<=0 || risk>InpMaxSLPips*Pip()) return 0;",SRC)
        self.assertIn("broker margin calculation unavailable",SRC)
