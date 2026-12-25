"""A turn that repeats the same failure while it edits: the owner is told once, the turn goes on, the card is in the
snapshot of the turn until it is answered, and the answer (go on, change approach, stop) does what it says. A fake Claude
Code (a Python program that writes the stream like the real one) goes through the real adapter and the real run service."""

import asyncio
import json
import sqlite3
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import wait_until
from fakes import ScriptedRegistry, python_program
from fastapi import HTTPException

from loro_api import audit
from loro_api.adapters.claude import ClaudeAdapter
from loro_api.case_bank import CaseBank
from loro_api.config import ConfigManager
from loro_api.knowledge_store import KnowledgeStore, project_key
from loro_api.server import create_app

SESSION = "01234567-89ab-cdef-0123-456789abcdef"
FAKE = textwrap.dedent('''
    import json, os, time
    def send(m): print(json.dumps(m), flush=True)
    def tool(i, name, **args):
        send({"type": "assistant", "parent_tool_use_id": None,
              "message": {"id": "u" + i, "content": [{"type": "tool_use", "id": i, "name": name, "input": args}]}})
    def result(i, text, error=False):
        send({"type": "user", "parent_tool_use_id": None, "message": {"content": [
            {"type": "tool_result", "tool_use_id": i, "content": text, "is_error": error}]}})
    send({"type": "system", "subtype": "init", "session_id": "SESSION", "model": "claude-test"})
    for n in range(1, FAILURES + 1):
        tool(f"b{n}", "Bash", command=COMMAND)
        result(f"b{n}", f"FAILED test_a in {n}.5s\\nAssertionError: 1 != 2\\n2 failed", error=True)
        tool(f"e{n}", "Edit", file_path="a.py", old_string="x", new_string="y")
        result(f"e{n}", "edited")
    deadline = time.time() + 60
    while not os.path.exists(RELEASE) and time.time() < deadline:
        time.sleep(0.05)
    send({"type": "assistant", "parent_tool_use_id": None, "message": {"id": "m", "content": [{"type": "text", "text": "listo"}]}})
    send({"type": "result", "subtype": "success", "is_error": False, "result": "listo", "usage": {}})
''')


def git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)



def attempts_of(bank: CaseBank, key: str) -> list[dict[str, Any]]:
    """The bank's attempts for a project; none yet while the server has not created the table (it is created on first write)."""
    try:
        return bank.rows("attempts", key)
    except sqlite3.OperationalError:
        return []


