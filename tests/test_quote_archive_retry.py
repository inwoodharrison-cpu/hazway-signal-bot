import asyncio
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from data_reliability import Archive, QUEUE_CAP

class ArchiveRetry(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.archive=Archive(str(Path(self.tmp.name)/'ticks.db'))
    def capture(self,seq):
        t=time.time()
        self.archive.capture(dict(timestamp=t,received_at=t,bid=2000,ask=2000.3),seq)
    def accounted(self):
        s=self.archive.status()
        self.assertEqual(s['received_this_boot'],s['persisted_this_boot']+s['queued']+s['inflight']+s['dropped_this_boot'])
    async def test_retry_order_and_durable_rows(self):
        self.capture(1); self.capture(2)
        with patch.object(self.archive,'flush',side_effect=sqlite3.OperationalError('busy')):
            await self.archive.drain_once()
        self.accounted()
        self.assertEqual(self.archive.status()['dropped_this_boot'],0)
        self.assertEqual(self.archive.status()['last_error_type'],'OperationalError')
        self.capture(3)
        await self.archive.drain_once()
        with sqlite3.connect(self.archive.path) as con:
            self.assertEqual(con.execute('SELECT seq FROM ticks ORDER BY seq').fetchall(),[(1,),(2,),(3,)])
        self.accounted()
        self.assertEqual(self.archive.status()['state'],'recording')
    async def test_overflow_keeps_newest_when_write_fails(self):
        self.capture(0); self.capture(1)
        def fail(batch):
            for i in range(2,QUEUE_CAP+1): self.capture(i)
            raise sqlite3.OperationalError('busy')
        with patch.object(self.archive,'flush',side_effect=fail):
            await self.archive.drain_once()
        self.assertEqual(len(self.archive.queue),QUEUE_CAP)
        self.assertEqual(self.archive.queue[0][1],1)
        self.assertEqual(self.archive.queue[-1][1],QUEUE_CAP)
        self.assertEqual(self.archive.dropped,1)
        self.accounted()
