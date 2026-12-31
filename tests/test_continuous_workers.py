import asyncio, unittest
from types import SimpleNamespace
from scanner import worker_supervisor as W

class ContinuousWorkers(unittest.IsolatedAsyncioTestCase):
    async def test_only_registered_finished_tasks_restart_and_cooldown(self):
        S=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
        created=[]
        async def once():created.append("once")
        async def healthy():await asyncio.sleep(100)
        async def crashed():raise RuntimeError("fixture")
        W.start(S,"continuous",crashed)
        h=W.start(S,"healthy",healthy)
        # one-shot test existed in old state but wasn't registered.
        S.app.state.verification_task=asyncio.create_task(once())
        await asyncio.sleep(0)
        self.assertEqual(W.status(S)["faults"],["continuous"])
        self.assertEqual(W.recover(S,1000),["continuous"])
        self.assertIs(S.app.state.healthy,h)
        await asyncio.sleep(0)
        self.assertEqual(W.recover(S,1001),[]) # cooldown
        self.assertEqual(W.recover(S,1121),["continuous"])
        self.assertEqual(W.status(S)["workers"]["continuous"]["restart_count"],2)
        self.assertEqual(created,["once"])
        await asyncio.gather(S.app.state.continuous,return_exceptions=True)
        h.cancel();await asyncio.gather(h,return_exceptions=True)
        self.assertIn("healthy",W.status(S)["faults"])
        self.assertNotIn("healthy",W.recover(S,1300)) # cancelled is not revived
        await asyncio.gather(S.app.state.continuous,return_exceptions=True)
    async def test_disabled_and_missing_refs_not_restarted(self):
        state=SimpleNamespace();S=SimpleNamespace(app=SimpleNamespace(state=state));enabled=[True]
        async def run():return
        W.start(S,"scan",run,lambda:enabled[0]);await asyncio.sleep(0)
        enabled[0]=False
        self.assertFalse(W.status(S)["faults"])
        self.assertEqual(W.recover(S,1000),[])
        enabled[0]=True;del state.scan
        self.assertEqual(W.status(S)["workers"]["scan"]["state"],"missing")
        self.assertEqual(W.recover(S,1000),[])

class OneShotClassification(unittest.TestCase):
    def test_old_news_delivery_never_scheduled_or_restarted(self):
        import news_briefing as N
        self.assertTrue(N.should_schedule("paper",N.SEND_AT))
        self.assertFalse(N.should_schedule("paper",N.DEADLINE))
        self.assertFalse(N.should_schedule("paper",N.DEADLINE+86400))
        self.assertFalse(N.should_schedule("live",N.SEND_AT))
