"""A turn must survive the phone disconnecting, and must not hold the server forever."""

import asyncio
import unittest
from collections.abc import AsyncIterator
from typing import Any
from unittest import mock

from loro_api import live_run
from loro_api.live_run import LiveRun


class LiveRunLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_agent_keeps_working_after_the_only_listener_leaves(self) -> None:
        done: list[bool] = []
        gate = asyncio.Event()

        async def agent() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "delta", "text": "a"}
            await gate.wait()
            yield {"type": "done"}
            done.append(True)

        run = LiveRun(agent())
        follower = run.follow()
        self.assertEqual((await anext(follower))["type"], "delta")
        await follower.aclose()  # the phone drops
        gate.set()
        await asyncio.wait_for(run.wait_finished(), 2)
        self.assertEqual(done, [True])
        self.assertEqual([e["type"] async for e in run.follow()], ["delta", "done"])

    async def test_a_crash_reaches_the_client_as_an_error(self) -> None:
        async def agent() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "delta"}
            raise RuntimeError("se rompió")

        run = LiveRun(agent())
        events = [e async for e in run.follow()]
        self.assertEqual((events[-1]["type"], events[-1]["message"], events[-1]["seq"]), ("error", "se rompió", 2))
        await run.push({"type": "progress_voice"})
        self.assertEqual(len([e async for e in run.follow()]), 2)  # nothing is added once finished

    async def run_on_permission(self, watching: bool) -> list[bool]:
        cancelled: list[bool] = []
        release = asyncio.Event()

        async def agent() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "permission_request"}
            await release.wait()
            yield {"type": "cancelled"}

        async def on_abandoned() -> None:
            cancelled.append(True)
            release.set()

        with mock.patch.object(live_run, "WATCHDOG_INTERVAL", 0.01), \
                mock.patch.object(live_run, "ABANDONED_PERMISSION_SECONDS", 0.02):
            run = LiveRun(agent(), on_abandoned=on_abandoned)
            follower = run.follow() if watching else None
            if follower is not None:
                await anext(follower)
                # Exercise the abandonment check with the permission already overdue.
                self.assertFalse(await run.abandon_if_stuck(live_run.ABANDONED_PERMISSION_SECONDS + 1))
                release.set()
            await asyncio.wait_for(run.wait_finished(), 2)
            if follower is not None:
                await follower.aclose()
        return cancelled

    async def test_a_permission_nobody_can_answer_is_cancelled(self) -> None:
        self.assertEqual(await self.run_on_permission(watching=False), [True])

    async def test_a_permission_someone_is_looking_at_is_left_alone(self) -> None:
        self.assertEqual(await self.run_on_permission(watching=True), [])


if __name__ == "__main__":
    unittest.main()
