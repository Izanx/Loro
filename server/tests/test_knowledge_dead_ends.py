"""«descartado»: what was tried and did not work goes to the agents as «do not repeat this», in a list of its own with a
third of the budget at most."""

import asyncio
import tempfile
import unittest
from pathlib import Path

from loro_api import i18n, mcp_server
from loro_api.knowledge_context import DEFAULT_BUDGET, build_context, extract_all_proposals
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import CATEGORIES, KnowledgeError, KnowledgeStore
from loro_api.mcp_grants import McpGrants
from loro_api.mcp_tools import ToolError, run_tool

TURN = "abcdef0123456789"
TRIED = "Se intentó: usar un hilo · Falló porque: se bloquea el bucle · En su lugar: asyncio.to_thread"


def entry(text: str, category: str = "trampa", number: int = 1) -> dict[str, str]:
    return {"id": f"id{number}", "title": f"t{number}", "text": text, "category": category, "scope": "project"}


class DeadEndTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = KnowledgeStore(self.root / "k.sqlite3")
        self.store.initialize()
        self.knowledge = KnowledgeService(self.store, self.root)
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")

    def test_the_category_exists_in_the_store_the_mcp_tool_and_the_list_of_the_api(self) -> None:
        self.assertIn("descartado", CATEGORIES)
        tool = next(t for t in mcp_server.TOOLS if t["name"] == "loro_propose_memory")
        self.assertIn("descartado", tool["inputSchema"]["properties"]["category"]["enum"])
        self.assertIn("Tried:", i18n.t(tool["description"]))  # the description tells the shape of the text
        added = self.store.add(TRIED, scope="general", category="descartado")
        self.assertEqual(added["category"], "descartado")

    def test_an_invented_category_is_still_refused(self) -> None:
        with self.assertRaises(KnowledgeError):
            self.store.add("texto", scope="general", category="inventada")

    def test_an_agent_proposes_it_by_the_mcp_tool_and_by_the_text_block(self) -> None:
        grants = McpGrants(self.root / "mcp")
        grant = grants.open(engine="codex", workdir=str(self.root), turn_id="b" * 32, api_url="http://x")

        async def messages(_e: str, _c: str) -> list[dict[str, str]]:
            return []

        asyncio.run(run_tool(grant, "loro_propose_memory", {"text": TRIED, "scope": "general", "category": "descartado"},
                             self.knowledge, messages, ()))
        self.assertEqual(grant.proposals[0]["category"], "descartado")
        with self.assertRaises(ToolError):
            asyncio.run(run_tool(grant, "loro_propose_memory", {"text": "otra", "scope": "general", "category": "nada"},
                                 self.knowledge, messages, ()))
        other = "Se intentó: poner el servidor en otro puerto · Falló porque: lo usa Tailscale · En su lugar: el 8765"
        answer = f"Listo.\n[[LORO:memory turn={TURN} scope=general category=descartado]]\n{other}\n[[/LORO]]"
        _, found, _ = extract_all_proposals(answer, TURN)
        self.assertEqual([(p.category, p.text) for p in found], [("descartado", other)])
        fresh = KnowledgeStore(self.root / "other.sqlite3")  # a similar proposal is already waiting in this one
        fresh.initialize()
        stored = KnowledgeService(fresh, self.root).take_proposals("codex", "c1", None, answer, TURN)
        self.assertEqual(stored[0]["category"], "descartado")

    def test_they_come_in_their_own_list_after_the_memories(self) -> None:
        block = build_context([entry("usa uv", "entorno"), entry(TRIED, "descartado", 2)], [], turn_id=TURN)
        lines = block.splitlines()
        self.assertIn("- [entorno] usa uv", lines)
        heading = lines.index("Already tried and discarded (do not repeat it unless the reason no longer holds):")
        self.assertEqual(lines[heading + 1], f"- {TRIED}")
        self.assertGreater(heading, lines.index("- [entorno] usa uv"))
        self.assertNotIn("- [descartado]", block)

    def test_the_list_of_dead_ends_never_takes_more_than_a_third_of_the_budget(self) -> None:
        dead = [entry("d" * 200, "descartado", n) for n in range(10)]
        rest = [entry("r" * 200, "trampa", 100 + n) for n in range(5)]
        block = build_context([*dead, *rest], [], turn_id=TURN, mcp=True)
        shown_dead = sum(1 for line in block.splitlines() if line.startswith("- d"))
        self.assertLessEqual(shown_dead * 200, DEFAULT_BUDGET // 3)
        self.assertGreater(sum(1 for line in block.splitlines() if line.startswith("- [trampa]")), 0)  # the project still fits
        self.assertIn("id5", block)  # the dead ends that did not fit are offered by title

    def test_the_text_is_translated_for_the_spanish_context(self) -> None:
        i18n.set_language("es")
        block = build_context([entry(TRIED, "descartado")], [], turn_id=TURN)
        self.assertIn("Ya se intentó y se descartó", block)
        self.assertNotIn("Already tried", block)


if __name__ == "__main__":
    unittest.main()
