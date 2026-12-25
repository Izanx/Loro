"""C-32 reopened: «Send now» with an orchestration holding the project always asks first, and a message taken
out of the queue is never lost without a trace."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import test_busy_project
from asgi_client import CHAT_END, wait_for_stream, wait_until
from test_busy_project import PlanWriter

from loro_api.prompt_queue import (
    STOPPED,
    STOPS_ORCHESTRATION,
    PromptQueue,
    QueueRequest,
    QueueStore,
)


class SlowPlanWriter(PlanWriter):
    """Its read-only answers can be held too, and one prompt fails before the engine takes it (no `init`)."""

    async def stream_prompt(self, **kwargs: Any) -> Any:
        prompt = kwargs["prompt"]
        if prompt == "falla":
            self.calls.append({"prompt": prompt, "mode": kwargs["mode"], "read_only": None, "wrapper": ""})
            yield {"type": "error", "message": "No se encontró la conversación"}
            return
        if prompt == "trabaja y falla":  # an engine resuming a conversation: no `init`, but it worked
            self.calls.append({"prompt": prompt, "mode": kwargs["mode"], "read_only": None, "wrapper": ""})
            yield {"type": "status", "state": "tool", "tool_name": "edit_file", "detail": "migra.sql"}
            yield {"type": "error", "message": "Límite de uso alcanzado"}
            return
        async for event in super().stream_prompt(**kwargs):
            yield event


class SendNowWithOrchestrationTests(test_busy_project.BusyProjectTests):
    """The real case: an orchestration works in the folder and a normal conversation of the project has a
    message waiting. That conversation's own read-only turn (C-32) started first, so it is the first turn in the
    way: before the fix «Send now» saw only it, gave no 409 and the orchestration went on."""

    # Only this file's tests: the inherited ones run in their own module.
    locals().update({name: None for name in dir(test_busy_project.BusyProjectTests) if name.startswith("test_")})

    async def asyncSetUp(self) -> None:
        with mock.patch("test_busy_project.PlanWriter", SlowPlanWriter):
            await super().asyncSetUp()

    async def queue_items(self) -> list[dict[str, Any]]:
        _, _, queue = await self.request("GET", "/queue")
        return list(queue["items"])

    async def busy_with_orchestration_behind_a_read_only_turn(self) -> str:
        await self.chat("antigua")
        self.engine.hold["bloquea"] = asyncio.Event()
        await self.chat("bloquea", "")  # another conversation holds the folder
        self.engine.hold["lee"] = asyncio.Event()
        await self.chat("lee", "c-antigua")  # so this one starts read-only beside it, and keeps working
        self.engine.hold["bloquea"].set()
        await asyncio.wait_for(self.engine.runs["bloquea"].wait_finished(), 5)
        await self.start_orchestration()  # the folder is free again: the orchestration takes it
        return await self.queue_for("c-antigua", "espera")

    async def test_send_now_asks_before_stopping_the_orchestration(self) -> None:
        item = await self.busy_with_orchestration_behind_a_read_only_turn()
        self.assertEqual([i["id"] for i in await self.queue_items()], [item])

        status, headers, _ = await self.request("POST", f"/queue/{item}/now")
        self.assertEqual((status, headers.get("x-loro-error")), (409, STOPS_ORCHESTRATION))
        self.assertEqual([i["id"] for i in await self.queue_items()], [item])  # still waiting
        assert self.orchestration is not None
        self.assertFalse(self.orchestration.done())
        self.assertFalse(any(e["type"] == "cancelled" for e in self.stream("lee")))  # nothing was stopped

        status, _, _ = await self.request("POST", f"/queue/{item}/now", {"stop": True})
        self.assertEqual(status, 200)
        for event in self.engine.hold.values():  # the stopped engines let go
            event.set()
        events = await asyncio.wait_for(self.orchestration, 10)
        self.assertIn(events[-1]["type"], ("cancelled", "done", "error"))
        await wait_for_stream(self.received, item, *CHAT_END)
        self.assertEqual(await self.queue_items(), [])
        self.assertTrue((self.project / "espera.txt").exists())  # it went out once both had stopped

    async def test_a_message_that_cannot_start_goes_back_to_the_queue(self) -> None:
        await self.chat("antigua")
        item = await self.queue_for("c-antigua", "falla")
        await wait_for_stream(self.received, item, "error")

        items = await self.queue_items()
        self.assertEqual([i["id"] for i in items], [item])  # back in the queue, not lost
        _, _, queue = await self.request("GET", "/queue")
        self.assertEqual(queue["paused"], STOPPED)  # waiting for the user, like after a failed turn
        error = next(e for e in self.stream(item) if e["type"] == "error")
        self.assertTrue(error["requeued"])  # and the conversation that follows it is told

    async def test_a_message_the_engine_worked_on_never_goes_back(self) -> None:
        """REV10-A7: it ran a second time (a migration, say) when the queue came back."""
        await self.chat("antigua")
        item = await self.queue_for("c-antigua", "trabaja y falla")
        await wait_for_stream(self.received, item, "error")
        self.assertEqual(await self.queue_items(), [])
        error = next(e for e in self.stream(item) if e["type"] == "error")
        self.assertNotIn("requeued", error)


class DispatchNeverLosesTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_start_that_fails_puts_the_message_back(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            async def reserve(_item: dict[str, Any]) -> object:
                return object()

            async def start(_item: dict[str, Any], _slot: Any) -> None:
                raise RuntimeError("no arranca")

            async def cancel(_item: dict[str, Any]) -> bool:
                return False

            async def quota(_engine: str, _model: str) -> None:
                return None

            queue = PromptQueue(QueueStore(Path(tmp) / "q.sqlite3"), default_workdir=lambda: tmp,
                                reserve=reserve, start=start, cancel=cancel, quota_remaining=quota)
            queue.initialize()
            with self.assertLogs("loro-api", "ERROR"):
                queue.add(QueueRequest(prompt="hola", engine="agy", workdir=tmp))
                await wait_until(lambda: queue.snapshot()["paused"] == STOPPED, "failed dispatch to stop the queue")
            snapshot = queue.snapshot()
            self.assertEqual([i["prompt"] for i in snapshot["items"]], ["hola"])
            self.assertEqual(snapshot["paused"], STOPPED)


if __name__ == "__main__":
    unittest.main()
