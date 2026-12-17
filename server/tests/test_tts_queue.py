"""The local voice makes one thing at a time and does not work for clients that have already gone."""

from __future__ import annotations

import asyncio
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fakes import ScriptedRegistry
from test_engine_param import Engine

from loro_api import local_speech
from loro_api.config import ConfigManager
from loro_api.schemas import TtsRequest
from loro_api.server import create_app


class Client:
    def __init__(self, gone: bool = False) -> None:
        self.gone = gone

    async def is_disconnected(self) -> bool:
        return self.gone


def post_route(app: Any, path: str) -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path and "POST" in getattr(r, "methods", set()))


class TtsQueueTests(unittest.TestCase):
    def test_a_client_that_left_while_waiting_is_not_synthesized(self) -> None:
        made: list[str] = []
        first_started = threading.Event()
        first_may_finish = threading.Event()

        def speak(_self: object, text: str, *_args: object) -> bytes:
            made.append(text)
            if text == "primera":
                first_started.set()
                if not first_may_finish.wait(timeout=2):
                    raise AssertionError("The test did not release the first synthesis")
            time.sleep(0.15)  # Simulate slow synthesis in the worker thread.
            return b"RIFF"

        temp = Path(tempfile.mkdtemp())
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(Engine())):
            app = create_app(ConfigManager(temp / "data"))
        tts = post_route(app, "/tts")
        gate = tts.__closure__[tts.__code__.co_freevars.index("tts_gate")].cell_contents
        queued = asyncio.Event()
        original_acquire = gate.acquire

        async def acquire() -> bool:
            if gate.locked():
                queued.set()
            return await original_acquire()

        async def run() -> list[int]:
            first = asyncio.create_task(tts(TtsRequest(text="primera", voice="local"), Client()))
            self.assertTrue(await asyncio.to_thread(first_started.wait, 1))
            gone = Client()
            second = asyncio.create_task(tts(TtsRequest(text="segunda", voice="local"), gone))
            await asyncio.wait_for(queued.wait(), 1)
            third = asyncio.create_task(tts(TtsRequest(text="tercera", voice="local"), Client()))
            gone.gone = True  # the phone stopped speaking while the second waited
            first_may_finish.set()
            return [response.status_code for response in await asyncio.wait_for(asyncio.gather(first, second, third), 2)]

        with patch.object(local_speech.LocalSpeech, "speak", speak), patch.object(gate, "acquire", acquire):
            statuses = asyncio.run(run())
        self.assertEqual(made, ["primera", "tercera"])
        self.assertEqual(statuses, [200, 499, 200])


if __name__ == "__main__":
    unittest.main()
