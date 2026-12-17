"""SVR-15: concurrent badge counts share one recount; a launch error in the usage refresh does not escape."""

import asyncio
import unittest
from unittest import mock

from test_inbox_pending_cache import activity_of

from loro_api.usage_service import UsageService


class InboxCountTests(unittest.TestCase):
    def test_parallel_counts_recount_once(self) -> None:
        activity = activity_of(mock.MagicMock())
        calls = 0

        async def slow_items() -> list[dict[str, str]]:
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            activity._inbox_count = (__import__("time").monotonic(), 3)
            return []

        async def run() -> list[int]:
            return list(await asyncio.gather(*(activity.inbox_count() for _ in range(8))))

        with mock.patch.object(activity, "inbox_items", slow_items):
            counts = asyncio.run(run())
        self.assertEqual((counts, calls), ([3] * 8, 1))


class UsageRefreshTests(unittest.TestCase):
    def test_a_launch_error_is_logged_not_raised(self) -> None:
        adapter = mock.MagicMock()
        adapter.engine_id = "codex"
        adapter.get_usage = mock.AsyncMock(side_effect=PermissionError("no se puede ejecutar"))
        service = UsageService(mock.MagicMock(), mock.MagicMock(), mock.Mock(), set())
        service._refreshing.add("codex")
        asyncio.run(service._refresh(adapter))
        self.assertNotIn("codex", service._refreshing)


if __name__ == "__main__":
    unittest.main()
