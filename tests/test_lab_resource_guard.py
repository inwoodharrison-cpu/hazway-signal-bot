"""Keep weekly research bounded and preserve old picks through a worker failure."""
import asyncio
import copy
import os
import sqlite3
import threading
import multiprocessing
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from scanner import labrun as R


def cold_score(rows,sp,group,now,batch):
    import numpy as np
    result=R.score_market(rows,sp,group,now,batch)
    # If threadpoolctl is present, inspect the actual loaded BLAS runtime.
    try:
        from threadpoolctl import threadpool_info
        threads=[x["num_threads"] for x in threadpool_info() if x.get("user_api")=="blas"]
    except ImportError:
        threads=[]
    return result,os.getenv("OPENBLAS_NUM_THREADS"),threads


class LabColdProcess(unittest.TestCase):
    def test_capped_spawn_scoring_matches_inline(self):
        import numpy as np
        from scanner import writer as W
        n=2500
        rng=np.random.default_rng(9)
        c=100*np.exp(np.cumsum(rng.normal(0,.002,n)));o=np.r_[100.,c[:-1]]
        rows=list(map(tuple,np.c_[R.START+3600*np.arange(n),o,np.maximum(o,c)*1.0005,np.minimum(o,c)*.9995,c]))
        sp=[.02]*n; now=R.START+11*R.L.YEAR;batch=W.ideas(9,20)
        inline=R.score_market(rows,sp,"METALS",now,batch)
        keys=("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS","BLIS_NUM_THREADS","NUMEXPR_NUM_THREADS","NUMBA_NUM_THREADS")
        with patch.dict(os.environ,{k:"1" for k in keys}):
            with ProcessPoolExecutor(max_workers=1,mp_context=multiprocessing.get_context("spawn")) as pool:
                result,cap,threads=pool.submit(cold_score,rows,sp,"METALS",now,batch).result(timeout=180)
        self.assertEqual(cap,"1")
        self.assertTrue(all(x==1 for x in threads))
        self.assertEqual(set(result[0]),set(inline[0]))
        self.assertTrue(all(np.allclose(result[0][k],inline[0][k]) for k in inline[0]))
        self.assertTrue(result[2])


class LabResourceGuard(unittest.IsolatedAsyncioTestCase):
    def test_server_caps_even_with_host_sized_environment(self):
        with patch.dict(os.environ,{"SCANNER_LAB_JOBS":"48","SCANNER_LAB_FETCH":"48"}):
            self.assertEqual(R.server_limits(),(2,2))
        with patch.dict(os.environ,{"SCANNER_LAB_JOBS":"bad","SCANNER_LAB_FETCH":"bad"}):
            self.assertEqual(R.server_limits(),(1,2))

    async def test_bound_entire_pipeline_and_stable_fold_order(self):
        live=peak=0
        async def one(i):
            nonlocal live,peak
            live+=1;peak=max(live,peak)
            try:
                # Fast fetch, slow scoring: both count as resident work.
                await asyncio.sleep(.005)
                await asyncio.sleep(.02 if i%2==0 else .005)
                return i
            finally:live-=1
        results=[x async for x in R.bounded_batches(list(range(9)),2,one)]
        self.assertEqual(results,list(range(9)))
        self.assertEqual(peak,2)
        self.assertEqual(live,0)

    async def test_failure_cancels_and_joins_sibling(self):
        started=[];finished=[]
        async def one(i):
            started.append(i)
            try:
                if i==0:
                    await asyncio.sleep(.005)
                    raise RuntimeError("fixture")
                await asyncio.sleep(20)
            finally:finished.append(i)
        with self.assertRaisesRegex(RuntimeError,"fixture"):
            async for _ in R.bounded_batches(list(range(5)),2,one):pass
        self.assertCountEqual(started,[0,1]);self.assertCountEqual(finished,[0,1])

    async def test_pool_join_does_not_block_heartbeat(self):
        started=threading.Event()
        release=threading.Event()
        class Pool:
            def shutdown(self,wait,cancel_futures):
                started.set()
                if not release.wait(2):raise AssertionError("loop blocked")
        task=asyncio.create_task(R.close_pool(Pool()))
        try:
            for _ in range(100):
                if started.is_set():break
                await asyncio.sleep(.005)
            self.assertTrue(started.is_set())
            self.assertFalse(task.done())
        finally:
            release.set()
        await task

    async def test_weekly_failure_preserves_picks_and_persists_retry_lease(self):
        con=sqlite3.connect(":memory:")
        con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
        lab=R.Lab(lambda:con);picks=copy.deepcopy(lab.data["picks"])
        now=time.time()
        lab.data["ran"]=0
        lab.data["gold_writer"]={"at":now,"last_attempt":now}
        market=SimpleNamespace(source="oanda",group="METALS",sym="XAUUSD")
        async def candles(*args):
            # Fail inside the scoring worker after a dataset arrives.
            return [(1,2,3,1,2)],[.1],False
        def fail(*args):raise RuntimeError("fixture scoring worker")
        with patch.object(R,"NEED_BARS",1),patch.object(R,"candles",side_effect=candles),patch.object(R,"score_market",side_effect=fail),patch("concurrent.futures.ProcessPoolExecutor",side_effect=lambda **kw:ThreadPoolExecutor(max_workers=kw["max_workers"])):
            await lab.run(None,(),{"XAUUSD":market},now)
        self.assertEqual(lab.data["picks"],picks)
        self.assertFalse(lab.running)
        recovered=R.Lab(lambda:con)
        self.assertEqual(recovered.data["weekly_last_attempt"],now)
        self.assertEqual(recovered.data["picks"],picks)
        self.assertFalse(recovered.due(now+60))
        self.assertTrue(recovered.due(now+6*3600+1))
        # Simulate abrupt host stop after persisting the lease but before
        # any result or failure could be saved.
        recovered.data["ran"]=0;recovered.save()
        self.assertFalse(R.Lab(lambda:con).due(now+60))
        con.close()


if __name__=="__main__":unittest.main()
