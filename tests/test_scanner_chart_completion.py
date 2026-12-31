"""The scanner must not invent closed M30 candles from missing source bars."""
import unittest
from types import SimpleNamespace
from scanner.chart import bars_for

class ScannerChartCompletion(unittest.TestCase):
    def test_requires_two_aligned_m15_rows(self):
        a=(0,100,102,99,101,3); b=(900,101,103,100,102,4)
        def bars(rows, now=1800):
            return bars_for(SimpleNamespace(bars={15:rows}),30,now)
        self.assertEqual(bars([a]),[])
        self.assertEqual(bars([b]),[])
        self.assertEqual(bars([a,a]),[])
        self.assertEqual(bars([a, (899,*b[1:])]),[])
        self.assertEqual(bars([a,b],1799),[])
        self.assertEqual(bars([b,a]),[(0,100,103,99,102,7)])
        self.assertEqual(bars([a,b,a]),[(0,100,103,99,102,7)])
        self.assertEqual(bars([a,b,(900,101,104,100,103,4)]),[])
        self.assertEqual(bars([a[:5],b]),[(0,100,103,99,102,None)])
        self.assertEqual(bars([a,(900,True,103,100,102,4)]),[])
        self.assertEqual(bars([a,b,(1800,*b[1:])],3600),[(0,100,103,99,102,7)])

if __name__=='__main__': unittest.main()
