"""Bounded autonomous delivery recovery. No market or ledger decisions."""
import asyncio

async def recover_send(send, *, safe_errors, delays, preflight=None,
                       on_attempt=None, on_failure=None, on_recovery=None,
                       sleep=asyncio.sleep):
    for index in range(len(delays)+1):
        attempt=index+1
        if preflight:
            preflight()
        if on_attempt:
            on_attempt(attempt)
        try:
            result=await send()
        except Exception as exc:
            retryable=isinstance(exc,safe_errors)
            retry=retryable and index<len(delays)
            if on_failure:
                on_failure(exc,attempt,retry)
            if not retry:
                raise
            await sleep(delays[index])
        else:
            if index and on_recovery:
                on_recovery(attempt)
            return result
