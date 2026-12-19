"""CAP-13: the team talks, but only for what matters (board notes, questions to the principal, owner cards,
decisions taken without an answer). The principal's consultation is a scripted engine; waits are shortened."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import wait_until

from loro_api import i18n, mcp_tools, orchestration_cost, orchestration_export, team_talk
from loro_api.adapters import claude
from loro_api.mcp_grants import EXECUTOR_ONLY_TOOLS, PRINCIPAL_ONLY_TOOLS, McpGrants
from loro_api.orchestration_live import build_live
from loro_api.orchestrator import OrchestratorProfile
from loro_api.orchestrator.store import OrchestrationStore
from loro_api.team_talk import TalkError, TeamTalk

PROFILE = OrchestratorProfile.from_dict({"principal": {"engine": "claude"},
                                         "executors": [{"id": "codex-1", "engine": "codex"},
                                                       {"id": "claude-1", "engine": "claude"}]})
D1, D2 = "aaaaaa01", "bbbbbb02"


class Scripted:
    """The principal's consultation: answers from a list, optionally slowly, and remembers the prompts."""

    def __init__(self, *answers: str, delay: float = 0.0) -> None:
        self.answers = list(answers)
        self.delay = delay
        self.prompts: list[str] = []

    async def __call__(self, oid: str, did: str, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.delay:
            await asyncio.sleep(self.delay)  # Simulate the principal taking time to answer.
        return self.answers.pop(0) if self.answers else ""


class Ear:
    """An executor engine that hears while it works (Claude Code) or not."""

    def __init__(self, hears: bool = True) -> None:
        self.heard: list[str] = []
        self.hears = hears

    async def __call__(self, text: str) -> bool:
        if self.hears:
            self.heard.append(text)
        return self.hears


class TeamTalkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        i18n.set_language("en")
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows keeps the SQLite file open a moment
        self.addCleanup(folder.cleanup)
        self.store = OrchestrationStore(Path(folder.name) / "o.sqlite3")
        self.store.initialize()
        self.orch = self.store.create("Login", folder.name, PROFILE)
        self.oid = self.orch["id"]
        self.store.add_message(self.oid, "user", "Fix the login")
        self.store.add_message(self.oid, "delegation", "Fix the login form", {"delegation_id": D1, "executor_id": "codex-1"})
        self.store.add_message(self.oid, "delegation", "Write the docs", {"delegation_id": D2, "executor_id": "claude-1"})
        self.announced: list[dict[str, Any]] = []
        self.pushed: list[dict[str, Any]] = []
        self.owner_changes = 0
        self.talk = TeamTalk(self.store, announce=self.announced.append, answer_wait=0.2, owner_wait=0.2)

        async def push(oid: str, ev: dict[str, Any]) -> None:
            self.pushed.append(ev)

        def changed() -> None:
            self.owner_changes += 1

        self.talk.push = push
        self.talk.owner_changed = changed
        self.addAsyncCleanup(self.talk.close)

    def kinds(self) -> list[str]:
        return [m["meta"]["kind"] for m in self.store.messages(self.oid) if m["role"] == team_talk.TEAM_ROLE]

    async def test_a_question_is_answered_by_the_principal_and_reaches_a_listening_executor(self) -> None:
        ear = Ear()
        rules = await self.talk.join(self.oid, D1, "codex-1", 1, ear)
        self.assertIn("loro_ask_principal", rules)
        self.assertIn("Messages from the principal may also reach you", rules)
        self.talk.consult = Scripted("ANSWER: Keep the old API and add a new endpoint.")
        sent = await self.talk.ask(self.oid, D1, "Change the public API or add an endpoint?", ["Change", "Add"], "design")
        self.assertIn("Do not wait", sent)
        await self.talk.wait_idle()
        self.assertEqual(self.kinds(), ["question", "answer"])
        self.assertIn("Keep the old API", ear.heard[0])
        inbox = await self.talk.inbox(self.oid, D1)
        self.assertIn("Answer to", inbox)
        self.assertIn("Keep the old API", inbox)
        self.assertEqual(await self.talk.inbox(self.oid, D1), "Nothing new for you.")  # read once
        prompt = self.talk.consult.prompts[0]
        self.assertIn("Fix the login", prompt)
        self.assertIn("Fix the login form", prompt)
        self.assertIn("ANSWER:", prompt)
        self.assertIn("OWNER:", prompt)
        self.assertEqual([e["kind"] for e in self.pushed], ["question", "answer"])
        self.assertTrue(self.announced)
        self.assertEqual(await self.talk.leave(self.oid, D1), "")  # nothing to review

    async def test_only_blocking_questions_and_the_limits_per_task(self) -> None:
        await self.talk.join(self.oid, D1, "codex-1", 1)
        with self.assertRaises(TalkError):
            await self.talk.ask(self.oid, D1, "Which name do you prefer?", why="style")
        with self.assertRaises(TalkError) as long:
            await self.talk.ask(self.oid, D1, "x" * (team_talk.QUESTION_CHARS + 1), why="design")
        self.assertIn("Too long", str(long.exception))
        with self.assertRaises(TalkError):
            await self.talk.ask(self.oid, D1, "Pick?", ["a", "b", "c", "d", "e"], "design")
        self.talk.consult = Scripted(*["ANSWER: ok"] * 10)
        for n in range(team_talk.MAX_QUESTIONS_PER_TASK):
            await self.talk.ask(self.oid, D1, f"Question {n}?", why="ambiguous")
        with self.assertRaises(TalkError) as many:
            await self.talk.ask(self.oid, D1, "One more?", why="ambiguous")
        self.assertIn("decide yourself", str(many.exception))
        for n in range(team_talk.MAX_NOTES_PER_TASK):
            await self.talk.note(self.oid, D1, f"Note {n}")
        with self.assertRaises(TalkError):
            await self.talk.note(self.oid, D1, "Too many")
        with self.assertRaises(TalkError):
            await self.talk.note(self.oid, D1, "y" * (team_talk.NOTE_CHARS + 1))

    async def test_a_decision_cannot_contradict_an_answer_that_already_arrived(self) -> None:
        ear = Ear()
        await self.talk.join(self.oid, D1, "codex-1", 1, ear)
        self.talk.consult = Scripted("ANSWER: keep it")
        await self.talk.ask(self.oid, D1, "Delete the old table?", ["Delete", "Keep"], "destructive")
        await self.talk.wait_idle()
        qid = next(m["meta"]["id"] for m in self.store.messages(self.oid) if m["meta"].get("kind") == "question")
        with self.assertRaises(TalkError) as refused:
            await self.talk.decide(self.oid, D1, qid, "Delete")
        self.assertIn("keep it", str(refused.exception))
        self.assertNotIn("decision", self.kinds())

    async def test_no_answer_in_time_the_executor_picks_and_records_the_prudent_option(self) -> None:
        ear = Ear()
        await self.talk.join(self.oid, D1, "codex-1", 1, ear)
        self.talk.consult = Scripted("ANSWER: too late", delay=1.0)  # slower than the wait
        await self.talk.ask(self.oid, D1, "Delete the old table?", ["Delete", "Keep"], "destructive")
        await self.talk.wait_idle()
        self.assertEqual(self.kinds(), ["question", "timeout"])
        self.assertIn("most prudent option", ear.heard[-1])
        qid = self.store.messages(self.oid)[-2]["meta"]["id"]
        with self.assertRaises(TalkError):
            await self.talk.decide(self.oid, D1, "q0000000000", "Keep")
        await self.talk.decide(self.oid, D1, qid, "Keep the table", ["db/schema.sql:10-20", "not a ref with spaces"])
        with self.assertRaises(TalkError):
            await self.talk.decide(self.oid, D1, qid, "Again")
        header = await self.talk.leave(self.oid, D1)
        self.assertIn("decisions taken without an answer", header)
        self.assertIn("Delete the old table?", header)
        self.assertIn("Keep the table", header)
        self.assertIn("db/schema.sql:10-20", header)
        self.assertNotIn("spaces", header)
        state = await self.talk.state(self.oid)
        decision = next(iter(state.decisions.values()))
        self.assertEqual(decision["status"], "pending_review")
        self.assertIn(decision["id"], await self.talk.principal_reminder(self.oid))
        await self.talk.close_decision(self.oid, decision["id"], "Checked: keeping it was right")
        self.assertEqual((await self.talk.state(self.oid)).decisions[decision["id"]]["status"], "closed")
        self.assertEqual(await self.talk.principal_reminder(self.oid), "")
        self.assertIn("already closed", await self.talk.close_decision(self.oid, decision["id"], "again"))

    async def test_a_question_left_unresolved_becomes_a_decision_when_the_task_ends(self) -> None:
        await self.talk.join(self.oid, D1, "codex-1", 1)
        self.talk.consult = Scripted("", delay=5.0)
        await self.talk.ask(self.oid, D1, "Rename the module?", why="scope")
        header = await self.talk.leave(self.oid, D1)  # ends before anyone answered
        self.assertIn("did not say what it chose", header)
        self.assertEqual(self.kinds(), ["question", "decision"])
        self.assertEqual(self.talk._tasks, {})

    async def test_the_principal_hands_it_to_the_owner_once_and_the_owner_answers(self) -> None:
        ear = Ear(hears=False)  # an engine that does not hear: everything waits in the inbox
        await self.talk.join(self.oid, D1, "codex-1", 1, ear)
        self.talk.owner_wait = 5.0
        self.talk.consult = Scripted("OWNER: Publish the beta to everyone? || Yes | Only testers", "OWNER: again?")
        await self.talk.ask(self.oid, D1, "Release to all users?", why="destructive")
        await wait_until(lambda: bool(self.talk.owner_items()), "owner's question", timeout=1)
        items = self.talk.owner_items()
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual((item["kind"], item["conversation_id"], item["options"]), ("team_question", self.oid, ["Yes", "Only testers"]))
        self.assertEqual(item["question"], "Publish the beta to everyone?")
        await wait_until(lambda: self.owner_changes >= 1, "the owner's change notice", timeout=2)  # (the notice follows the item)
        self.assertIn("went to the owner", await self.talk.inbox(self.oid, D1))
        # The second blocking question of the task cannot reach the owner: its card was used.
        self.talk.answer_wait = 0.3
        await self.talk.ask(self.oid, D1, "And the changelog?", why="ambiguous")
        await wait_until(lambda: "timeout" in self.kinds(), "second question to time out", timeout=1)
        self.assertEqual(self.kinds().count("owner_question"), 1)
        self.assertTrue(await self.talk.owner_answer(self.oid, item["question_id"], "Only testers"))
        self.assertFalse(await self.talk.owner_answer(self.oid, item["question_id"], "twice"))
        self.assertEqual(self.talk.owner_items(), [])
        inbox = await self.talk.inbox(self.oid, D1)
        self.assertIn("from the owner: Only testers", inbox)
        self.assertEqual(ear.heard, [])

    async def test_an_unanswered_owner_card_stops_that_part_and_stays_waiting(self) -> None:
        ear = Ear()
        await self.talk.join(self.oid, D1, "codex-1", 1, ear)
        self.talk.consult = Scripted("OWNER: Drop the production data? || Yes | No")
        await self.talk.ask(self.oid, D1, "Drop prod data?", why="destructive")
        await self.talk.wait_idle()
        self.assertEqual(self.kinds(), ["question", "owner_question", "owner_timeout"])
        self.assertIn("Leave that part undone", ear.heard[-1])
        self.assertEqual(len(self.talk.owner_items()), 1)  # still in «Waiting for you»
        self.assertTrue(self.talk.owner_items()[0]["stopped"])
        header = await self.talk.leave(self.oid, D1)
        self.assertIn("left waiting for the owner", header)
        qid = self.talk.owner_items()[0]["question_id"]
        self.assertTrue(await self.talk.owner_dismiss(self.oid, qid))
        self.assertEqual(self.talk.owner_items(), [])

    async def test_the_board_closes_after_the_round_messages_and_each_decides_alone(self) -> None:
        await self.talk.join(self.oid, D1, "codex-1", 1)
        await self.talk.join(self.oid, D2, "claude-1", 1)
        with mock.patch.object(team_talk, "MAX_MESSAGES_PER_ROUND", 3):
            self.talk.consult = Scripted("", delay=5.0)
            self.talk.answer_wait = 10.0
            await self.talk.note(self.oid, D1, "I changed login(user) to login(user, otp)")
            await self.talk.ask(self.oid, D2, "Document the old signature too?", why="ambiguous")
            await self.talk.note(self.oid, D2, "Docs follow the new signature")
            with self.assertRaises(TalkError) as closed:
                await self.talk.note(self.oid, D1, "One more")
            self.assertIn("closed for this round", str(closed.exception))
            with self.assertRaises(TalkError):
                await self.talk.ask(self.oid, D1, "Anything?", why="design")
        self.assertEqual(self.kinds(), ["note", "question", "note", "board_closed", "timeout"])
        inbox = await self.talk.inbox(self.oid, D2)
        self.assertIn("Board · codex-1: I changed login", inbox)
        self.assertIn("No answer to", inbox)
        self.assertIn("closed for this round", inbox)
        self.assertNotIn("Docs follow", inbox)  # its own note is not news to it

    async def test_the_principal_writes_to_a_running_executor_within_its_limit(self) -> None:
        ear = Ear()
        await self.talk.join(self.oid, D1, "codex-1", 1, ear)
        with self.assertRaises(TalkError):
            await self.talk.principal_message(self.oid, D2, "not running")
        self.assertIn("while it works", await self.talk.principal_message(self.oid, D1, "Skip the CSS for now"))
        self.assertEqual(ear.heard, ["[Loro · message from the principal] Skip the CSS for now"])
        for n in range(team_talk.MAX_PRINCIPAL_WRITES_PER_TASK - 1):
            await self.talk.principal_message(self.oid, D1, f"note {n}")
        with self.assertRaises(TalkError):
            await self.talk.principal_message(self.oid, D1, "too many")
        deaf = Ear(hears=False)
        await self.talk.join(self.oid, D2, "claude-1", 1, deaf)
        self.assertIn("inbox", await self.talk.principal_message(self.oid, D2, "Use British spelling"))
        self.assertIn("Message from the principal: Use British spelling", await self.talk.inbox(self.oid, D2))

    async def test_a_late_joiner_gets_the_earlier_board_notes(self) -> None:
        await self.talk.join(self.oid, D1, "codex-1", 1)
        await self.talk.note(self.oid, D1, "Do not touch src/auth.py")
        rules = await self.talk.join(self.oid, D2, "claude-1", 2)
        self.assertIn("Do not touch src/auth.py", rules)
        self.assertEqual(await self.talk.inbox(self.oid, D2), "Nothing new for you.")

    async def test_principal_view_lists_open_questions_decisions_and_notes(self) -> None:
        await self.talk.join(self.oid, D1, "codex-1", 1)
        self.talk.consult = Scripted("", delay=5.0)
        self.talk.answer_wait = 10.0
        await self.talk.note(self.oid, D1, "Login uses otp now")
        await self.talk.ask(self.oid, D1, "Keep sessions?", why="design")
        lines = await self.talk.principal_view(self.oid)
        self.assertTrue(any(line.startswith("Open question") for line in lines), lines)
        self.assertTrue(any("Login uses otp now" in line for line in lines), lines)


class ParseConsultTests(unittest.TestCase):
    def test_markers(self) -> None:
        self.assertEqual(team_talk.parse_consult("Thinking…\nANSWER: Use option B."), ("answer", "Use option B.", []))
        self.assertEqual(team_talk.parse_consult("RESPUESTA: vale"), ("answer", "vale", []))
        self.assertEqual(team_talk.parse_consult("OWNER: Ship now? || Yes | No | Later"),
                         ("owner", "Ship now?", ["Yes", "No", "Later"]))
        self.assertEqual(team_talk.parse_consult("DUEÑO: ¿Publicar?"), ("owner", "¿Publicar?", []))
        self.assertEqual(team_talk.parse_consult("no idea"), ("none", "", []))
        kind, text, _ = team_talk.parse_consult("ANSWER: " + "z" * 900)
        self.assertEqual(kind, "answer")
        self.assertLessEqual(len(text), team_talk.ANSWER_CHARS)


class TeamToolsTests(unittest.IsolatedAsyncioTestCase):
    """The MCP tools speak for the grant's own task and orchestration, never for what the arguments say."""

    async def asyncSetUp(self) -> None:
        i18n.set_language("en")
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows keeps the SQLite file open a moment
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = OrchestrationStore(self.root / "o.sqlite3")
        self.store.initialize()
        self.oid = self.store.create("Login", folder.name, PROFILE)["id"]
        self.other = self.store.create("Other", folder.name, PROFILE)["id"]
        self.talk = TeamTalk(self.store, answer_wait=0.1, owner_wait=0.1)
        self.addAsyncCleanup(self.talk.close)
        self.grants = McpGrants(self.root / "grants")

    async def call(self, grant: Any, tool: str, args: dict[str, Any]) -> str:
        return await mcp_tools.run_tool(grant, tool, args, mock.Mock(), mock.AsyncMock(), (), team_talk=self.talk)

    def grant(self) -> Any:
        return self.grants.open(engine="codex", workdir=str(self.root), turn_id="t" * 16, api_url="http://x")

    async def test_executor_tools_need_an_executor_grant_and_speak_for_its_task(self) -> None:
        plain = self.grant()
        with self.assertRaises(mcp_tools.ToolError):
            await self.call(plain, "loro_team_note", {"text": "hi"})
        listed = json.loads(plain.grant_path.read_text(encoding="utf-8"))["disabled"]
        self.assertTrue(set(EXECUTOR_ONLY_TOOLS) | set(PRINCIPAL_ONLY_TOOLS) <= set(listed))
        executor = self.grant()
        self.grants.make_executor(executor, self.oid, D1)
        listed = json.loads(executor.grant_path.read_text(encoding="utf-8"))["disabled"]
        self.assertFalse(set(EXECUTOR_ONLY_TOOLS) & set(listed))
        self.assertTrue(set(PRINCIPAL_ONLY_TOOLS) <= set(listed))
        await self.talk.join(self.oid, D1, "codex-1", 1)
        # A delegation_id or orchestration_id in the arguments is ignored: it writes as its own task.
        await self.call(executor, "loro_team_note", {"text": "hello", "delegation_id": D2, "orchestration_id": self.other})
        notes = [m for m in self.store.messages(self.oid) if m["role"] == "team"]
        self.assertEqual((notes[0]["meta"]["delegation_id"], notes[0]["text"]), (D1, "hello"))
        self.assertEqual(self.store.messages(self.other), [])
        self.assertIn("Nothing new", await self.call(executor, "loro_team_inbox", {}))
        with self.assertRaises(mcp_tools.ToolError):
            await self.call(executor, "loro_team_message", {"delegation_id": D1, "text": "x"})

    async def test_principal_tools_only_reach_its_own_orchestration(self) -> None:
        principal = self.grant()
        self.grants.make_principal(principal)
        principal.orchestration_id = self.other
        await self.talk.join(self.oid, D1, "codex-1", 1)
        with self.assertRaises(mcp_tools.ToolError):  # D1 works in another orchestration
            await self.call(principal, "loro_team_message", {"delegation_id": D1, "text": "x"})
        with self.assertRaises(mcp_tools.ToolError):
            await self.call(principal, "loro_team_message", {"delegation_id": "../etc", "text": "x"})
        with self.assertRaises(mcp_tools.ToolError):
            await self.call(principal, "loro_close_decision", {"decision_id": "dzzzzzzzzzz"})
        principal.orchestration_id = self.oid
        self.assertIn("inbox", await self.call(principal, "loro_team_message", {"delegation_id": D1, "text": "go"}))
        with self.assertRaises(mcp_tools.ToolError):
            await self.call(principal, "loro_ask_principal", {"question": "x", "why": "design"})


class LiveAndExportTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_live_view_and_the_export_show_the_team_talk(self) -> None:
        i18n.set_language("en")
        with tempfile.TemporaryDirectory() as folder:
            store = OrchestrationStore(Path(folder) / "o.sqlite3")
            store.initialize()
            orch = store.create("Login", folder, PROFILE)
            oid = orch["id"]
            store.add_message(oid, "user", "Fix the login")
            store.add_message(oid, "delegation", "Fix the login form", {"delegation_id": D1, "executor_id": "codex-1",
                                                                        "engine": "codex", "round": 1})
            talk = TeamTalk(store, answer_wait=0.05, owner_wait=0.05)
            await talk.join(oid, D1, "codex-1", 1)
            await talk.note(oid, D1, "<script>alert(1)</script> changed login()")
            talk.consult = Scripted("ANSWER: yes")
            await talk.ask(oid, D1, "Rename it?", why="design")
            await talk.wait_idle()
            talk.consult = Scripted("OWNER: Publish? || Yes | No")
            await talk.ask(oid, D1, "Publish to the store?", why="destructive")
            await talk.wait_idle()
            talk.consult = Scripted("", delay=1.0)
            await talk.ask(oid, D1, "Drop the cache?", why="destructive")
            await talk.wait_idle()
            qid = [q for q in (await talk.state(oid)).questions.values() if q["text"] == "Drop the cache?"][0]["id"]
            await talk.decide(oid, D1, qid, "Keep it", ["cache.py:3"])
            await talk.leave(oid, D1)
            await talk.close()
            messages = store.messages(oid)
            view = build_live(orch, json.loads(orch["profile_json"]), messages)
        kinds = [m["kind"] for m in view["messages"]]
        for kind in ("board_note", "team_question", "team_answer", "owner_card", "team_notice", "decision"):
            self.assertIn(kind, kinds)
        card = next(m for m in view["messages"] if m["kind"] == "owner_card")
        self.assertTrue(card["to_owner"])
        self.assertEqual(card["options"], ["Yes", "No"])
        self.assertEqual(view["team"]["pending_review"], 1)
        self.assertEqual(view["team"]["decisions"][0]["chosen"], "Keep it")
        self.assertEqual(view["team"]["decisions"][0]["status"], "pending_review")
        self.assertEqual(len(view["team"]["owner_questions"]), 1)
        task = view["tasks"][0]
        self.assertEqual((task["team"]["questions"], task["team"]["notes"], task["team"]["pending_review"]), (3, 1, 1))
        report = orchestration_export.build_report(orch, json.loads(orch["profile_json"]), messages, view)
        self.assertIn("Team decisions", report)
        self.assertIn("Keep it", report)
        self.assertIn("Pending review", report)
        self.assertNotIn("<script>alert", report)
        self.assertIn("&lt;script&gt;", report)

    def test_consultations_are_counted_apart(self) -> None:
        runs = [{"role": "principal", "usage": {"input_tokens": 10, "output_tokens": 0}},
                {"role": "consult", "usage": {"input_tokens": 7, "output_tokens": 0}}]
        cost = orchestration_cost.build_cost([], runs)
        self.assertEqual(cost["team_tokens"], 7)
        self.assertEqual(cost["other_tokens"], 0)


class ClaudeHearsTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_message_is_written_into_a_listening_turn_only(self) -> None:
        written: list[bytes] = []
        stdin = mock.Mock()
        stdin.is_closing.return_value = False
        stdin.write.side_effect = written.append
        stdin.drain = mock.AsyncMock()
        self.assertTrue(await claude.inject_message({"active_stdin": stdin}, "hello"))
        line = json.loads(written[0].decode())
        self.assertEqual(line, {"type": "user", "message": {"role": "user", "content": "hello"}})
        self.assertFalse(await claude.inject_message({"active_stdin": None}, "hello"))
        stdin.is_closing.return_value = True
        self.assertFalse(await claude.inject_message({"active_stdin": stdin}, "hello"))
        stdin.is_closing.return_value = False
        stdin.drain.side_effect = ConnectionResetError()
        self.assertFalse(await claude.inject_message({"active_stdin": stdin}, "hello"))
        self.assertTrue(claude.ClaudeAdapter.capabilities.hears_while_running)


class OwnerCardEndpointTests(unittest.IsolatedAsyncioTestCase):
    """«Waiting for you» lists the team's card; the owner answers it or leaves it for later through the API."""

    async def asyncSetUp(self) -> None:
        import test_background_delegation as bg

        await bg.BackgroundDelegationTests.asyncSetUp(self)  # type: ignore[arg-type]
        self.endpoint = bg.BackgroundDelegationTests.endpoint.__get__(self)
        self.talk = self.app.state.team_talk
        self.talk.answer_wait = self.talk.owner_wait = 5.0
        self.addAsyncCleanup(self.talk.close)
        self.oid = self.talk.store.create("Login", str(self.project), PROFILE)["id"]
        await self.talk.join(self.oid, D1, "codex-1", 1)

    async def card(self, answer: str) -> dict[str, Any]:
        self.talk.consult = Scripted(answer)
        await self.talk.ask(self.oid, D1, "Release it?", why="destructive")
        for _ in range(100):
            inbox = await self.endpoint("/inbox", "GET")()
            cards = [item for item in inbox["items"] if item["kind"] == "team_question"]
            if cards:
                return dict(cards[0])
            await asyncio.sleep(0.02)
        self.fail("no card")

    def request(self, body: dict[str, Any]) -> Any:
        from starlette.requests import Request

        raw = json.dumps(body).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": raw, "more_body": False}

        return Request({"type": "http", "method": "POST", "path": "/", "headers": []}, receive)

    async def test_the_owner_answers_the_card(self) -> None:
        from fastapi import HTTPException

        card = await self.card("OWNER: Release to everyone? || Yes | No")
        self.assertEqual((card["conversation_id"], card["options"]), (self.oid, ["Yes", "No"]))
        answer = self.endpoint("/orchestrations/{orchestration_id}/team/questions/{question_id}/answer", "POST")
        with self.assertRaises(HTTPException) as bad:
            await answer(self.oid, "not-an-id", self.request({"answer": "Yes"}))
        self.assertEqual(bad.exception.status_code, 400)
        with self.assertRaises(HTTPException) as empty:
            await answer(self.oid, card["question_id"], self.request({"answer": " "}))
        self.assertEqual(empty.exception.status_code, 400)
        with self.assertRaises(HTTPException) as missing:
            await answer("nope", card["question_id"], self.request({"answer": "Yes"}))
        self.assertEqual(missing.exception.status_code, 404)
        self.assertEqual(await answer(self.oid, card["question_id"], self.request({"answer": "Yes"})), {"ok": True})
        with self.assertRaises(HTTPException) as again:
            await answer(self.oid, card["question_id"], self.request({"answer": "Yes"}))
        self.assertEqual(again.exception.status_code, 409)
        inbox = await self.endpoint("/inbox", "GET")()
        self.assertFalse([item for item in inbox["items"] if item["kind"] == "team_question"])

    async def test_the_owner_leaves_it_for_later(self) -> None:
        card = await self.card("OWNER: Release to everyone?")
        dismissed = await self.endpoint("/inbox/dismiss", "POST")(self.request({"run_id": card["run_id"]}))
        self.assertEqual(dismissed, {"ok": True})
        kinds = [m["meta"]["kind"] for m in self.talk.store.messages(self.oid) if m["role"] == "team"]
        self.assertEqual(kinds[-1], "owner_dismissed")
        self.assertEqual(self.talk.owner_items(), [])


if __name__ == "__main__":
    unittest.main()
