import unittest
from execution_plan import aggregate, swings, review

def candles(n=100, start=0):
    return [dict(time=start+60*i,open=100+i*.01,high=100+i*.01+.3,
                 low=100+i*.01-.3,close=100+i*.01+.1) for i in range(n)]

class ExecutionReview(unittest.TestCase):
    def setUp(self):
        self.m=candles()
        self.sig=dict(time=5700,tf="5",side="BUY",entry=102,sl=99,tp1=108,tp2=111,setup="EMA pullback")

    def test_complete_only(self):
        self.assertEqual(len(aggregate(self.m,5,5999)),19)
        self.assertEqual(len(aggregate(self.m,5,6000)),20)
        self.assertEqual(len(aggregate(self.m[:96]+self.m[97:],5,6000)),19)

    def test_original_not_mutated(self):
        old=dict(self.sig)
        r=review(self.sig,self.m)
        self.assertEqual(self.sig,old)
        self.assertEqual(r["original"]["sl"],99)
        self.assertEqual(r["original"]["tp2"],111)
        self.assertEqual(r["state"],"reviewed")

    def test_future_excluded(self):
        r=review(self.sig,self.m)
        later=candles(20,6000)
        self.assertEqual(r,review(self.sig,self.m+later))

    def test_unconfirmed_pivot(self):
        a=candles(8)
        a[-2]["high"]=120
        self.assertFalse(any(x["price"]==120 for x in swings(a,1)))

    def test_incomplete_confirmation(self):
        self.assertEqual(review(self.sig,self.m[:-1])["state"],"unavailable")

    def test_wrong_stop(self):
        self.assertEqual(review(dict(self.sig,sl=103),self.m)["state"],"invalid")

    def test_reaction_stop_buy_sell(self):
        b=review(self.sig,self.m)
        self.assertLess(b["alternative"]["sl"],b["reaction_extreme"])
        s=review(dict(self.sig,side="SELL",entry=100,sl=103,tp1=94,tp2=91),self.m)
        self.assertGreater(s["alternative"]["sl"],s["reaction_extreme"])

if __name__=="__main__":
    unittest.main()
