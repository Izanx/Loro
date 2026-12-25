"""A second conversation of a busy project works in its own copy and reaches the project when applied."""

import asyncio
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import CHAT_END, wait_for_stream, wait_until
from fakes import ScriptedRegistry
from posix_only import needs_symlinks
from starlette.requests import Request

from loro_api import notify_webhook, worktrees
from loro_api.config import ConfigManager
from loro_api.conversation_copies import CopyStore
from loro_api.live_run import LiveRun, current_live_run
from loro_api.orchestrator import OrchestratorProfile, save_profile
from loro_api.schemas import RelayPrepareRequest
from loro_api.server import create_app


def git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class Writer:
    """Like Claude Code: writes in its folder and goes back to it when a conversation is resumed."""

    engine_id = "agy"
    display_name = "Writer"
    capabilities = Capabilities()

    def __init__(self) -> None:
        self.folders: dict[str, str] = {}
        self.hold: dict[str, asyncio.Event] = {}
        self.runs: dict[str, LiveRun] = {}

    def is_available(self, _config: object) -> bool:
        return True

    async def read_messages(self, *_args: object) -> list[dict[str, str]]:
        return [{"role": "user", "text": "Objetivo"}, {"role": "assistant", "text": "Trabajando"}]

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        if (run := current_live_run()) is not None:
            self.runs[prompt] = run
        state = ctx.load_state()
        cid = kwargs["conversation_id"] or f"c-{prompt}"[:30].replace("\n", " ")
        folder = self.folders.setdefault(cid, kwargs["workdir"] or state["workdir"])
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, conversation_id=cid, prompt=prompt, text="", steps=[])
            try:
                # An orchestrator or a handover sends long instructions: those write a file with a fixed name.
                name = prompt if len(prompt) < 40 and "\n" not in prompt else "encargo"
                (Path(folder) / f"{name}.txt").write_text(name, encoding="utf-8")
                yield {"type": "init", "conversation_id": cid}
                if prompt in self.hold:
                    await self.hold[prompt].wait()
                yield {"type": "done", "conversation_id": cid, "response": prompt}
            finally:
                ctx.runtime["running"] = False


