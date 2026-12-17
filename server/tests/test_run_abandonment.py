"""A run stuck on a permission nobody answers says why before it is cancelled (AVI-08); status says what is pending."""

import asyncio
import unittest

from asgi_client import wait_until

from loro_api.live_run import ABANDONED_PERMISSION_SECONDS, LiveRun, pending_kind


async def _waiting_for_permission():
    yield {"type": "permission_request", "id": "p1"}
    await asyncio.Future()  # The engine is waiting for a permission response.


class RunAbandonmentTests(unittest.TestCase):
    def test_abandoned_permission_leaves_a_reason_and_cancels(self) -> None:
        async def scenario() -> tuple[bool, list[dict]]:
            cancelled: list[bool] = []

            async def on_abandoned() -> None:
                cancelled.append(True)

            run = LiveRun(_waiting_for_permission(), on_abandoned=on_abandoned)
            await wait_until(lambda: run.last_event is not None, "pending permission")
            done = await run.abandon_if_stuck(ABANDONED_PERMISSION_SECONDS + 1)
            return done and bool(cancelled), list(run._events)

        ok, events = asyncio.run(scenario())
        self.assertTrue(ok)
        reasons = [e for e in events if e.get("code") == "abandoned_permission"]
        self.assertEqual(len(reasons), 1)
        self.assertIn("aprobación", reasons[0]["message"])

    def test_a_run_someone_watches_is_left_alone(self) -> None:
        async def scenario() -> bool:
            run = LiveRun(_waiting_for_permission(), on_abandoned=None)
            await wait_until(lambda: run.last_event is not None, "pending permission")
            return await run.abandon_if_stuck(ABANDONED_PERMISSION_SECONDS + 1)

        self.assertFalse(asyncio.run(scenario()))

    def test_pending_kind(self) -> None:
        self.assertEqual(pending_kind("abc", []), "permission")
        self.assertEqual(pending_kind(None, [{"q": "¿seguro?"}]), "question")
        self.assertEqual(pending_kind(None, None), "none")


if __name__ == "__main__":
    unittest.main()
