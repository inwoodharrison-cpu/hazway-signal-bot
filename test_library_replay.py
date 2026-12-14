import unittest
from unittest.mock import patch
from library_replay import replay

class ReplayTests(unittest.TestCase):
    def test_prefix_and_deduplication(self):
        bars=[dict(time=i*60,open=100,high=103,low=99.5,close=100) for i in range(240)]
        sig=dict(strat="test",time=12000,side="BUY",entry=100,sl=99,tp1=101,tp2=102)
        import strategies
        def detect(five,one,now,*args):
            self.assertTrue(all(b["time"]+60<=now for b in one))
            self.assertTrue(all(b["time"]+300<=now for b in five))
            return [(sig,"not_armed")],{}
        with patch("library_replay.detect",side_effect=detect), patch.dict(strategies.LINEUP,{"test":("test",None,1)}):
            result=replay(bars,12000,14400)
        self.assertGreater(result["checkpoints"],1)
        self.assertEqual(result["strategies"]["test"]["candidates"],1)
        self.assertEqual(result["strategies"]["test"]["statuses"],{"TP2":1})

if __name__=="__main__":
    unittest.main()
