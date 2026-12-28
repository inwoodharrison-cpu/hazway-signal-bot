"""Synthetic mechanics checks only. No historical performance assertions."""
import unittest
import numpy as np
import pandas as pd
from scanner import gold_training as G


class Training(unittest.TestCase):
    def setUp(self):
        t = 1672617600 + 300*np.arange(200)
        p = np.arange(len(t))*.04+1800+np.sin(np.arange(len(t)))
        self.d = pd.DataFrame(dict(time=t, source='OANDA', symbol='XAU_USD',complete=1,news_clear=1,
                                   ticks=50,slippage=.03,fees=.02))
        for key, offset in [('bid_',0),('ask_',.05)]:
            for field, move in zip('ohlc',[0,.5,-.5,.2]):
                self.d[key+field] = p+move+offset

    def test_refuse_bad_inputs(self):
        for field, value in [('time',G.END),('news_clear',np.nan),('slippage',0),
                             ('source','secondary'),('ticks',0),('complete',0),('fees',np.nan)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                G.validate(self.d.assign(**{field:value}))

    def test_causality_includes_entry_bar(self):
        a = G.setups(self.d)
        self.d.loc[120:,G.FIELDS] += 80
        b = G.setups(self.d)
        for before,after in zip(a,b):
            self.assertTrue(before.iloc[:121].equals(after.iloc[:121]))

    def test_ambiguous_gap_and_spread(self):
        r = next(self.d.itertuples())
        self.assertAlmostEqual(G.exit_fill(r,1,1799.8,1800.2),1799.77)
        self.assertAlmostEqual(G.exit_fill(r,-1,1800.53,1799.9),1800.56)
        self.assertAlmostEqual(G.exit_fill(r,1,1801,1803),1799.97)

    def test_news_and_entry_cost(self):
        v = np.zeros(200)
        v[100] = 1
        def run():
            return G.simulate(list(self.d.itertuples()),v,self.d.bid_o-.2,self.d.ask_o+.2,
                              np.ones(200),np.arange(200)*5,2,(480,720))
        self.assertAlmostEqual(run()[0][1],-1)
        self.d.loc[100,'news_clear'] = 0
        self.assertEqual(run(), [])

    def test_empty_variants_kept(self):
        report = G.screen(self.d.assign(news_clear=0))
        self.assertEqual(len(report),54)
        self.assertTrue(all(r['trades']==0 and r['win_pct'] is None for r in report))
        self.assertEqual(G.summary([(2021,-1),(2021,-1),(2022,3)])['closed_drawdown_R'],2)

    def test_optional_pair_and_lock(self):
        self.assertEqual(len(G.screen(self.d.assign(usd_jpy_close=132.0))),60)
        for side, shift in [('bid_',0),('ask_',.05)]:
            for index, values in [(100,[1800,1801,1799.8,1800.95]),(101,[1800.7,1801,1800,1800.5])]:
                for k, value in zip('ohlc',values):
                    self.d.loc[index,side+k] = value+shift
        v = np.zeros(200)
        v[100] = 1
        trades = G.simulate(list(self.d.itertuples()),v,self.d.bid_o-.6,self.d.ask_o+.6,
                            np.ones(200),np.arange(200)*5,2.5,(480,720),True)
        self.assertEqual(len(trades),1)
        self.assertAlmostEqual(trades[0][1],-.05/.88)