class CopySafetyTests(unittest.TestCase):
    @needs_symlinks()
    def test_a_copy_runs_no_hooks_keeps_links_as_links_and_does_not_lose_work(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            project = root / "repo"
            project.mkdir()
            git(project, "init", "-q", "-b", "main")
            git(project, "commit", "-q", "--allow-empty", "-m", "init")
            hook = project / ".git" / "hooks" / "post-checkout"
            hook.write_text(f"#!/bin/sh\ntouch '{root}/hook-ran'\n", encoding="utf-8")
            hook.chmod(0o755)
            (root / "secret").write_text("clave", encoding="utf-8")
            (project / "enlace").symlink_to(root / "secret")
            store = CopyStore(root / "data" / "copies.json", root / "data" / "copies")
            copy = store.create(str(project))
            self.assertFalse((root / "hook-ran").exists())
            self.assertTrue((Path(copy.workdir) / "enlace").is_symlink())
            (Path(copy.workdir) / "nuevo.txt").write_text("trabajo", encoding="utf-8")
            store.drop(copy)
            kept = root / "data" / "copies-removed" / f"{copy.id}.patch"
            self.assertIn("nuevo.txt", kept.read_text(encoding="utf-8"))


    def test_a_project_in_a_subfolder_sees_its_files_from_its_own_folder(self) -> None:
        """REV10-A5: a post granted «docs» in repo/app applied repo/docs by itself and never app/docs."""
        from loro_api.team_posts import in_zones

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            project = root / "repo" / "app"
            project.mkdir(parents=True)
            git(root / "repo", "init", "-q", "-b", "main")
            (project / "a.txt").write_text("uno", encoding="utf-8")
            git(root / "repo", "add", "-A")
            git(root / "repo", "commit", "-q", "-m", "init")
            copy = CopyStore(root / "data" / "copies.json", root / "data" / "copies").create(str(project))
            files = copy.in_project(["app/docs/guia.md", "docs/fuera.md"])
            self.assertEqual(files, ["docs/guia.md", "../docs/fuera.md"])
            self.assertTrue(in_zones(files[:1], ["docs"]))
            self.assertFalse(in_zones(files[1:], ["docs"]))
            whole = CopyStore(root / "data2" / "copies.json", root / "data2" / "copies").create(str(root / "repo"))
            self.assertEqual(whole.in_project(["docs/x.md"]), ["docs/x.md"])

class CopyOverTheServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        (self.project / "base.txt").write_text("v1", encoding="utf-8")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = Writer()
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = create_app(cfg_mgr=self.cfg)
        self.incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.received: list[dict[str, Any]] = []
        self.incoming.put_nowait({"type": "websocket.connect"})

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "websocket.send":
                self.received.append(json.loads(message["text"]))

        headers = [(b"host", b"loro.local"), (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())]
        scope = {"type": "websocket", "path": "/ws/chat", "raw_path": b"/ws/chat", "query_string": b"", "root_path": "",
                 "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000),
                 "server": ("loro.local", 80), "subprotocols": []}
        self.socket = asyncio.create_task(self.app(scope, self.incoming.get, send))

    async def asyncTearDown(self) -> None:
        for event in self.engine.hold.values():
            event.set()
        try:
            for prompt in self.engine.hold:
                if any(e.get("stream_id") == prompt and e["type"] == "init" for e in self.received):
                    await wait_for_stream(self.received, prompt, *CHAT_END)
                    await asyncio.wait_for(self.engine.runs[prompt].wait_finished(), 5)
        finally:
            self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(self.socket, 5)

    async def chat(self, prompt: str, conversation: str | None = None) -> None:
        message = {"type": "chat", "prompt": prompt, "client_message_id": prompt, "workdir": str(self.project),
                   "conversation_id": conversation}
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})
        kinds = (*CHAT_END, "init") if prompt in self.engine.hold else CHAT_END
        await wait_for_stream(self.received, prompt, *kinds)
        if prompt not in self.engine.hold and (run := self.engine.runs.get(prompt)) is not None:
            await asyncio.wait_for(run.wait_finished(), 5)

    async def post(self, path: str) -> int:
        status = 0
        sent = False

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if sent:
                await asyncio.Future()  # The client remains connected until the response ends.
            sent = True
            return {"type": "http.request", "body": b"{}", "more_body": False}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
                 "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
                 "headers": [(b"host", b"loro.local"), (b"content-length", b"2"), (b"content-type", b"application/json"),
                             (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())],
                 "client": ("203.0.113.7", 50000), "server": ("loro.local", 80)}
        await asyncio.wait_for(self.app(scope, receive, send), 20)
        return status

    async def inbox(self) -> tuple[int, list[dict[str, Any]]]:
        status = 0
        body = bytearray()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            else:
                body.extend(message.get("body", b""))

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
                 "path": "/inbox", "raw_path": b"/inbox", "query_string": b"", "root_path": "",
                 "headers": [(b"host", b"loro.local"), (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())],
                 "client": ("203.0.113.7", 50000), "server": ("loro.local", 80)}
        await asyncio.wait_for(self.app(scope, receive, send), 20)
        return status, json.loads(body)["items"]

    def last(self, stream: str) -> dict[str, Any]:
        return [m for m in self.received if m.get("stream_id") == stream][-1]

    def copies(self) -> CopyStore:
        return CopyStore(self.cfg.data_dir / "copies.json", self.cfg.data_dir / "copies")

    async def test_the_second_conversation_works_apart_until_applied(self) -> None:
        self.engine.hold["primera"] = asyncio.Event()
        await self.chat("primera")
        await self.chat("segunda")
        self.assertTrue((self.project / "primera.txt").exists())
        self.assertFalse((self.project / "segunda.txt").exists())
        done = self.last("segunda")
        self.assertEqual((done["type"], done["sandbox"]["files"]), ("done", ["segunda.txt"]))
        self.assertTrue(any(m.get("tool_name") == "separate_copy" for m in self.received))

        status, items = await self.inbox()
        waiting = [i for i in items if i["kind"] == "changes"]
        self.assertEqual((status, [i["conversation_id"] for i in waiting]), (200, ["c-segunda"]))
        self.assertIn("segunda.txt", waiting[0]["detail"])
        self.assertIn("aprobación", notify_webhook.notice_for(done))

        await self.chat("sigue", "c-segunda")  # a later turn of that conversation stays in its copy
        self.assertEqual(self.last("sigue")["sandbox"]["files"], ["segunda.txt", "sigue.txt"])

        count = self.endpoint("/inbox/count", "GET")
        self.assertEqual((await count())["count"], 1)
        self.assertEqual(await self.post(f"/sandbox/{done['sandbox']['id']}/apply"), 200)
        self.assertEqual((await count())["count"], 0)
        await wait_until(lambda: sum(event["type"] == "inbox_update" for event in self.received) == 1,
                         "the inbox update after applying")
        self.assertEqual((self.project / "segunda.txt").read_text(encoding="utf-8"), "segunda")
        self.assertIsNone(self.copies().draft(self.copies().of_conversation("c-segunda")))

        (self.project / "base.txt").write_text("v2", encoding="utf-8")
        await self.chat("despues", "c-segunda")  # with nothing pending, the copy catches up with the project
        copy = self.copies().of_conversation("c-segunda")
        self.assertEqual((Path(copy.workdir) / "base.txt").read_text(encoding="utf-8"), "v2")
        status, items = await self.inbox()
        self.assertEqual((status, [i["kind"] for i in items]), (200, ["changes"]))
        self.assertEqual((await count())["count"], 1)
        self.assertEqual(await self.post(f"/sandbox/{copy.id}/discard"), 200)
        self.assertEqual((await count())["count"], 0)
        await wait_until(lambda: sum(event["type"] == "inbox_update" for event in self.received) == 2,
                         "the inbox update after discarding")
        self.assertIsNone(self.copies().draft(self.copies().of_conversation("c-segunda")))

    async def test_a_shared_project_has_no_copies_but_a_conversation_still_runs_once(self) -> None:
        self.cfg.config.shared_folders = [str(self.project)]
        self.engine.hold["primera"] = asyncio.Event()
        await self.chat("primera")
        await self.chat("segunda")
        self.assertTrue((self.project / "segunda.txt").exists())
        self.assertNotIn("sandbox", self.last("segunda"))
        await self.chat("repetida", "c-primera")
        self.assertEqual(self.last("repetida")["error_kind"], "busy")

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    async def test_an_orchestration_and_a_handover_work_apart_in_a_busy_project(self) -> None:
        save_profile(self.cfg.data_dir / "orchestrator.json",
                     OrchestratorProfile.from_dict({"principal": {"engine": "agy"}}))
        self.engine.hold["primera"] = asyncio.Event()
        await self.chat("primera")

        body = json.dumps({"prompt": "organiza", "workdir": str(self.project)}).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)
        events = [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]
        done = events[-1]
        self.assertEqual((done["type"], done["sandbox"]["files"]), ("done", ["organiza.txt"]))
        self.assertFalse((self.project / "organiza.txt").exists())
        detail = await self.endpoint("/orchestrations/{orchestration_id}", "GET")(done["orchestration_id"])
        self.assertEqual(detail["sandbox"]["files"], ["organiza.txt"])
        self.assertEqual(detail["orchestration"]["workdir"], str(self.project))

        await self.endpoint("/tasks/relays", "POST")(RelayPrepareRequest(
            request_id="relevo_1", source_engine="agy", source_conversation_id="c-primera", target_engine="claude",
            title="Tarea", goal="Seguir", approved_packet=f"Trabaja en {self.project}\nsigue", target_workdir=str(self.project),
        ))
        response = await self.endpoint("/tasks/relays/{request_id}/stream", "POST")("relevo_1")
        events = [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]
        done = next(e for e in events if e["type"] == "done")
        self.assertEqual(done["sandbox"]["files"], ["encargo.txt"])
        self.assertFalse((self.project / "encargo.txt").exists())

    async def test_a_handover_asked_to_go_in_a_copy_does_so_even_when_the_project_is_free(self) -> None:
        # WEB-FU-01: the owner chose «Continue in a copy» while the orchestration worked; it ended before the handover started.
        await self.endpoint("/tasks/relays", "POST")(RelayPrepareRequest(
            request_id="relevo_copia", source_engine="agy", source_conversation_id="c-x", target_engine="claude",
            title="Tarea", goal="Seguir", approved_packet=f"Trabaja en {self.project}\nsigue", target_workdir=str(self.project),
        ))
        response = await self.endpoint("/tasks/relays/{request_id}/stream", "POST")("relevo_copia", copy=True)
        events = [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]
        done = next(e for e in events if e["type"] == "done")
        self.assertEqual(done["sandbox"]["files"], ["encargo.txt"])
        self.assertFalse((self.project / "encargo.txt").exists())

    async def test_a_refused_message_says_why_and_offers_a_copy(self) -> None:
        await self.chat("antigua")  # worked in the project folder
        self.engine.hold["larga"] = asyncio.Event()
        await self.chat("larga")
        await self.chat("sigue", "c-antigua")
        refused = self.last("sigue")
        self.assertEqual((refused["error_kind"], refused["can_copy"]), ("busy", True))
        self.assertIn("conversación nueva", refused["message"])
        await self.chat("otra-vez", "c-larga")  # the one that is working: a copy would not help
        self.assertNotIn("can_copy", self.last("otra-vez"))

        self.cfg.config.sandbox_turns = True
        await self.chat("con-sandbox", "c-antigua")  # waiting would not help either
        self.assertEqual(self.last("con-sandbox")["error_kind"], "sandbox_fixed")

    async def test_the_changes_can_be_left_in_a_branch_instead_of_approved(self) -> None:
        self.cfg.config.sandbox_turns = True
        self.cfg.config.copy_changes = "branch"
        await self.chat("rama")
        done = self.last("rama")
        self.assertEqual(done["type"], "done", done)
        self.assertIn("sandbox", done)
        branch = done["sandbox"]["branch"]
        self.assertEqual(done["sandbox"]["files"], ["rama.txt"])
        self.assertFalse((self.project / "rama.txt").exists())
        self.assertEqual([i for i in (await self.inbox())[1] if i["kind"] == "changes"], [])

        await self.chat("sigue", "c-rama")  # not merged yet: the copy keeps its work and the branch grows
        self.assertEqual(self.last("sigue")["sandbox"]["files"], ["rama.txt", "sigue.txt"])
        copy = self.copies().of_conversation("c-rama")
        self.assertTrue((Path(copy.workdir) / "rama.txt").exists())

        git(self.project, "merge", "-q", "--no-edit", branch)
        self.assertEqual((self.project / "rama.txt").read_text(encoding="utf-8"), "rama")
        self.assertIsNone(self.copies().in_branch(copy))

        git(self.project, "switch", "-q", branch)  # checked out by the user: it is not moved under their feet
        await self.chat("ocupada", "c-rama")
        self.assertTrue(self.last("ocupada")["sandbox"]["branch_failed"])

    async def test_the_sandbox_isolates_new_conversations_and_refuses_the_ones_it_cannot(self) -> None:
        await self.chat("antigua")
        self.cfg.config.sandbox_turns = True
        await self.chat("nueva")
        self.assertFalse((self.project / "nueva.txt").exists())
        self.assertEqual(self.last("nueva")["sandbox"]["files"], ["nueva.txt"])
        await self.chat("otra-vez", "c-antigua")
        self.assertEqual(self.last("otra-vez")["type"], "error")
        self.assertFalse((self.project / "otra-vez.txt").exists())


