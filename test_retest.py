import unittest
from scanner import engine as e

class Retest(unittest.TestCase):
    def setUp(self):
        self.h=[(i,99,100,98,99,1) for i in range(220)]
        self.b={60:self.h+[(220,99,102,99,101,1),(221,100,101,99.9,100.4,1)],240:self.h.copy()}
    def test_valid(self):
        self.assertTrue(e.plan(self.b,'BUY',100.3,100.4)['ready'])
    def test_chase(self):
        self.assertFalse(e.plan(self.b,'BUY',101.4,101.5)['ready'])
    def test_stale(self):
        self.b[60].append((222,100.9,101.5,100.8,101,1))
        self.assertFalse(e.plan(self.b,'BUY',100.3,100.4)['ready'])
    def test_spread(self):
        self.assertFalse(e.plan(self.b,'BUY',99.99,100.1)['ready'])
    def test_barrier(self):
        self.b[240][-7]=(213,99,101,98,99,1)
        self.assertEqual(e.plan(self.b,'BUY',100.3,100.4)['problem'],'reward too small')
    def test_sell(self):
        b={k:[(t,200+o,200+h,200+l,200+c,v) for t,o,h,l,c,v in e.flip(rows)] for k,rows in self.b.items()}
        self.assertTrue(e.plan(b,'SELL',99.6,99.7)['ready'])
        self.assertFalse(e.plan(b,'SELL',98.5,98.6)['ready'])
    def test_red(self):
        self.b[60][-1]=(221,100.8,101,99.9,100.4,1)
        self.assertFalse(e.plan(self.b,'BUY',100.3,100.4)['ready'])
