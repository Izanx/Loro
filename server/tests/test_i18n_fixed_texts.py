"""Fixed texts that the server builds for the agent or the owner come in the language of the request (sprint 7, revision)."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from asgi_client import request

from loro_api import i18n
from loro_api.adapters.registry import AdapterRegistry
from loro_api.config import ConfigManager
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant, McpGrants
from loro_api.mcp_tools import run_tool
from loro_api.orchestrator import OrchestrationStore, OrchestratorProfile
from loro_api.server import create_app
from loro_api.usage_service import UsageService

PROFILE = {"principal": {"engine": "claude", "mode": "plan"}, "executors": [{"id": "codex-1", "engine": "codex"}]}


def _messages(_engine: str, _cid: str) -> list[dict]:
    return []


class FixedTextsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        store = KnowledgeStore(self.root / "k.sqlite3")
        store.initialize()
        self.knowledge = KnowledgeService(store, self.root)
        self.grant = McpGrant(
            token="tok", engine="codex", workdir=str(self.root), turn_id="turn-i18n",
            grant_path=self.root / "g.json", claude_config_path=self.root / "c.json",
            opencode_config_path=self.root / "o.json", previous=("claude", "c1"),
        )

    def call(self, lang: str, tool: str, args: dict, messages=_messages) -> str:  # type: ignore[no-untyped-def]
        i18n.set_language(lang)

        async def run() -> str:
            return await run_tool(self.grant, tool, args, self.knowledge,
                                  messages, ())

        return asyncio.run(run())

    def test_previous_conversation_labels(self) -> None:
        async def two(_e: str, _c: str) -> list[dict]:
            return [{"role": "user", "text": "hola"}, {"role": "assistant", "text": "qué tal"}]

        self.assertIn("1/2 Usuario: hola", self.call("es", "loro_previous_conversation", {}, two))
        self.assertIn("2/2 Agente: qué tal", self.call("es", "loro_previous_conversation", {}, two))
        self.assertIn("1/2 User: hola", self.call("en", "loro_previous_conversation", {}, two))
        self.assertIn("2/2 Agent: qué tal", self.call("en", "loro_previous_conversation", {}, two))

    def fresh_knowledge(self, name: str) -> None:
        """A knowledge base of its own: a second similar proposal in the same base is refused."""
        (self.root / name).mkdir()
        store = KnowledgeStore(self.root / name / "k.sqlite3")
        store.initialize()
        store.add("Usa uv para instalar dependencias", scope="general", project=None)
        self.knowledge = KnowledgeService(store, self.root / name)

    def test_memory_note_when_it_looks_like_an_existing_one(self) -> None:
        args = {"text": "Usa uv para instalar dependencias", "scope": "general", "category": "entorno"}
        self.fresh_knowledge("es")
        self.assertEqual(
            self.call("es", "loro_propose_memory", args),
            "Propuesta guardada (pendiente de que el usuario la apruebe). "
            "Se parece a una memoria existente; el usuario decidirá si la actualiza.",
        )
        self.fresh_knowledge("en")
        self.assertEqual(
            self.call("en", "loro_propose_memory", args),
            "Proposal saved (pending the user's approval). "
            "It looks like an existing memory; the user will decide whether to update it.",
        )

    def test_trimmed_skill_note(self) -> None:
        skill_dir = self.root / ".agents" / "skills" / "larga"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("---\nname: larga\ndescription: prueba\n---\n" + "x" * 31_000, encoding="utf-8")
        skill = self.knowledge.skills(str(self.root))[0]
        self.assertEqual(skill.name, "larga")
        self.assertTrue(self.call("es", "loro_read_skill", {"id": skill.id}).endswith(
            f"[Skill recortada: lee el resto en {skill.path} si tienes acceso]"))
        self.assertTrue(self.call("en", "loro_read_skill", {"id": skill.id}).endswith(
            f"[Skill trimmed: read the rest in {skill.path} if you have access]"))

    def test_default_proposal_name(self) -> None:
        store = OrchestrationStore(self.root / "orch.sqlite3")
        store.initialize()
        profile = OrchestratorProfile.from_dict(PROFILE)
        i18n.set_language("es")
        self.assertEqual(store.create_profile_proposal("", profile, source="agent:codex")["name"], "Propuesta")
        i18n.set_language("en")
        self.assertEqual(store.create_profile_proposal("  ", profile, source="agent:codex")["name"], "Proposal")

    def test_server_status_lines_come_in_the_language_of_the_request(self) -> None:
        local = {"x-loro-run": "t", "host": "127.0.0.1:8765"}

        def status(lang: str, adapters: list, quota: int | None = None) -> str:  # type: ignore[type-arg]
            headers = {**local, "x-loro-lang": lang}
            # The route takes the quota function when the app is built, so the fake goes in before create_app.
            with mock.patch.object(UsageService, "quota_remaining", new=mock.AsyncMock(return_value=quota)):
                app = create_app(cfg_mgr=ConfigManager(data_dir=self.root / "cfg"))
            with mock.patch.object(McpGrants, "get", return_value=self.grant), \
                    mock.patch.object(AdapterRegistry, "list_adapters", return_value=adapters):
                status_code, data, _ = request(app, "POST", "/mcp/call",
                                               body={"tool": "loro_server_status", "arguments": {}},
                                               headers=headers, ip="127.0.0.1")
            self.assertEqual(status_code, 200)
            return data["text"]

        self.assertEqual(status(lang="es", adapters=[]), "Motores disponibles: ninguno")
        self.assertEqual(status(lang="en", adapters=[]), "Available engines: none")

        codex = SimpleNamespace(engine_id="codex", capabilities=SimpleNamespace(supports_quotas=True),
                                is_available=lambda _cfg: True)
        self.assertEqual(status(lang="es", adapters=[codex], quota=42),
                         "Motores disponibles: codex\n- codex: 42% restante")
        self.assertEqual(status(lang="en", adapters=[codex], quota=42),
                         "Available engines: codex\n- codex: 42% left")


if __name__ == "__main__":
    unittest.main()
