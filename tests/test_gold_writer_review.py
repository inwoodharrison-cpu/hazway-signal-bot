"""Gold-only self-written candidates stay review-only, independent of active strategies."""
import unittest
from unittest.mock import patch
from scanner import writer as W, labrun as R, lab as L

class GoldWriterReview(unittest.TestCase):
    def test_gold_ideas_are_unique_and_reproducible(self):
        a=W.gold_ideas(600001)
        self.assertEqual(len(a),W.GOLD_WEEKLY)
        self.assertTrue(all(s[0]=="METALS" for s in a))
        self.assertEqual(a,W.gold_ideas(600001))
        b=W.gold_ideas(600001,[L.sid(s) for s in a])
        self.assertTrue(set(map(L.sid,a)).isdisjoint(map(L.sid,b)))

    def test_valid_historical_screen_cannot_activate(self):
        spec=W.gold_ideas(600001)[0]; ident=L.sid(spec)
        begin=W.SPLIT-8000*3600
        bars=[(begin+i*3600,2000.,2002.,1999.,2001.) for i in range(16000)]
        with patch.object(W.L,"frames",return_value={}), patch.object(W,"test_market",return_value={}), patch.object(W,"verdicts",return_value=[{"id":ident,"n":150,"avg":.15,"t":3.1,"unseen":{"n":50,"avg":.12,"t":2.1},"step":5}]):
            out=W.gold_screen(bars,[.3]*len(bars),[spec],R.START,begin+16000*3600)
        self.assertEqual(out["screen_passed"],1)
        self.assertFalse(out["activation"])
        self.assertFalse(out["results"][0]["activation_eligible"])
        self.assertTrue(out["results"][0]["owner_review_required"])
        self.assertIn("def setup",out["results"][0]["code"])
        self.assertEqual(W.gold_screen(bars[:10],[.3]*10,[spec],R.START,begin)["state"],"unavailable")

    def test_other_metal_cannot_get_gold_receipt(self):
        with patch.object(R,"score_market",return_value=({},{},{})), patch.object(W,"gold_screen") as run:
            out=R.score_gold_market([],[],"METALS",2000000000,[],[],"XAGUSD")
        run.assert_not_called()
        self.assertEqual(out[3]["state"],"unavailable")

    def test_new_written_historical_pass_never_added_to_active_paper_trials(self):
        lab=object.__new__(R.Lab)
        lab.data={"picks":[{"id":"existing"}],"log":[],"writer":{"round":0,"written":0,"steps":[0]*6,"kept":[{"id":"previous","unseen":{"t":4}}],"recent":[]}}
        lab.wrote([{"id":"new-rule","step":5,"unseen":{"t":3}}],2000000000)
        self.assertEqual({x["id"] for x in lab.trading()},{"existing","previous"})
        self.assertEqual(lab.data["writer"]["awaiting_review"][0]["id"],"new-rule")

    def test_retry_and_success_schedule(self):
        lab=object.__new__(R.Lab);lab.data={"log":[]};lab.gold_running=False
        now=2000000000
        self.assertTrue(lab.gold_due(now))
        lab.record_gold({"state":"unavailable","reason":"missing"},[],now)
        self.assertFalse(lab.gold_due(now+3599));self.assertTrue(lab.gold_due(now+6*3600))
        spec=W.gold_ideas(600001)[0]
        lab.record_gold({"state":"recorded","tested":1,"screen_passed":1,"results":[],"activation":False},[spec],now)
        self.assertFalse(lab.gold_due(now+R.EVERY-1));self.assertTrue(lab.gold_due(now+R.EVERY))
        self.assertFalse(lab.gold_writing()["activation"])
        self.assertEqual(lab.gold_writing()["next_due"],now+R.EVERY)

if __name__=="__main__":unittest.main()
