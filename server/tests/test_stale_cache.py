import asyncio
import unittest

from loro_api.stale_cache import StaleCache


class StaleCacheTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.calls = 0

    async def slow(self) -> int:
        self.calls += 1
        await asyncio.sleep(0.05)  # Simulate a slow CLI lookup.
        return self.calls

    async def test_only_the_first_question_waits(self) -> None:
        cache = StaleCache(fresh_seconds=0)
        self.assertEqual(await cache.get("k", self.slow), 1)
        started = asyncio.get_running_loop().time()
        self.assertEqual(await cache.get("k", self.slow), 1)  # old answer, at once
        self.assertLess(asyncio.get_running_loop().time() - started, 0.03)
        await asyncio.wait_for(asyncio.shield(cache._pending["k"]), 5)
        self.assertEqual(await cache.get("k", self.slow), 2)  # refreshed in the background

    async def test_simultaneous_questions_ask_once(self) -> None:
        cache = StaleCache(fresh_seconds=60)
        self.assertEqual(await asyncio.gather(*(cache.get("k", self.slow) for _ in range(5))), [1] * 5)
        self.assertEqual(await cache.get("k", self.slow), 1)

    async def test_forgetting_asks_again_and_a_failure_is_not_kept(self) -> None:
        cache = StaleCache(fresh_seconds=60)
        await cache.get("engine:claude", self.slow)
        cache.forget("engine:")
        self.assertEqual(await cache.get("engine:claude", self.slow), 2)

        async def broken() -> int:
            raise RuntimeError("sin red")

        with self.assertRaises(RuntimeError):
            await cache.get("otra", broken)
        self.assertEqual(await cache.get("otra", self.slow), 3)


if __name__ == "__main__":
    unittest.main()
