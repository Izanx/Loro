"""Shell commands (and subagents) Claude Code leaves in the background keep its process alive after the answer.

The fake engines write what Claude Code 2.1.332 really writes (captured streams, ids and paths replaced): the end of a
task does not arrive as a `<task-notification>` in a user message but as `system` events (`task_started`,
`task_notification`, `background_tasks_changed`). Loro shows the wait as one step, tells the clients through the
`waiting_background` / `background_labels` fields of the run, never turns an answer into an error because the tasks
were silent, and, only when the user stops the turn (or it is cut), stops what the agent left running."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from fakes import python_program

from loro_api import i18n, project_secrets
from loro_api.adapters import AgentRunContext
from loro_api.adapters.claude import ClaudeAdapter
from loro_api.adapters.claude_subagents import WAIT_TOOL
from loro_api.adapters.opencode import OpenCodeAdapter
from loro_api.config import ConfigManager
from loro_api.engine_processes import kill_session_leftovers, marked_environment
from loro_api.run_service import RunService
from loro_api.run_slots import RunSlots, SessionView
from loro_api.server import create_app
from loro_api.server_shared import cancel_runtime_proc

SESSION = "01234567-89ab-cdef-0123-456789abcdef"
POSIX = unittest.skipUnless(os.name == "posix", "sessions and process groups are POSIX")

HEADER = textwrap.dedent('''
    import json, os, subprocess, sys, time
    def send(m): print(json.dumps(m), flush=True)
    def say(mid, text):
        send({"type": "assistant", "parent_tool_use_id": None,
              "message": {"id": mid, "content": [{"type": "text", "text": text}]}})
    def use(tid, name, **args):
        send({"type": "assistant", "parent_tool_use_id": None,
              "message": {"id": "u" + tid, "content": [{"type": "tool_use", "id": tid, "name": name, "input": args}]}})
    def result(**extra):
        send({"type": "result", "subtype": "success", "is_error": False, "result": "", "usage": {}, **extra})
    def init():
        send({"type": "system", "subtype": "init", "session_id": "SESSION_ID", "model": "claude-test"})
    def changed(*tasks): send({"type": "system", "subtype": "background_tasks_changed", "tasks": list(tasks)})
    def task(task_id, kind="local_bash", description="", **extra):
        return {"task_id": task_id, "run_id": "r-" + task_id, "task_type": kind, "description": description, **extra}
    def started(task_id, tool_use_id, kind="local_bash", description="", background=True, **extra):
        send({"type": "system", "subtype": "task_started", "task_id": task_id, "tool_use_id": tool_use_id,
              "task_type": kind, "description": description, "is_backgrounded": background, **extra})
    def ended(task_id, tool_use_id, status="completed", summary="", **extra):
        send({"type": "system", "subtype": "task_notification", "task_id": task_id, "tool_use_id": tool_use_id,
              "status": status, "summary": summary, "output_file": "/tmp/claude-1000/x.output", **extra})
    def launched(tool_use_id, task_id):
        send({"type": "user", "parent_tool_use_id": None,
              "tool_use_result": {"stdout": "", "stderr": "", "backgroundTaskId": task_id},
              "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use_id,
                  "content": "Command running in background with ID: " + task_id, "is_error": False}]}})
    def orphan(pidfile, mode="group"):
        """Something the agent left running, out of reach of a signal to the group of the CLI: "group" a group of its own,
        "session" a session of its own (as Claude Code runs each command), "detached" a group of its own whose parent
        is gone (as `nohup … &` of OpenCode)."""
        setup = {"group": "os.setpgid(0, 0)", "session": "os.setsid()", "detached": "os.setpgid(0, 0)"}[mode]
        code = ("import os, time\\n%s\\nopen(%r, 'w').write(str(os.getpid()))\\ntime.sleep(120)" % (setup, pidfile))
        args = [sys.executable, "-c", code]
        quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if mode == "detached":  # an intermediate process starts it and ends: it is left with no parent
            args = [sys.executable, "-c", "import subprocess\\nsubprocess.Popen(%r, **%r)" % (args, quiet)]
        subprocess.Popen(args, **quiet)  # like `nohup … >/dev/null 2>&1 &`: the pipe of the CLI is not held
        while not os.path.exists(pidfile) or not open(pidfile).read():
            time.sleep(0.05)
        return int(open(pidfile).read())
''')


def script(body: str, **values: Any) -> str:
    consts = "".join(f"{name} = {value!r}\n" for name, value in values.items())
    return (consts + HEADER + textwrap.dedent(body)).replace("SESSION_ID", SESSION)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


async def gone(pid: int, seconds: float = 20.0) -> bool:
    """Waits (the CI runner of Windows is slow) until the process is not there any more."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        await asyncio.sleep(0.1)
    return not alive(pid)


