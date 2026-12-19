"""C-44: the principal of an orchestration asks the user with a card (loro_ask_user)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api import mcp_server
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant, McpGrants
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.orchestrator import (
    Executor,
    OrchestrationStore,
    OrchestratorProfile,
    Participant,
    principal_instructions,
    run_orchestration,
)


def _grant(root: Path, role: str | None) -> McpGrant:
    return McpGrant(
        token="t", engine="claude", workdir=str(root), turn_id="turn1", grant_path=root / "g.json",
        claude_config_path=root / "c.json", opencode_config_path=root / "o.json", role=role,
    )


class AskUserToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        store = KnowledgeStore(self.root / "k.sqlite3")
        store.initialize()
        self.knowledge = KnowledgeService(store, self.root / "skills")

    def call(self, grant: McpGrant, args: dict[str, Any]) -> str:
        async def no_messages(_e: str, _c: str) -> list[dict[str, Any]]:
            return []

        return asyncio.run(run_tool(grant, "loro_ask_user", args, self.knowledge, no_messages, ()))

    def test_only_the_principal_can_ask(self) -> None:
        for role in ("executor", None, ""):
            grant = _grant(self.root, role)
            with self.subTest(role=role), self.assertRaises(ToolError):
                self.call(grant, {"question": "¿Seguimos?", "options": ["Sí", "No"]})
            self.assertEqual(grant.questions, [])

    def test_principal_question_keeps_its_fields(self) -> None:
        grant = _grant(self.root, "principal")
        text = self.call(grant, {"question": "¿Qué base de datos?", "options": ["SQLite", "Postgres", "SQLite"],
                                 "recommended": "SQLite", "multi_select": False})
        self.assertTrue(text)
        self.assertEqual(grant.questions, [{
            "question": "¿Qué base de datos?", "options": ["SQLite", "Postgres"], "is_multi_select": False,
            "recommended": "SQLite", "allow_free_text": True,
        }])
        self.call(grant, {"question": "¿Qué pantallas?", "options": ["Chat", "Ajustes"], "multi_select": True,
                          "allow_free_text": False})
        self.assertTrue(grant.questions[1]["is_multi_select"])
        self.assertFalse(grant.questions[1]["allow_free_text"])
        self.assertEqual(grant.questions[1]["recommended"], "")

    def test_invalid_questions_are_refused(self) -> None:
        grant = _grant(self.root, "principal")
        for args in (
            {"question": "  "},
            {"question": "¿A o B?", "options": ["A", "B"], "recommended": "C"},
            {"question": "¿A o B?", "allow_free_text": False},
            {"question": "¿Cuál?", "options": [str(i) for i in range(9)]},
        ):
            with self.subTest(args=args), self.assertRaises(ToolError):
                self.call(grant, args)
        self.assertEqual(grant.questions, [])
        for _ in range(4):
            self.call(grant, {"question": "¿Libre?"})
        with self.assertRaises(ToolError):
            self.call(grant, {"question": "¿Una más?"})


class AskUserListingTests(unittest.TestCase):
    def test_tool_is_listed_only_to_the_principal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            grants = McpGrants(Path(tmp) / "grants")
            grant = grants.open(engine="claude", workdir=tmp, turn_id="abc123", api_url="http://127.0.0.1:1",
                                disabled_tools=("loro_git",))

            def listed() -> set[str]:
                loaded = mcp_server.load_grant(str(grant.grant_path))
                reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, loaded)
                assert reply is not None
                return {tool["name"] for tool in reply["result"]["tools"]}

            self.assertNotIn("loro_ask_user", listed())  # chat turns and executors
            self.assertNotIn("loro_delegate", listed())  # only the principal may delegate (security review)
            grants.make_principal(grant)
            self.assertIn("loro_ask_user", listed())
            self.assertIn("loro_delegate", listed())
            self.assertNotIn("loro_git", listed())  # the user's own choices still apply
            self.assertEqual(json.loads(grant.grant_path.read_text(encoding="utf-8"))["url"], "http://127.0.0.1:1")
            grants.close(grant)

    def test_principal_instructions_ask_with_the_tool(self) -> None:
        profile = OrchestratorProfile(principal=Participant("claude"), executors=[Executor("codex", id="c1", default=True)])
        with_mcp = principal_instructions(profile, "t1", mcp=True, round_no=0)
        self.assertIn("loro_ask_user", with_mcp)
        self.assertIn("recommended", with_mcp)
        self.assertNotIn("loro_ask_user", principal_instructions(profile, "t1", mcp=False, round_no=0))


class AskUserOrchestrationTests(unittest.TestCase):
    def test_question_is_emitted_saved_and_answer_reaches_principal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "orch.sqlite3")
            store.initialize()
            profile = OrchestratorProfile(principal=Participant("claude"),
                                          executors=[Executor("codex", id="c1", default=True)])
            orch = store.create("Test", tmp, profile)
            question = {"question": "¿Qué base de datos?", "options": ["SQLite", "Postgres"],
                        "is_multi_select": False, "recommended": "SQLite", "allow_free_text": True}
            prompts: list[str] = []

            async def fake_run_child(turn: Any):
                prompts.append(turn.prompt)
                if len(prompts) == 1:
                    turn.mcp_questions.append(question)  # what the loro_ask_user call leaves on the grant
                    yield {"type": "delta", "text": "Necesito que elijas la base de datos."}
                    yield {"type": "done", "conversation_id": "p1", "response": "Necesito que elijas la base de datos."}
                else:
                    yield {"type": "done", "conversation_id": "p1", "response": "Uso SQLite."}

            async def save_fn(fn: Any, *args: Any) -> Any:
                return fn(*args)

            async def turn(prompt: str) -> list[dict[str, Any]]:
                return [ev async for ev in run_orchestration(
                    orchestration=orch, profile=profile, prompt=prompt, store=store, run_child=fake_run_child,
                    files_changed=lambda _e: [], save=save_fn)]

            events = asyncio.run(turn("Monta la persistencia"))
            kinds = [ev["type"] for ev in events]
            self.assertIn("question", kinds)
            self.assertLess(kinds.index("question"), kinds.index("done"))
            asked = next(ev for ev in events if ev["type"] == "question")
            self.assertEqual(asked["questions"], [question])
            principal = [m for m in store.messages(orch["id"]) if m["role"] == "principal"]
            self.assertEqual(principal[-1]["meta"]["questions"], [question])

            # The card's answer is the user's next message, and the principal gets it.
            events = asyncio.run(turn("SQLite"))
            self.assertIn("SQLite", prompts[-1])
            self.assertNotIn("question", [ev["type"] for ev in events])
            principal = [m for m in store.messages(orch["id"]) if m["role"] == "principal"]
            self.assertNotIn("questions", principal[-1]["meta"])


if __name__ == "__main__":
    unittest.main()
