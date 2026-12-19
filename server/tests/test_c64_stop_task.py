"""C-64: the owner stops ONE running task, with an optional reason; only that executor stops, its work is kept as a
patch and the principal is told why, so it does not launch the same task again. Also C-61/C-65: while it works,
the live view says its real step, its last actions and its activity."""

import asyncio
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import ScriptedRegistry
from starlette.requests import Request

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.orchestrator import OrchestratorProfile, save_profile


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class Team:
    """One engine as principal and executor. The executor edits a file, says something, starts a command that runs
    in a real process (what Loro ends when a task is stopped) and only finishes when that process ends."""

    engine_id = "agy"
    display_name = "Team"
    capabilities = Capabilities()

    def __init__(self) -> None:
        self.principal_prompts: list[str] = []
        self.executor_started = asyncio.Event()

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        folder = Path(kwargs["workdir"] or ctx.load_state()["workdir"])
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, prompt=prompt, text="", steps=[])
            try:
                if "crea el informe" in prompt and "executor=" not in ctx.system_wrapper:
                    (folder / "informe.txt").write_text("a medias", encoding="utf-8")
                    yield {"type": "init", "conversation_id": "c-exec"}
                    yield {"type": "status", "state": "tool", "tool_name": "edit_file", "step_index": 0,
                           "step_state": "DONE", "detail": str(folder / "informe.txt")}
                    yield {"type": "delta", "text": "Escribo el informe y lo pruebo."}
                    yield {"type": "status", "state": "tool", "tool_name": "run_command", "step_index": 1,
                           "step_state": "RUNNING", "detail": "make test"}
                    proc = await asyncio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(30)", start_new_session=True)
                    ctx.runtime["active_proc"] = proc
                    self.executor_started.set()
                    await proc.wait()
                    ctx.runtime["active_proc"] = None
                    if ctx.runtime.get("cancel_requested"):
                        yield {"type": "cancelled", "message": "Run cancelled"}
                        return
                    yield {"type": "done", "conversation_id": "c-exec", "response": "Hecho"}
                    return
                self.principal_prompts.append(prompt)
                turn = re.search(r"turn=([0-9a-f]{8,64})", ctx.system_wrapper)
                if prompt.endswith("encarga el informe") and turn:
                    answer = (f"Lo encargo.\n[[LORO:delegate turn={turn.group(1)}]]\nComprobación: make test\n"
                              "crea el informe\n[[/LORO]]")
                else:
                    answer = "Respuesta del principal."
                yield {"type": "init", "conversation_id": "c-team"}
                yield {"type": "delta", "text": answer}
                yield {"type": "done", "conversation_id": "c-team", "response": answer}
            finally:
                ctx.runtime["running"] = False