class Turn:
    """One turn of a fake engine: its events, what the run said while it went, and the run's own state."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.runtime: dict[str, Any] = {"unread_cids": set()}
        self.seen: list[tuple[str, int, list[str]]] = []  # (step_state of a wait step, waiting, labels) as it went

    def waits(self) -> list[tuple[str, str]]:
        return [(e["step_state"], e["detail"]) for e in self.events
                if e["type"] == "status" and e.get("tool_name") == WAIT_TOOL]

    def cards(self) -> dict[str, dict[str, Any]]:
        last: dict[str, dict[str, Any]] = {}
        for e in self.events:
            if e["type"] == "subagent":
                last[e["id"]] = e
        return last


class TurnCase(unittest.IsolatedAsyncioTestCase):
    """Runs a fake `claude` (or `opencode`) the way the server does."""

    def setUp(self) -> None:
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")

    async def run_turn(self, source: str, *, engine: str = "claude", timeout: int | None = None,
                       on_event: Any = None) -> Turn:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        binary = python_program(root, engine, source)
        cfg = ConfigManager(root / "data")
        if timeout is not None:
            cfg.config.engine(engine).timeout_seconds = timeout
        state: dict[str, Any] = {"engine": engine, "workdir": str(root)}
        turn = Turn()
        ctx = AgentRunContext(
            cfg=cfg.config, runtime=turn.runtime, download_registry={},
            load_state=lambda: dict(state), save_state=state.update, add_recent_workdir=lambda *_: None,
            exec_lock=asyncio.Lock(), state_lock=asyncio.Lock())
        if engine == "claude":
            adapter: Any = ClaudeAdapter(root / "data")
            patcher = mock.patch("loro_api.adapters.claude.resolve_claude_bin", return_value=str(binary))
        else:
            adapter = OpenCodeAdapter()
            patcher = mock.patch("loro_api.adapters.opencode.resolve_opencode_bin", return_value=str(binary))
        with patcher, mock.patch("loro_api.adapters.opencode.run_flags", return_value=frozenset({"--dir"})):
            async for event in adapter.stream_prompt(ctx=ctx, prompt="hola"):
                turn.events.append(event)
                if event.get("tool_name") == WAIT_TOOL:
                    turn.seen.append((event["step_state"], int(turn.runtime.get("waiting_background") or 0),
                                      list(turn.runtime.get("background_labels") or [])))
                if on_event is not None:
                    await on_event(turn, event)
        return turn


class BackgroundCommandTests(TurnCase):
    async def test_a_command_left_running_opens_a_wait_step_that_ends_with_its_notification(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("T1", "Bash", command="sleep   20\\n  && echo done", run_in_background=True)
            changed(task("b1", description="Sleep 20"))
            started("b1", "T1", description="Sleep 20")
            launched("T1", "b1")
            say("m1", "ok")
            result()
            time.sleep(0.3)
            send({"type": "system", "subtype": "task_updated", "task_id": "b1", "patch": {"status": "completed"}})
            ended("b1", "T1", summary="Background command completed (exit code 0)")
            changed()
            init()
            say("m2", "Ya terminó.")
            result(origin={"kind": "task-notification", "producer": "session-task", "runId": "r-b1"})
        '''))
        self.assertEqual(turn.waits(), [
            ("RUNNING", "One command still running in the background: sleep 20 && echo done"),
            ("DONE", "One command still running in the background: sleep 20 && echo done")])
        self.assertEqual(turn.seen[0], ("RUNNING", 1, ["sleep 20 && echo done"]))
        self.assertEqual(turn.seen[-1], ("DONE", 0, []))
        self.assertEqual(turn.runtime["waiting_background"], 0)
        self.assertEqual(turn.events[-1]["type"], "done")
        self.assertEqual(turn.events[-1]["response"], "ok\n\nYa terminó.")
        self.assertNotIn("task-notification", json.dumps(turn.events))
        self.assertEqual(turn.cards(), {})  # a command is not a subagent: no card, no ghost

    async def test_a_long_command_is_cut_to_sixty_characters(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("T1", "Bash", command="echo " + "x" * 100, run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            result()
            ended("b1", "T1"); changed()
            result()
        '''))
        self.assertEqual(turn.seen[0][2], ["echo " + "x" * 55])

    async def test_a_command_that_ends_before_the_answer_opens_no_wait_step(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("T1", "Bash", command="make", run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            ended("b1", "T1"); changed()
            say("m1", "Compilado.")
            result()
        '''))
        self.assertEqual(turn.waits(), [])
        self.assertEqual(turn.runtime["waiting_background"], 0)
        self.assertEqual(turn.events[-1]["response"], "Compilado.")

    async def test_two_commands_and_a_subagent_make_one_text_that_follows_what_is_left(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("A1", "Agent", description="Revisar la web", subagent_type="Explore", prompt="p")
            started("ag1", "A1", kind="local_agent", description="Revisar la web")
            send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "async_launched"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "A1", "content": "Lanzado"}]}})
            use("T1", "Bash", command="sleep 5", run_in_background=True)
            use("T2", "Bash", command="sleep 6", run_in_background=True)
            started("b1", "T1"); started("b2", "T2")
            changed(task("ag1", "local_agent", "Revisar la web"), task("b1"), task("b2"))
            say("m1", "Lanzado todo.")
            result()
            time.sleep(0.3)
            ended("b1", "T1"); changed(task("ag1", "local_agent", "Revisar la web"), task("b2"))
            time.sleep(0.3)
            ended("b2", "T2"); changed(task("ag1", "local_agent", "Revisar la web"))
            time.sleep(0.3)
            ended("ag1", "A1", summary="Informe de la web", summary_is_report=True)
            changed()
            result()
        '''))
        self.assertEqual([state for state, _ in turn.waits()], ["RUNNING", "RUNNING", "RUNNING", "DONE"])
        self.assertEqual(turn.waits()[0][1], "1 subagents and 2 commands still working in the background")
        self.assertEqual(turn.waits()[1][1], "1 subagents and 1 commands still working in the background")
        self.assertEqual(turn.waits()[2][1], "One subagent still working")
        self.assertEqual([waiting for _, waiting, _ in turn.seen], [3, 2, 1, 0])
        self.assertEqual(turn.seen[0][2], ["Revisar la web", "sleep 5", "sleep 6"])

    async def test_the_end_of_a_command_neither_closes_nor_creates_subagent_cards(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("A1", "Agent", description="Revisar", subagent_type="Explore", prompt="p")
            started("ag1", "A1", kind="local_agent", description="Revisar")
            send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "async_launched"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "A1", "content": "Lanzado"}]}})
            use("T1", "Bash", command="sleep 5", run_in_background=True)
            started("b1", "T1"); changed(task("ag1", "local_agent"), task("b1"))
            result()
            ended("b1", "T1"); changed(task("ag1", "local_agent"))
            time.sleep(0.2)
            ended("ag1", "A1", summary="Hecho"); changed()
            result()
        '''))
        cards = turn.cards()
        self.assertEqual(set(cards), {"A1"})  # only the Agent call has a card
        self.assertEqual(cards["A1"]["state"], "done")
        running = [e["state"] for e in turn.events if e["type"] == "subagent" and e["id"] == "A1"]
        self.assertEqual(running[0], "running")  # it was not closed by the command's end
        self.assertEqual(running[-1], "done")

    async def test_the_agent_that_stops_its_own_task_stops_it_being_counted(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("T1", "Bash", command="sleep 300", run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            use("S1", "TaskStop", task_id="b1")
            ended("b1", "T1", status="stopped", summary="sleep 300")
            changed()
            send({"type": "user", "parent_tool_use_id": None,
                  "tool_use_result": {"message": "Successfully stopped task: b1 (sleep 300)", "task_id": "b1",
                                      "task_type": "local_bash", "command": "sleep 300"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "S1",
                      "content": "{\\"message\\":\\"Successfully stopped task: b1 (sleep 300)\\"}"}]}})
            say("m1", "stopped")
            result()
        '''))
        self.assertEqual(turn.waits(), [])
        self.assertEqual(turn.events[-1]["response"], "stopped")

    async def test_tasks_a_subagent_runs_inside_itself_are_not_counted(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("A1", "Agent", description="Revisar", subagent_type="Explore", prompt="p")
            started("ag1", "A1", kind="local_agent", description="Revisar")
            send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "async_launched"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "A1", "content": "Lanzado"}]}})
            started("in1", "T9", description="sleep 15", background=True, owned_by_subagent=True, parent_task_id="ag1")
            changed(task("ag1", "local_agent"), task("in1", description="sleep 15", owned_by_subagent=True))
            say("m1", "Lanzado.")
            result()
            time.sleep(0.2)
            ended("in1", "T9", summary="sleep 15", owned_by_subagent=True)
            ended("ag1", "A1", summary="hecho", summary_is_report=True); changed()
            result()
        '''))
        self.assertEqual(turn.waits()[0], ("RUNNING", "One subagent still working"))
        self.assertEqual(turn.seen[0], ("RUNNING", 1, ["Revisar"]))

    async def test_a_subagent_ending_live_closes_its_card_with_its_report(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("A1", "Agent", description="Revisar la web", subagent_type="Explore", prompt="p")
            started("ag1", "A1", kind="local_agent", description="Revisar la web")
            send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "async_launched"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "A1", "content": "Lanzado"}]}})
            changed(task("ag1", "local_agent", "Revisar la web"))
            say("m1", "Lanzado.")
            result()
            time.sleep(0.2)
            ended("ag1", "A1", summary="Informe final de la web", summary_is_report=True)
            changed()
            init()
            say("m2", "El subagente acabó.")
            result()
        '''))
        card = turn.cards()["A1"]
        self.assertEqual((card["role"], card["state"], card["report"]), ("Revisar la web", "done", "Informe final de la web"))
        self.assertEqual([state for state, _ in turn.waits()], ["RUNNING", "DONE"])

    async def test_a_subagent_that_fails_live_leaves_a_failed_card(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("A1", "Agent", description="Revisar", subagent_type="Explore", prompt="p")
            started("ag1", "A1", kind="local_agent", description="Revisar")
            send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "async_launched"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "A1", "content": "Lanzado"}]}})
            changed(task("ag1", "local_agent"))
            result()
            ended("ag1", "A1", status="failed", summary="Agent terminated early"); changed()
            result()
        '''))
        self.assertEqual(turn.cards()["A1"]["state"], "failed")

    async def test_the_step_text_goes_through_the_secrets_filter_of_the_run(self) -> None:
        # The step is an ordinary event of the turn: the run service hides secrets in every event it relays
        # (`_slot_events`, `project_secrets.hide`), and `/status` hides them in the labels.
        turn = await self.run_turn(script('''
            init()
            use("T1", "Bash", command="deploy --token=hunter2hunter2", run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            result()
            ended("b1", "T1"); changed()
            result()
        '''))
        wait = next(e for e in turn.events if e.get("tool_name") == WAIT_TOOL)
        self.assertIn("hunter2hunter2", wait["detail"])  # the adapter does not hide: the service does, for all events

        secrets = {"TOKEN": "hunter2hunter2"}
        relayed = [project_secrets.hide(e, secrets) for e in turn.events]  # what `_slot_events` does to each event
        self.assertNotIn("hunter2hunter2", json.dumps(relayed))
        self.assertIn("«TOKEN»", json.dumps(relayed, ensure_ascii=False))
        self.assertNotIn("hunter2hunter2", json.dumps(project_secrets.hide({"labels": turn.seen[0][2]}, secrets)))


class TimeoutWhileWaitingTests(TurnCase):
    async def test_silence_after_an_answer_is_not_an_error_but_the_answer_with_a_note(self) -> None:
        turn = await self.run_turn(script('''
            init()
            use("T1", "Bash", command="python3 -m http.server", run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            say("m1", "Servidor lanzado.")
            result()
            time.sleep(120)
        '''), timeout=5)
        last = turn.events[-1]
        self.assertEqual(last["type"], "done")
        self.assertEqual(last["response"], "Servidor lanzado.\n\n"
                         "The background commands were still running after 1 minutes and were stopped.")
        self.assertEqual([state for state, _ in turn.waits()], ["RUNNING", "FAILED"])
        self.assertEqual([e["type"] for e in turn.events if e["type"] == "error"], [])
        self.assertEqual(turn.runtime["waiting_background"], 0)

    async def test_silence_without_an_answer_is_still_the_error_of_before(self) -> None:
        turn = await self.run_turn(script('''
            init()
            time.sleep(120)
        '''), timeout=2)
        self.assertEqual(turn.events[-1]["type"], "error")
        self.assertIn("did not answer in 2 seconds", turn.events[-1]["message"])

    async def test_silence_after_an_answer_with_nothing_left_is_the_error_of_before(self) -> None:
        turn = await self.run_turn(script('''
            init()
            say("m1", "Hecho.")
            result()
            time.sleep(120)
        '''), timeout=2)
        self.assertEqual(turn.waits(), [])
        self.assertEqual(turn.events[-1]["type"], "error")


class StoppingTests(TurnCase):
    async def test_stopping_while_waiting_cancels_the_turn_and_fails_the_step(self) -> None:
        async def stop(turn: Turn, event: dict[str, Any]) -> None:
            if event.get("tool_name") == WAIT_TOOL and event["step_state"] == "RUNNING":
                await cancel_runtime_proc(turn.runtime)

        turn = await self.run_turn(script('''
            init()
            use("T1", "Bash", command="sleep 600", run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            say("m1", "Hecho.")
            result()
            time.sleep(120)
        '''), on_event=stop)
        self.assertEqual(turn.events[-1]["type"], "cancelled")
        self.assertEqual([state for state, _ in turn.waits()], ["RUNNING", "FAILED"])
        self.assertEqual(turn.runtime["waiting_background"], 0)

    @POSIX
    async def test_stopping_a_claude_turn_stops_what_it_left_outside_its_group(self) -> None:
        for mode in ("group", "session", "detached"):
            with self.subTest(mode=mode):
                await self.stop_claude_with(mode)

    async def stop_claude_with(self, mode: str) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        pidfile = str(Path(folder.name) / "orphan.pid")
        pids: list[int] = []
        self.addCleanup(lambda: [os.kill(p, 9) for p in pids if alive(p)])

        async def stop(turn: Turn, event: dict[str, Any]) -> None:
            if event.get("tool_name") == WAIT_TOOL and event["step_state"] == "RUNNING":
                pids.append(int(Path(pidfile).read_text()))
                self.assertTrue(alive(pids[0]))
                await cancel_runtime_proc(turn.runtime)

        turn = await self.run_turn(script('''
            init()
            orphan(PIDFILE, MODE)
            use("T1", "Bash", command="sleep 600", run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            say("m1", "Hecho.")
            result()
            time.sleep(120)
        ''', PIDFILE=pidfile, MODE=mode), on_event=stop)
        self.assertEqual(turn.events[-1]["type"], "cancelled")
        self.assertTrue(await gone(pids[0]), "the command left in another group was not stopped")

    @POSIX
    async def test_a_normal_end_leaves_what_the_agent_left_running_on_purpose(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        pidfile = str(Path(folder.name) / "orphan.pid")
        self.addCleanup(lambda: Path(pidfile).exists() and alive(int(Path(pidfile).read_text()))
                        and os.kill(int(Path(pidfile).read_text()), 9))
        turn = await self.run_turn(script('''
            init()
            orphan(PIDFILE, "session")  # a dev server left on purpose, outside the group of the CLI
            say("m1", "Servidor encendido.")
            result()
        ''', PIDFILE=pidfile))
        self.assertEqual(turn.events[-1]["type"], "done")
        await asyncio.sleep(0.5)
        self.assertTrue(alive(int(Path(pidfile).read_text())))

    @POSIX
    async def test_the_time_running_out_while_waiting_also_stops_the_leftovers(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        pidfile = str(Path(folder.name) / "orphan.pid")
        self.addCleanup(lambda: Path(pidfile).exists() and alive(int(Path(pidfile).read_text()))
                        and os.kill(int(Path(pidfile).read_text()), 9))
        turn = await self.run_turn(script('''
            init()
            orphan(PIDFILE, "session")
            use("T1", "Bash", command="sleep 600", run_in_background=True)
            started("b1", "T1"); changed(task("b1"))
            launched("T1", "b1")
            say("m1", "Hecho.")
            result()
            time.sleep(120)
        ''', PIDFILE=pidfile), timeout=5)
        self.assertEqual(turn.events[-1]["type"], "done")
        self.assertTrue(await gone(int(Path(pidfile).read_text())))

    @POSIX
    async def test_stopping_an_opencode_turn_stops_the_command_it_left_with_nohup(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        pidfile = str(Path(folder.name) / "orphan.pid")
        pids: list[int] = []
        self.addCleanup(lambda: [os.kill(p, 9) for p in pids if alive(p)])

        async def stop(turn: Turn, event: dict[str, Any]) -> None:
            if event["type"] == "delta":
                pids.append(int(Path(pidfile).read_text()))
                await cancel_runtime_proc(turn.runtime)

        turn = await self.run_turn(script('''
            if "--help" in sys.argv: sys.exit(0)
            orphan(PIDFILE, "detached")
            send({"type": "text", "sessionID": "ses_1", "part": {"type": "text", "text": "Lanzado.", "messageID": "m1"}})
            time.sleep(120)
        ''', PIDFILE=pidfile), engine="opencode", on_event=stop)
        self.assertEqual(turn.events[-1]["type"], "cancelled")
        self.assertTrue(await gone(pids[0]), "the command left in another group was not stopped")

    @POSIX
    async def test_a_normal_opencode_end_leaves_its_command_alone(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        pidfile = str(Path(folder.name) / "orphan.pid")
        self.addCleanup(lambda: Path(pidfile).exists() and alive(int(Path(pidfile).read_text()))
                        and os.kill(int(Path(pidfile).read_text()), 9))
        turn = await self.run_turn(script('''
            if "--help" in sys.argv: sys.exit(0)
            orphan(PIDFILE, "detached")
            send({"type": "text", "sessionID": "ses_1", "part": {"type": "text", "text": "Lanzado.", "messageID": "m1"}})
            send({"type": "step_finish", "sessionID": "ses_1", "part": {"tokens": {}}})
        ''', PIDFILE=pidfile), engine="opencode")
        self.assertEqual(turn.events[-1]["type"], "done")
        await asyncio.sleep(0.5)
        self.assertTrue(alive(int(Path(pidfile).read_text())))

    @POSIX
    async def test_the_token_of_the_run_finds_a_process_that_left_the_session_and_nothing_else(self) -> None:
        env, mark = marked_environment(dict(os.environ))
        code = "import os, time\nos.setsid()\ntime.sleep(60)"  # a session of its own: only the token links it to the run
        mine = subprocess.Popen([sys.executable, "-c", code], env=env)
        other = subprocess.Popen([sys.executable, "-c", code])  # same kind of process, of another run
        self.addCleanup(lambda: [(p.kill(), p.wait()) for p in (mine, other)])
        await asyncio.sleep(1.0)  # the interpreters start, and `setsid` runs
        self.assertEqual(await kill_session_leftovers(2**22, [], mark), 1)  # no such session: the token alone
        await asyncio.to_thread(mine.wait, 20)  # it is our child: ended means it can be collected
        self.assertIsNotNone(mine.poll())
        self.assertIsNone(other.poll())

    @POSIX
    async def test_the_sweep_never_touches_the_session_of_the_server_itself(self) -> None:
        self.assertEqual(await kill_session_leftovers(os.getsid(0)), 0)
        self.assertEqual(await kill_session_leftovers(1), 0)


class RunFieldsTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def service(slots: RunSlots) -> RunService:
        service = object.__new__(RunService)
        service.slots = slots
        return service

    def test_the_run_summary_carries_what_the_turn_waits_for(self) -> None:
        slots = RunSlots()
        slot = slots.reserve("/p", "claude", "c1", SessionView({}, dict, lambda _state: None))
        assert slot is not None
        slot.runtime.update(waiting_background=2, background_labels=["sleep 5", "make"])
        summary = self.service(slots).run_summary(slot)
        self.assertEqual((summary["waiting_background"], summary["background_labels"]), (2, ["sleep 5", "make"]))
        slot.runtime.update(waiting_background=0, background_labels=[])
        self.assertEqual(self.service(slots).run_summary(slot)["waiting_background"], 0)

    def test_a_turn_waiting_for_its_tasks_blocks_with_its_own_reason(self) -> None:
        slots = RunSlots()
        slot = slots.reserve("/p", "claude", "c1", SessionView({}, dict, lambda _state: None))
        assert slot is not None
        service = self.service(slots)
        item = {"engine": "claude", "conversation_id": "c2"}
        with mock.patch.object(RunService, "queue_blockers", return_value=[slot]), \
                mock.patch.object(RunService, "is_orchestration", return_value=False):
            self.assertEqual(service.blocker_reason(item), "other_conversation")
            slot.runtime["waiting_background"] = 1
            self.assertEqual(service.blocker_reason(item), "background_work")
            self.assertEqual(service.blocker_reason({**item, "conversation_id": "c1"}), "background_work")

    def test_status_tells_the_clients_the_turn_already_answered_and_waits(self) -> None:
        slots = RunSlots()
        slot = slots.reserve("/p", "claude", "c1", SessionView({}, dict, lambda _state: None))
        assert slot is not None
        slot.runtime.update(running=True, waiting_background=1, background_labels=["sleep 5"])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
                mock.patch("loro_api.server.RunSlots", return_value=slots), \
                mock.patch("loro_api.routes.engines.get_docker_containers", mock.AsyncMock(return_value=[])):
            app = create_app(cfg_mgr=ConfigManager(Path(tmp)))
            status = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/status")
            body = asyncio.run(status(conversation_id="c1"))
        self.assertEqual(body["active_run"]["waiting_background"], 1)
        self.assertEqual(body["active_run"]["background_labels"], ["sleep 5"])
        self.assertEqual(body["runs"][0]["waiting_background"], 1)
        self.assertEqual(body["runs"][0]["background_labels"], ["sleep 5"])
        _ = SimpleNamespace  # (kept for the clients' tests that build the same shape)


if __name__ == "__main__":
    unittest.main()