class LoopTurnCase(unittest.IsolatedAsyncioTestCase):
    async def start(self, *, failures: int = 3, command: str = "make test", watch: bool = True, attempts: int | None = None) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        (self.project / "a.py").write_text("x\n", encoding="utf-8")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        self.release = self.root / "release"
        script = f"FAILURES = {failures}\nCOMMAND = {command!r}\nRELEASE = {str(self.release)!r}\n" + FAKE.replace("SESSION", SESSION)
        binary = python_program(self.root, "claude", script)
        patcher = mock.patch("loro_api.adapters.claude.resolve_claude_bin", return_value=str(binary))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        patch: dict[str, Any] = {"loop_watch": watch}
        if attempts is not None:
            patch["loop_attempts"] = attempts
        self.cfg.update({"automation": patch})
        self.cfg.config.engine("claude").timeout_seconds = 120
        registry = ScriptedRegistry(ClaudeAdapter(self.cfg.data_dir))
        reg = mock.patch("loro_api.server.create_registry", return_value=registry)
        reg.start()
        self.addCleanup(reg.stop)
        self.app = create_app(cfg_mgr=self.cfg)
        self.incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.received: list[dict[str, Any]] = []
        self.incoming.put_nowait({"type": "websocket.connect"})

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "websocket.send":
                self.received.append(json.loads(message["text"]))

        headers = [(b"host", b"loro.local"), (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())]
        scope = {"type": "websocket", "path": "/ws/chat", "raw_path": b"/ws/chat", "query_string": b"", "root_path": "",
                 "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000), "server": ("loro.local", 80), "subprotocols": []}
        self.socket = asyncio.create_task(self.app(scope, self.incoming.get, send))
        self.addAsyncCleanup(self.finish)
        message = {"type": "chat", "prompt": "Arregla", "client_message_id": "Arregla", "workdir": str(self.project)}
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})

    async def finish(self) -> None:
        self.release.write_text("go", encoding="utf-8")
        await asyncio.sleep(0.3)
        self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        try:
            await asyncio.wait_for(self.socket, 10)
        except (TimeoutError, asyncio.CancelledError):
            self.socket.cancel()

    def route(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    def kinds(self) -> list[str]:
        return [e["type"] for e in self.received if e.get("stream_id") == "Arregla"]

    async def noticed(self) -> dict[str, Any]:
        await wait_until(lambda: "loop_suspected" in self.kinds(), "the card of the loop")
        return next(e for e in self.received if e["type"] == "loop_suspected")

    async def conversation(self) -> str:
        await wait_until(lambda: any(e["type"] == "init" for e in self.received), "the conversation")
        return str(next(e for e in self.received if e["type"] == "init")["conversation_id"])

    async def status(self) -> dict[str, Any]:
        body = await self.route("/status", "GET")(conversation_id=await self.conversation())
        run: dict[str, Any] = body["active_run"]
        return run

    async def answer(self, action: str, text: str = "") -> dict[str, Any]:
        reply: dict[str, Any] = await self.route("/runs/current/loop", "POST")(
            self.body(conversation_id=await self.conversation(), action=action, text=text))
        return reply

    @staticmethod
    def body(**fields: str) -> Any:
        from loro_api.routes.loops import LoopAnswer
        return LoopAnswer(**fields)

    def memory_proposals(self) -> list[dict[str, Any]]:
        store = KnowledgeStore(self.cfg.data_dir / "knowledge.sqlite3")
        store.initialize()
        return [e for e in store.entries(project=str(self.project)) if e["status"] == "pending"]


class LoopNoticeTests(LoopTurnCase):
    async def test_it_is_told_once_after_the_failing_step_and_the_turn_goes_on_to_done(self) -> None:
        with mock.patch.object(audit, "record") as record:
            await self.start(failures=4)  # a fourth equal failure must not tell again
            notice = await self.noticed()
            self.assertEqual(set(notice) - {"stream_id", "sequence", "turn_id", "seq"}, {"type", "command", "count"})
            self.assertEqual((notice["command"], notice["count"]), ("make test", 3))
            self.release.write_text("go", encoding="utf-8")
            await wait_until(lambda: "done" in self.kinds(), "the end of the turn")
        kinds = self.kinds()
        self.assertEqual(kinds.count("loop_suspected"), 1)
        at = kinds.index("loop_suspected")
        self.assertEqual(kinds[at - 1], "status")  # right after the step that triggered it
        self.assertEqual(kinds[-1], "done")  # it never goes after an event that ends the turn
        self.assertNotIn("cancelled", kinds)
        record.assert_any_call("loop_suspected", "make test")

    async def test_the_card_is_in_the_snapshot_of_the_turn_until_it_is_answered(self) -> None:
        await self.start()
        await self.noticed()
        run = await self.status()
        self.assertEqual(run["loop_notice"], {"type": "loop_suspected", "command": "make test", "count": 3})
        self.assertTrue(run["running"])
        reply = await self.answer("continue")
        self.assertEqual(reply, {"ok": True, "action": "continue"})
        self.assertIsNone((await self.status())["loop_notice"])
        self.assertEqual(self.memory_proposals(), [])  # going on leaves nothing to remember
        self.release.write_text("go", encoding="utf-8")
        await wait_until(lambda: "done" in self.kinds(), "the end of the turn")

    async def test_stop_cancels_the_turn_and_leaves_a_pending_dead_end(self) -> None:
        await self.start()
        await self.noticed()
        reply = await self.answer("stop")
        self.assertEqual((reply["ok"], reply["action"], reply["cancelled"]), (True, "stop", True))
        await wait_until(lambda: any(k in self.kinds() for k in ("cancelled", "error")), "the turn to stop")
        (proposal,) = self.memory_proposals()
        self.assertEqual((proposal["category"], proposal["status"]), ("descartado", "pending"))
        self.assertTrue(proposal["text"].startswith("Se intentó: make test · Falló porque: "))
        self.assertIn("2 failed", proposal["text"])
        self.assertNotIn("En su lugar", proposal["text"])  # nothing was said to try instead

    async def test_redirect_without_a_listening_engine_restarts_the_turn_with_the_words_of_the_owner(self) -> None:
        await self.start()
        await self.noticed()
        reply = await self.answer("redirect", "Prueba con el test aislado")
        self.assertEqual((reply["action"], reply["delivered"]), ("redirect", "restarted"))
        await wait_until(lambda: any(k in self.kinds() for k in ("cancelled", "error")), "the first turn to stop")
        (proposal,) = self.memory_proposals()
        self.assertEqual((proposal["category"], proposal["status"]), ("descartado", "pending"))
        self.assertTrue(proposal["text"].endswith("En su lugar: Prueba con el test aislado"))
        self.release.write_text("go", encoding="utf-8")
        await wait_until(lambda: any("Prueba con el test aislado" in json.dumps(e) for e in self.received) or
                         len([e for e in self.received if e["type"] == "init"]) > 1, "the turn started again")

    async def test_redirect_into_an_engine_that_listens_goes_to_the_turn_that_goes_on(self) -> None:
        await self.start()
        await self.noticed()
        with mock.patch.object(ClaudeAdapter, "hear", mock.AsyncMock(return_value=True)) as hear:
            reply = await self.answer("redirect", "Mira el import")
        self.assertEqual(reply["delivered"], "live")
        self.assertEqual(hear.await_args.args[1], "The owner says: Mira el import")
        self.assertNotIn("cancelled", self.kinds())  # the turn was not cut
        self.assertIn("En su lugar: Mira el import", self.memory_proposals()[0]["text"])
        self.release.write_text("go", encoding="utf-8")
        await wait_until(lambda: "done" in self.kinds(), "the end of the turn")

    async def test_a_wrong_answer_is_refused_and_so_is_one_for_a_turn_that_is_not_running(self) -> None:
        await self.start()
        await self.noticed()
        for fields in ({"action": "explode"}, {"action": "redirect", "text": "  "}):
            with self.assertRaises(HTTPException) as caught:
                await self.answer(**fields)
            self.assertEqual(caught.exception.status_code, 400, fields)
        with self.assertRaises(HTTPException) as nobody:
            await self.route("/runs/current/loop", "POST")(self.body(conversation_id="no-such", action="continue"))
        self.assertEqual(nobody.exception.status_code, 404)
        self.assertEqual(self.memory_proposals(), [])

    async def test_with_the_switch_off_nothing_is_emitted(self) -> None:
        await self.start(watch=False)
        await wait_until(lambda: "status" in self.kinds(), "the steps")
        await asyncio.sleep(0.8)  # the three failures have all gone by
        self.assertNotIn("loop_suspected", self.kinds())
        self.assertIsNone((await self.status())["loop_notice"])

    async def test_the_number_of_failures_comes_from_the_settings(self) -> None:
        await self.start(failures=2, attempts=2)
        notice = await self.noticed()
        self.assertEqual(notice["count"], 2)

    async def test_a_secret_in_the_command_never_reaches_the_card_or_the_snapshot(self) -> None:
        secret = "hunter2hunter2"
        with mock.patch("loro_api.run_service.project_secrets.every_value", return_value={"TOKEN": secret}):
            await self.start(command=f"deploy --key {secret}")
            notice = await self.noticed()
            run = await self.status()
        self.assertNotIn(secret, json.dumps(notice))
        self.assertNotIn(secret, json.dumps(run["loop_notice"]))

    async def test_the_attempt_that_ended_after_a_loop_is_marked_in_the_case_bank(self) -> None:
        await self.start()
        await self.noticed()
        await self.answer("stop")
        bank = CaseBank(self.cfg.data_dir, lambda: True)
        key = project_key(str(self.project)) or ""
        await wait_until(lambda: bool(attempts_of(bank, key)), "the attempt to be written")
        (attempt,) = attempts_of(bank, key)
        self.assertEqual((attempt["result"], attempt["loop_suspected"]), ("cancelled", 1))

    async def test_a_turn_without_a_loop_leaves_its_attempt_unmarked(self) -> None:
        await self.start(failures=1)
        await wait_until(lambda: "status" in self.kinds(), "the steps")
        self.release.write_text("go", encoding="utf-8")
        await wait_until(lambda: "done" in self.kinds(), "the end of the turn")
        bank = CaseBank(self.cfg.data_dir, lambda: True)
        key = project_key(str(self.project)) or ""
        await wait_until(lambda: bool(attempts_of(bank, key)), "the attempt to be written")
        self.assertEqual([a["loop_suspected"] for a in attempts_of(bank, key)], [0])


if __name__ == "__main__":
    unittest.main()
