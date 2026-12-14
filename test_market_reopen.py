import ast
import asyncio
import unittest
from pathlib import Path
from types import SimpleNamespace

class ReopenTests(unittest.IsolatedAsyncioTestCase):
    async def simulate(self, seconds, opens_at):
        clock = [0]
        sleeps = []
        async def sleep(delay):
            sleeps.append(delay)
            clock[0] += delay
        tree = ast.parse(Path("agents.py").read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "market_aware_sleep")
        env = {"time": SimpleNamespace(monotonic=lambda: clock[0]),
               "asyncio": SimpleNamespace(sleep=sleep),
               "market_status": lambda: (clock[0] >= opens_at, "")}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "agents.py", "exec"), env)
        await env["market_aware_sleep"](seconds)
        return clock[0], sleeps

    async def test_reopens_promptly(self):
        for delay in (15, 60, 300, 1800):
            elapsed, sleeps = await self.simulate(delay, 7)
            self.assertEqual(elapsed, 10)
            self.assertLessEqual(max(sleeps), 5)

    async def test_open_cadence(self):
        self.assertEqual(await self.simulate(300, 0), (300, [300]))

    async def test_closed_cadence(self):
        elapsed, sleeps = await self.simulate(13, 100)
        self.assertEqual(elapsed, 13)
        self.assertEqual(sleeps, [5, 5, 3])
