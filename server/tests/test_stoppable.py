"""REV10-B6: «Stop» on a compaction of Codex or OpenCode answered yes and stopped nothing."""

import asyncio
import unittest

from loro_api.adapters.stoppable import unless_stopped


class StoppableTests(unittest.IsolatedAsyncioTestCase):
    async def test_work_that_ends_by_itself_is_not_cancelled(self) -> None:
        async def work() -> None:
            await asyncio.sleep(0.05)

        self.assertTrue(await unless_stopped({}, work()))

    async def test_stop_cancels_the_work_and_lets_it_clean_up(self) -> None:
        cleaned: list[bool] = []

        async def work() -> None:
            try:
                await asyncio.sleep(30)
            finally:
                cleaned.append(True)

        runtime: dict[str, bool] = {}
        asyncio.get_running_loop().call_later(0.1, lambda: runtime.update(cancel_requested=True))
        self.assertFalse(await asyncio.wait_for(unless_stopped(runtime, work()), 5))
        self.assertEqual(cleaned, [True])

    async def test_what_the_work_raises_is_raised(self) -> None:
        async def work() -> None:
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            await unless_stopped({}, work())


if __name__ == "__main__":
    unittest.main()
