import unittest
from telegram_recovery import recover_send

class ConnectFailure(Exception): pass
class AmbiguousFailure(Exception): pass
class EntryExpired(Exception): pass

async def immediate(_):
    pass

class TelegramRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_autonomous_recovery(self):
        attempts=[]; faults=[]; recovered=[]
        async def send():
            attempts.append(1)
            if len(attempts)==1: raise ConnectFailure()
            return 123
        mid=await recover_send(send,safe_errors=(ConnectFailure,),delays=(.5,1,2),
            on_failure=lambda exc,n,retry:faults.append((n,retry)),
            on_recovery=recovered.append,sleep=immediate)
        self.assertEqual(mid,123)
        self.assertEqual(len(attempts),2)
        self.assertEqual(faults,[(1,True)])
        self.assertEqual(recovered,[2])

    async def test_ambiguous_send_is_never_replayed(self):
        attempts=[]
        async def send():
            attempts.append(1)
            raise AmbiguousFailure()
        with self.assertRaises(AmbiguousFailure):
            await recover_send(send,safe_errors=(ConnectFailure,),delays=(.5,1,2),sleep=immediate)
        self.assertEqual(len(attempts),1)

    async def test_live_entry_rechecked_before_retry(self):
        checks=[]; attempts=[]
        def gate():
            checks.append(1)
            if len(checks)>1: raise EntryExpired()
        async def send():
            attempts.append(1)
            raise ConnectFailure()
        with self.assertRaises(EntryExpired):
            await recover_send(send,safe_errors=(ConnectFailure,),delays=(.5,1,2),
                preflight=gate,sleep=immediate)
        self.assertEqual(len(checks),2)
        self.assertEqual(len(attempts),1)

    async def test_retries_bounded(self):
        attempts=[]
        async def send():
            attempts.append(1)
            raise ConnectFailure()
        with self.assertRaises(ConnectFailure):
            await recover_send(send,safe_errors=(ConnectFailure,),delays=(.5,1,2),sleep=immediate)
        self.assertEqual(len(attempts),4)