class StopOneTaskTests(unittest.IsolatedAsyncioTestCase):
    background = True

    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # a background write may still be landing when the test ends
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           check=True, capture_output=True)
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = Team()
        for patcher in (mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine)),
                        mock.patch.object(server, "BACKGROUND_RETRY_SECONDS", 0.05)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}, "background": self.background}))

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    @staticmethod
    def request(path: str, data: dict[str, Any] | None) -> Request:
        body = json.dumps(data).encode() if data is not None else b""

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        return Request({"type": "http", "method": "POST", "path": path, "headers": []}, receive)

    async def turn(self, prompt: str, orchestration_id: str = "") -> list[dict[str, Any]]:
        body = {"prompt": prompt, "workdir": str(self.project), "orchestration_id": orchestration_id}
        response = await self.endpoint("/orchestrations/stream", "POST")(self.request("/orchestrations/stream", body))
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def live(self, oid: str) -> dict[str, Any]:
        return await self.endpoint("/orchestrations/{orchestration_id}/live", "GET")(oid)

    async def stop(self, oid: str, did: str, reason: str | None) -> Any:
        stop = self.endpoint("/orchestrations/{orchestration_id}/delegations/{delegation_id}/stop", "POST")
        return await stop(oid, did, self.request("/stop", {"reason": reason} if reason is not None else None))

    async def until(self, condition: Any) -> None:
        for _ in range(300):
            if await condition():
                return
            await asyncio.sleep(0.05)
        self.fail("it never happened")

    async def start(self) -> tuple[str, str, asyncio.Task[Any] | None]:
        """A turn that delegates the report; in the foreground the turn runs on while the test stops the task."""
        runner = asyncio.create_task(self.turn("encarga el informe"))
        if self.background:
            done = (await asyncio.wait_for(runner, 20))[-1]
            oid, runner_left = done["orchestration_id"], None
        else:
            await asyncio.wait_for(self.engine.executor_started.wait(), 20)
            oid = next(iter(self.app.state.foreground_board._teams))  # the only orchestration working
            runner_left = runner
        await asyncio.wait_for(self.engine.executor_started.wait(), 20)

        async def working() -> bool:
            tasks = (await self.live(oid))["tasks"]
            return bool(tasks) and tasks[-1]["state"] == "running" and bool(tasks[-1]["now"]["activity"])

        await self.until(working)
        return oid, (await self.live(oid))["tasks"][-1]["id"], runner_left

    async def test_the_live_view_says_the_real_step_and_the_activity(self) -> None:
        oid, did, runner = await self.start()
        task = (await self.live(oid))["tasks"][-1]
        now = task["now"]
        self.assertEqual(now["step"], "Ejecutando make test")  # C-61: the real step, not «Running»
        # Newest first, before the step: what it said, then its edit (in the foreground Loro also adds the
        # files it saw change as one more step).
        self.assertEqual(now["recent"][0], {"kind": "text", "text": "Escribo el informe y lo pruebo.",
                                            "at": now["recent"][0]["at"]})
        self.assertEqual(now["recent"][-1]["label"], "Editando")
        self.assertTrue(now["recent"][-1]["detail"].endswith("informe.txt"))
        kinds = [a["kind"] for a in now["activity"]]  # C-65, oldest first
        self.assertEqual((kinds[0], kinds[-2:]), ("tool", ["text", "tool"]))
        self.assertEqual(task["verification"], "make test")  # C-65: from the delegation's meta
        detail = await self.endpoint("/orchestrations/{orchestration_id}/delegations/{delegation_id}", "GET")(oid, did)
        self.assertEqual(len(detail["activity"]), len(now["activity"]))
        await self.stop(oid, did, "")
        if runner is not None:
            await asyncio.wait_for(runner, 20)

    async def test_stopping_one_task_with_a_reason_tells_the_principal_and_keeps_a_patch(self) -> None:
        oid, did, runner = await self.start()
        answer = await self.stop(oid, did, "  usa   otro nombre de archivo ")
        self.assertEqual(answer, {"ok": True, "stopped": True})
        if runner is not None:
            await asyncio.wait_for(runner, 20)

        async def told() -> bool:
            return any("detuvo este encargo" in p for p in self.engine.principal_prompts)

        await self.until(told)
        prompt = next(p for p in self.engine.principal_prompts if "detuvo este encargo" in p)
        self.assertIn("El dueño detuvo este encargo: usa otro nombre de archivo.", prompt)
        self.assertIn("No vuelvas a lanzar el mismo encargo tal cual", prompt)

        async def stopped() -> bool:
            return (await self.live(oid))["tasks"][-1]["state"] == "stopped"

        await self.until(stopped)
        task = (await self.live(oid))["tasks"][-1]
        self.assertTrue(task["stopped_by_owner"])
        self.assertEqual(task["stop_reason"], "usa otro nombre de archivo")
        kinds = [e["kind"] for e in task["timeline"]]
        self.assertIn("stopped_by_owner", kinds)
        self.assertNotIn("finished", kinds)
        if self.background:  # its own copy: what it did is a patch, not applied
            self.assertFalse((self.project / "informe.txt").exists())
            self.assertIn("patch_kept", kinds)
            self.assertTrue(task["report"]["patch"])
        with self.assertRaises(Exception) as ended:  # it already ended: nothing to stop
            await self.stop(oid, did, "otra vez")
        self.assertEqual(getattr(ended.exception, "status_code", None), 409)

    async def test_without_a_reason_the_principal_is_told_to_ask(self) -> None:
        oid, did, runner = await self.start()
        await self.stop(oid, did, None)
        if runner is not None:
            await asyncio.wait_for(runner, 20)

        async def told() -> bool:
            return any("sin decir por qué" in p for p in self.engine.principal_prompts)

        await self.until(told)
        self.assertIn("loro_ask_user", next(p for p in self.engine.principal_prompts if "sin decir por qué" in p))


class StopOneTaskInTheForegroundTests(StopOneTaskTests):
    """The same with a single task of a turn in the foreground (it works in the folder itself, no copy)."""

    background = False


if __name__ == "__main__":
    unittest.main()
