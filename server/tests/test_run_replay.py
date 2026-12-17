"""After a drop, the events of the running turn can be read again from the first one (CONV-05)."""

import asyncio
import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.live_run import LiveRun
from loro_api.server import create_app


async def _two_deltas():
    yield {"type": "delta", "text": "hola "}
    yield {"type": "delta", "text": "mundo"}
    yield {"type": "done", "response": "hola mundo"}


class RunReplayTests(unittest.TestCase):
    def test_no_running_turn_is_gone(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        app = create_app(cfg_mgr=cfg)
        status, _, _ = request(app, "GET", "/runs/current/events?after_seq=0", token=cfg.config.api_token)
        self.assertEqual(status, 410)

    def test_a_run_replays_every_event_from_the_start(self) -> None:
        async def scenario() -> list[dict]:
            run = LiveRun(_two_deltas())
            await run.wait_finished()
            return [ev async for ev in run.follow(after_seq=0)]

        events = asyncio.run(scenario())
        self.assertEqual([e["type"] for e in events], ["delta", "delta", "done"])
        self.assertEqual([e["seq"] for e in events], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
