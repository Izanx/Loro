"""Tests for E4: unified LiveRun event bus with `seq` and `after_seq` resumption."""

from __future__ import annotations

import asyncio
import unittest
from collections.abc import AsyncIterator
from typing import Any

from loro_api.live_run import LiveRun


class LiveRunCursorTests(unittest.TestCase):
    def test_follow_resumes_strictly_after_seq_without_duplicates(self) -> None:
        async def _run() -> None:
            gate = asyncio.Event()

            async def _gen() -> AsyncIterator[dict[str, Any]]:
                yield {"type": "status", "detail": "uno"}
                yield {"type": "delta", "text": "hola "}
                await gate.wait()
                yield {"type": "delta", "text": "mundo"}
                yield {"type": "done", "response": "hola mundo"}

            run = LiveRun(events=_gen())
            first_two: list[dict[str, Any]] = []
            async for ev in run.follow():
                first_two.append(ev)
                if len(first_two) == 2:
                    break

            self.assertEqual([e["seq"] for e in first_two], [1, 2])
            await run.push({"type": "progress_voice", "text": "mitad"})
            gate.set()

            resumed = [ev async for ev in run.follow(after_seq=2)]
            self.assertEqual([e["seq"] for e in resumed], [3, 4, 5])
            self.assertEqual([e["type"] for e in resumed], ["progress_voice", "delta", "done"])

        asyncio.run(_run())

    def test_a_cursor_past_the_end_yields_nothing_and_ends(self) -> None:
        async def _run() -> None:
            async def _gen() -> AsyncIterator[dict[str, Any]]:
                yield {"type": "status"}
                yield {"type": "done", "response": "x"}

            run = LiveRun(events=_gen())
            await run.wait_finished()
            self.assertEqual([e async for e in run.follow(after_seq=99)], [])  # a stale cursor must not hang
            self.assertEqual([e["seq"] for e in [e async for e in run.follow()]], [1, 2])
            self.assertEqual([e["seq"] for e in [e async for e in run.follow(after_seq=-5)]], [1, 2])

        asyncio.run(_run())

    def test_two_followers_each_get_every_event_once(self) -> None:
        async def _run() -> None:
            async def _gen() -> AsyncIterator[dict[str, Any]]:
                for i in range(5):
                    await asyncio.sleep(0)
                    yield {"type": "delta", "text": str(i)}

            run = LiveRun(events=_gen())

            async def collect() -> list[int]:
                return [e["seq"] async for e in run.follow()]

            a, b = await asyncio.gather(collect(), collect())
            self.assertEqual(a, [1, 2, 3, 4, 5])
            self.assertEqual(b, [1, 2, 3, 4, 5])

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
