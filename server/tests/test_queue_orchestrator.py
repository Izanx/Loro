"""C-105: a message for an orchestration waits in the server's queue, shared by the phone and the web, and goes out
as that orchestration's next turn when its current one ends."""

import asyncio
import unittest
from typing import Any

import test_busy_project
from asgi_client import wait_until


class QueueForOrchestrationTests(test_busy_project.BusyProjectTests):
    # Only this file's tests: the inherited ones run in their own module.
    locals().update({name: None for name in dir(test_busy_project.BusyProjectTests) if name.startswith("test_")})

    async def orchestration_id(self) -> str:
        status, _, listing = await self.request("GET", "/orchestrations")
        self.assertEqual(status, 200)
        return str((listing["orchestrations"] if isinstance(listing, dict) else listing)[0]["id"])

    async def queue_items(self) -> list[dict[str, Any]]:
        _, _, queue = await self.request("GET", "/queue")
        return list(queue["items"])

    async def test_it_waits_while_the_orchestration_works_and_goes_out_after(self) -> None:
        await self.start_orchestration()
        oid = await self.orchestration_id()
        status, _, snapshot = await self.request("POST", "/queue", {
            "prompt": "siguiente", "engine": "orchestrator", "conversation_id": oid})
        self.assertEqual(status, 200)
        item = snapshot["items"][-1]
        self.assertEqual((item["engine"], item["conversation_id"], item["waiting_for"]), ("orchestrator", oid, "own_turn"))
        self.assertEqual(item["workdir"], str(self.project))  # the orchestration's own folder, whatever the client said

        self.engine.hold["organiza"].set()  # the first turn ends: the queue sends the next one
        for _ in range(100):
            if not await self.queue_items():
                break
            await asyncio.sleep(0.05)
        self.assertEqual(await self.queue_items(), [])
        await wait_until(lambda: any("siguiente" in call["prompt"] for call in self.engine.calls),
                         "the queued message reached the orchestration's principal")

    async def test_an_orchestration_that_does_not_exist_is_refused(self) -> None:
        status, _, _ = await self.request("POST", "/queue", {
            "prompt": "x", "engine": "orchestrator", "conversation_id": "no-existe"})
        self.assertEqual(status, 404)
        self.assertEqual(await self.queue_items(), [])

    async def test_without_an_orchestration_it_is_refused(self) -> None:
        status, _, _ = await self.request("POST", "/queue", {"prompt": "x", "engine": "orchestrator"})
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
