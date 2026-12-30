"""Synthetic tests only, for Dappa's own-exit research settlement path."""
import unittest
import numpy as np
from unittest.mock import patch
import strategies, dappa
import agents

def bar(t,o=100,h=101,l=99,c=100,**extra):
    return dict(time=t,open=o,high=h,low=l,close=c,**extra)

def manage(rows,side=1,tf=5):
    o,h,l,c=(np.array([b[k] for b in rows],float) for k in ("open","high","low","close"))
    t=np.array([b["time"] for b in rows])
    n=len(rows);atr=np.ones(n); piv=np.full(n,np.nan)
    sl,t1,t2=(94,104,108) if side==1 else (106,96,92)
    complete=[b.get("complete") is not False for b in rows]
    return dappa._manage(side,100,sl,t1,t2,0,o,h,l,c,atr,piv,piv,t,tf*60,complete)

class Settlement(unittest.TestCase):
    def test_unfinished_runner_not_forced_to_profitable_last_close(self):
        rows=[bar(0),bar(300,100,105,99,104),bar(600,105,110,104,109)]
        net,_,state=manage(rows)
        self.assertIsNone(net);self.assertEqual(state,"data_end")
        with patch.object(dappa,"MAX_HOLD",2):
            net,_,state=manage(rows)
        self.assertEqual(state,"time")
        self.assertAlmostEqual(net,(.3*4+.2*8+.5*9-.4)/6)

    def test_missing_interval_and_incomplete_invalid_bar(self):
        rows=[bar(0),bar(300),bar(900,93,94,90,91)]
        self.assertEqual(manage(rows)[2],"data_gap")
        self.assertIsNone(manage(rows)[0])
        bad=[bar(0),bar(300,100,105,99,104,complete=False),bar(600)]
        self.assertEqual(manage(bad)[2],"data_gap")
        self.assertEqual(manage([bar(0),bar(300,100,98,99,100)])[2],"data_gap")

    def test_stop_first_and_adverse_gap_at_observed_open(self):
        self.assertAlmostEqual(manage([bar(0),bar(300,100,110,93,108)])[0],(-6-.4)/6)
        r,_,st=manage([bar(0),bar(300,90,93,89,91)])
        self.assertEqual(st,"stop")
        self.assertAlmostEqual(r,(-10-.4)/6)
        r,_,st=manage([bar(0),bar(300,110,114,108,112)],side=-1)
        self.assertEqual(st,"stop");self.assertAlmostEqual(r,(-10-.4)/6)

    def test_sim_demands_version_and_known_close_path(self):
        rows=[bar(0),bar(300),bar(600)]
        s=dict(time=0,side="BUY",entry=100,sl=94,tp1=104,tp2=108,exit_plan="dappa",
               own_R=1.5,own_exit_version=dappa.OWN_EXIT_VERSION,own_exit_status="stop",own_exit_bar=600,own_exit_at=900)
        self.assertEqual(agents.sim(rows,[s]),[(1.5,0)])
        for changes in ({"own_exit_version":None},{"own_exit_bar":900},{"own_exit_at":600},{"own_R":None,"own_exit_status":"data_end"}):
            self.assertEqual(agents.sim(rows,[{**s,**changes}]),[])
        self.assertEqual(agents.sim([rows[0],rows[2]],[s]),[])
        self.assertEqual(agents.sim([rows[0],{**rows[1],"complete":False},rows[2]],[s]),[])
        self.assertEqual(agents.sim(rows,[dict(time=0,exit_plan="dappa",own_R=999)]),[])
        metric=agents._own_exit_coverage([s,{**s,"own_R":None,"own_exit_status":"data_gap"}],[(1.5,0)])
        self.assertEqual((metric["observed"],metric["resolved"],metric["unresolved"]),(2,1,1))

if __name__=="__main__":unittest.main()