class OfferedTests(unittest.TestCase):
    def test_a_copy_whose_changes_cannot_be_read_or_saved_is_not_deleted(self) -> None:
        """Review 0.9.0: `drop` promised «never just lost» and removed it all the same."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base = Path(tmp).resolve()
            repo = base / "repo"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "a").write_text("a", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "i"], check=True)
            store = CopyStore(base / "copies.json", base / "copies")
            copy = store.create(str(repo))
            Path(copy.root, "trabajo.txt").write_text("horas", encoding="utf-8")
            with mock.patch.object(worktrees, "collect", side_effect=worktrees.WorktreeError("broken")):
                kept = store.drop(copy)
            assert kept is not None
            self.assertEqual((kept / "trabajo.txt").read_text(encoding="utf-8"), "horas")
            self.assertIsNone(store.get(copy.id))

    def test_a_busy_git_does_not_stop_a_conversation_from_opening(self) -> None:
        from loro_api import worktrees
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            store = CopyStore(Path(folder) / "copies.json", Path(folder) / "trees")
            copy = mock.Mock(id="c1")
            with mock.patch.object(store, "draft", side_effect=worktrees.WorktreeError("index.lock: File exists")):
                self.assertIsNone(store.offered(copy))
            with mock.patch.object(store, "draft", return_value=None), \
                    mock.patch.object(store, "in_branch", return_value={"id": "c1"}):
                self.assertEqual(store.offered(copy), {"id": "c1"})


if __name__ == "__main__":
    unittest.main()
