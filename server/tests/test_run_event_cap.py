"""A long run keeps a bounded number of events without losing any of the reply; abandoned permissions survive."""

import asyncio
import tempfile
import unittest
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import request

from loro_api import live_run
from loro_api.abandoned_runs import MAX_ABANDONED, AbandonedRuns
from loro_api.config import ConfigManager
from loro_api.live_run import LiveRun
from loro_api.server import create_app


class EventCapTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_reply_is_complete_and_the_list_stays_small(self) -> None:
        async def events() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "permission_request", "id": "p1"}
            for index in range(300):
                yield {"type": "delta", "text": f"{index};"}
                if index % 3 == 0:
                    yield {"type": "status", "state": "tool", "detail": str(index)}
            yield {"type": "done", "response": "x"}

        with mock.patch.object(live_run, "MAX_RUN_EVENTS", 40):
            run = LiveRun(events=events())
            await run.wait_finished()
        replay = [ev async for ev in run.follow()]
        self.assertLess(len(run._events), 80)
        self.assertEqual("".join(e["text"] for e in replay if e["type"] == "delta"), "".join(f"{i};" for i in range(300)))
        self.assertEqual(replay[0]["type"], "permission_request")
        self.assertEqual(replay[-1]["type"], "done")
        self.assertFalse(any("_parts" in e for e in replay))

    async def test_a_follower_in_the_middle_of_joined_text_gets_only_the_rest(self) -> None:
        gate = asyncio.Event()

        async def events() -> AsyncIterator[dict[str, Any]]:
            for text in ("uno ", "dos ", "tres "):
                yield {"type": "delta", "text": text}
            await gate.wait()
            for text in ("cuatro ", "cinco "):
                yield {"type": "delta", "text": text}

        with mock.patch.object(live_run, "MAX_RUN_EVENTS", 4):
            run = LiveRun(events=events())
            seen: list[dict[str, Any]] = []
            async for ev in run.follow():
                seen.append(ev)
                if len(seen) == 2:
                    break
            gate.set()
            await run.wait_finished()
        self.assertLess(len(run._events), 5)
        rest = [ev async for ev in run.follow(after_seq=2)]
        self.assertEqual("".join(e["text"] for e in rest), "tres cuatro cinco ")


class AbandonedRunsTests(unittest.TestCase):
    def test_what_was_abandoned_is_still_there_after_a_restart_and_can_be_dismissed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(data_dir=Path(tmp))
            create_app(cfg_mgr=cfg)
            AbandonedRuns(Path(tmp) / "abandoned-runs.json").add(detail="borra todo", conversation_id="c1", engine="agy")
            app = create_app(cfg_mgr=cfg)  # a new server over the same data
            items = request(app, "GET", "/inbox", token=cfg.config.api_token)[1]["items"]
            item = next(i for i in items if i["kind"] == "abandoned")
            self.assertEqual((item["detail"], item["conversation_id"]), ("borra todo", "c1"))
            self.assertTrue(item["title"])
            self.assertTrue(AbandonedRuns(Path(tmp) / "abandoned-runs.json").dismiss(item["run_id"]))
            items = request(app, "GET", "/inbox", token=cfg.config.api_token)[1]["items"]
            self.assertFalse([i for i in items if i["kind"] == "abandoned"])

    def test_only_the_latest_are_kept_and_a_broken_file_is_not_fatal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "abandoned-runs.json"
            path.write_text("{not json", encoding="utf-8")
            store = AbandonedRuns(path)
            self.assertEqual(store.items(), [])
            for index in range(MAX_ABANDONED + 3):
                store.add(detail=str(index), conversation_id=None, engine=None)
            self.assertEqual(len(store.items()), MAX_ABANDONED)
            self.assertEqual(store.items()[-1]["detail"], str(MAX_ABANDONED + 2))


if __name__ == "__main__":
    unittest.main()
