"""A background report that cannot reach the principal stops retrying and waits in «Waiting for you» (REV-066)."""

import asyncio
from typing import Any
from unittest import mock

import test_background_delegation as base
from fakes import JsonBody, ScriptedRegistry
from fastapi import HTTPException

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.orchestrator import OrchestrationStore


class SlowTeam(base.Team):
    """The base team, whose principal can be kept busy or made to fail when it gets the report."""

    def __init__(self) -> None:
        super().__init__()
        self.principal_may_answer = asyncio.Event()
        self.principal_waiting = asyncio.Event()
        self.principal_down = False
        self.report_attempts = 0

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        executor = "crea el informe" in prompt and "executor=" not in ctx.system_wrapper
        if not executor and "espera" in prompt:
            self.principal_waiting.set()
            await self.principal_may_answer.wait()
        if not executor and "Hecho: informe.txt" in prompt:
            self.report_attempts += 1
            if self.principal_down:
                yield {"type": "error", "message": "Sin cuota"}
                return
        async for event in super().stream_prompt(**kwargs):
            yield event


class ReportDeliveryTests(base.BackgroundDelegationTests):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.engine = SlowTeam()
        for patcher in (
            mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine)),
            mock.patch("loro_api.routes.background.BACKGROUND_RETRY_SECONDS", 0.05),
            mock.patch("loro_api.routes.background.REPORT_BUSY_WAIT_SECONDS", 0.4),
            mock.patch("loro_api.routes.background.REPORT_START_ATTEMPTS", 3),
            mock.patch("loro_api.routes.background.REPORT_DELIVER_CHECK_SECONDS", 3),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)

    # The base class's tests run in their own module.
    test_the_principal_stays_free_and_gets_the_report_later = None  # type: ignore[assignment]
    test_background_work_can_be_stopped_and_is_listed_as_waiting = None  # type: ignore[assignment]

    async def undelivered(self, app: Any = None) -> list[dict[str, Any]]:
        app = app or self.app
        inbox = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/inbox")
        return [item for item in (await inbox())["items"] if item["kind"] == "undelivered"]

    async def delegate(self) -> str:
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        self.assertEqual(done["background"], 1)
        return str(done["orchestration_id"])

    async def wait_for_entry(self) -> dict[str, Any]:
        found: list[dict[str, Any]] = []

        async def listed() -> bool:
            found[:] = await self.undelivered()
            return bool(found)

        await self.until(listed)
        return found[0]

    async def test_a_busy_project_is_waited_for_until_the_limit_and_then_delivered_by_hand(self) -> None:
        oid = await self.delegate()
        talking = asyncio.create_task(self.turn("espera un momento", oid))  # the user keeps the principal busy
        await asyncio.wait_for(self.engine.principal_waiting.wait(), 5)
        self.engine.executor_may_finish.set()

        entry = await self.wait_for_entry()
        self.assertEqual(entry["conversation_id"], oid)
        self.assertIn("ocupado con otro turno", entry["detail"])
        self.assertEqual(self.engine.report_attempts, 0)

        deliver = self.endpoint("/orchestrations/{orchestration_id}/reports/{report_id}/deliver", "POST")
        with self.assertRaises(HTTPException) as busy:
            await deliver(oid, entry["report_id"])
        self.assertEqual(busy.exception.status_code, 409)
        self.assertIn("busy", str(busy.exception.detail))  # translated by the error handler
        self.assertEqual(len(await self.undelivered()), 1)  # still waiting after a failed try

        self.engine.principal_may_answer.set()
        await asyncio.wait_for(talking, 20)
        answer = await deliver(oid, entry["report_id"])
        self.assertTrue(answer["ok"])
        self.assertEqual(self.engine.report_attempts, 1)
        self.assertIn("Hecho: informe.txt", self.engine.principal_prompts[-1])
        self.assertFalse(answer["running"])  # the principal took it within the check
        self.assertEqual(await self.undelivered(), [])

    async def test_a_principal_that_cannot_start_is_tried_a_few_times_and_the_reason_is_kept(self) -> None:
        self.engine.principal_down = True
        oid = await self.delegate()
        self.engine.executor_may_finish.set()

        entry = await self.wait_for_entry()
        self.assertEqual(self.engine.report_attempts, 3)
        self.assertIn("Sin cuota", entry["detail"])

        deliver = self.endpoint("/orchestrations/{orchestration_id}/reports/{report_id}/deliver", "POST")
        with self.assertRaises(HTTPException) as failed:
            await deliver(oid, entry["report_id"])
        self.assertIn("Sin cuota", str(failed.exception.detail))
        self.assertEqual(self.engine.report_attempts, 4)  # «Deliver now» tries once

        dismiss = self.endpoint("/inbox/dismiss", "POST")
        self.assertTrue((await dismiss(JsonBody({"run_id": entry["run_id"]})))["ok"])
        self.assertEqual(await self.undelivered(), [])

    async def test_a_pending_report_survives_a_restart(self) -> None:
        oid = await self.delegate()
        talking = asyncio.create_task(self.turn("espera un momento", oid))
        await asyncio.wait_for(self.engine.principal_waiting.wait(), 5)
        with mock.patch("loro_api.routes.background.REPORT_BUSY_WAIT_SECONDS", 60):
            self.engine.executor_may_finish.set()
            store = OrchestrationStore(self.cfg.data_dir / "orchestrations.sqlite3")

            async def saved() -> bool:
                return bool(await asyncio.to_thread(store.pending_reports))

            await self.until(saved)
            # The server goes down while the report waits: a new one reads it from disk.
            restarted = server.create_app(cfg_mgr=ConfigManager(data_dir=self.cfg.data_dir))
            found: list[dict[str, Any]] = []

            async def listed() -> bool:
                found[:] = await self.undelivered(restarted)
                return bool(found)

            await self.until(listed)
            self.assertEqual(found[0]["conversation_id"], oid)
            self.assertEqual(found[0]["title"], "Informe sin entregar")
            self.assertIn("se reinició", found[0]["detail"])
            self.assertEqual(await self.undelivered(), [])  # this server is still trying, so it does not list it
            self.engine.principal_may_answer.set()
            await asyncio.wait_for(talking, 20)

            async def delivered() -> bool:
                return self.engine.report_attempts == 1 and not await self.undelivered(restarted)

            await self.until(delivered)


if __name__ == "__main__":
    import unittest

    unittest.main()
