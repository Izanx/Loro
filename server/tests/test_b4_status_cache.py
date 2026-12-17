"""Tests for B4: non-blocking /status CPU reading and Docker TTL cache."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from loro_api.config import ConfigManager
from loro_api.server import create_app


class B4StatusCacheTests(unittest.TestCase):
    def test_status_uses_non_blocking_cpu_and_caches_docker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            docker_mock = AsyncMock(return_value=[{"name": "redis", "status": "Up"}])
            with (
                patch("loro_api.routes.engines.get_docker_containers", docker_mock),
                patch("loro_api.routes.engines.psutil.cpu_percent", return_value=12.5) as cpu_mock,
            ):
                app = create_app(cfg_mgr=mgr)
                status_ep = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/status")

                r1 = asyncio.run(status_ep())
                r2 = asyncio.run(status_ep())

                self.assertEqual(r1["cpu"]["percent"], 12.5)
                self.assertEqual(r2["docker"], [{"name": "redis", "status": "Up"}])
                for call in cpu_mock.call_args_list:
                    self.assertIsNone(call.kwargs.get("interval"))
                self.assertEqual(docker_mock.await_count, 1)

    def test_old_docker_list_is_answered_while_one_refresh_runs(self) -> None:
        """C-19: once a list is known, /status does not wait for `docker ps` when the 15 s copy gets old."""
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            release, started = asyncio.Event(), asyncio.Event()
            calls = 0

            async def docker() -> list[dict[str, str]]:
                nonlocal calls
                calls += 1
                if calls > 1:
                    started.set()
                    await release.wait()
                return [{"name": f"v{calls}"}]

            with patch("loro_api.routes.engines.get_docker_containers", docker):
                app = create_app(cfg_mgr=mgr)
                status_ep = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/status")
                docker_containers = _closure(status_ep, "docker_containers")
                docker_cache = _closure(docker_containers, "docker_cache")

                async def scenario() -> None:
                    self.assertEqual((await status_ep())["docker"], [{"name": "v1"}])  # the first call waits
                    docker_cache.clear()  # the 15 s are over
                    self.assertEqual((await status_ep())["docker"], [{"name": "v1"}])
                    self.assertEqual((await status_ep())["docker"], [{"name": "v1"}])
                    await asyncio.wait_for(started.wait(), 2)
                    self.assertEqual(calls, 2)  # a single refresh, not one per request
                    release.set()
                    await asyncio.wait_for(_closure(docker_containers, "docker_refresh"), 2)
                    self.assertEqual((await status_ep())["docker"], [{"name": "v2"}])

                asyncio.run(scenario())


    def test_requests_at_start_share_one_docker_ps(self) -> None:
        """C-19: before any list is known, /status calls at the same time wait for a single `docker ps`."""
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            release, started = asyncio.Event(), asyncio.Event()
            calls = 0

            async def docker() -> list[dict[str, str]]:
                nonlocal calls
                calls += 1
                started.set()
                await release.wait()
                return [{"name": "uno"}]

            with patch("loro_api.routes.engines.get_docker_containers", docker):
                app = create_app(cfg_mgr=mgr)
                status_ep = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/status")

                async def scenario() -> None:
                    waiting = [asyncio.create_task(status_ep()) for _ in range(3)]
                    await asyncio.wait_for(started.wait(), 2)
                    release.set()
                    answers = await asyncio.gather(*waiting)
                    self.assertEqual([a["docker"] for a in answers], [[{"name": "uno"}]] * 3)
                    self.assertEqual(calls, 1)

                asyncio.run(scenario())

def _closure(func: object, name: str) -> Any:
    code = func.__code__  # type: ignore[attr-defined]
    return func.__closure__[code.co_freevars.index(name)].cell_contents  # type: ignore[attr-defined]


if __name__ == "__main__":
    unittest.main()
