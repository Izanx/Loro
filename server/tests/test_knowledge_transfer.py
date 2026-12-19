"""Gathering memories into a skill, updating one, and moving knowledge in and out as a file (task 38)."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeError, KnowledgeStore


class KnowledgeTransferTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = str(self.root / "proyecto")
        Path(self.project).mkdir()
        self.store = KnowledgeStore(self.root / "knowledge.db")
        self.store.initialize()
        self.general = self.root / "skills"

    def skill(self, **extra):
        return self.store.propose_skill(name="desplegar", description="al desplegar", content="pasos",
                                        scope="general", **extra)

    def test_a_skill_retires_the_memories_it_gathers_and_updates_only_when_asked(self) -> None:
        first = self.store.add("compilar antes", scope="general")
        second = self.store.add("reiniciar despues", scope="general")
        proposal = self.skill(source_memory_ids=[first["id"], second["id"], "no-existe"])
        self.store.approve_skill_proposal(proposal["id"], self.general)
        self.assertEqual(self.store.entries(status="active"), [])
        with self.assertRaises(KnowledgeError):
            self.store.approve_skill_proposal(self.skill()["id"], self.general)
        update = self.skill(overwrite=True)
        self.store.approve_skill_proposal(update["id"], self.general, content="pasos nuevos")
        self.assertIn("pasos nuevos", (self.general / "desplegar" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual(len(list((self.root / "skill_backups").iterdir())), 1)

    def test_a_database_of_the_previous_version_keeps_its_proposals(self) -> None:
        with closing(sqlite3.connect(self.root / "knowledge.db")) as conn, conn:
            conn.execute("ALTER TABLE skill_proposals DROP COLUMN retire_ids")
            conn.execute("ALTER TABLE skill_proposals DROP COLUMN overwrite")
            conn.execute(
                "INSERT INTO skill_proposals (id, name, description, content, scope, origin, status, created_at, "
                "updated_at) VALUES ('a', 'vieja', 'd', 'c', 'general', 'user', 'pending', 't', 't')")
            conn.execute("PRAGMA user_version = 2")
        self.store.initialize()
        self.assertEqual([(p["name"], p["overwrite"], p["retire_ids"]) for p in self.store.skill_proposals()],
                         [("vieja", 0, "")])

    def test_export_and_import_skip_what_is_already_there(self) -> None:
        self.store.add("usa uv", scope="project", project=self.project)
        service = KnowledgeService(self.store, self.root)
        file = service.export(self.project)
        self.assertEqual([m["text"] for m in file["memories"]], ["usa uv"])
        counts = service.import_file(
            [*file["memories"], {"text": "responde corto", "scope": "general"}],
            [{"name": "nueva", "description": "d", "content": "c", "scope": "general"}], self.project)
        self.assertEqual(counts, {"memories": 1, "skills": 1, "skipped": 1})
        self.assertEqual([p["origin"] for p in self.store.skill_proposals()], ["import"])


if __name__ == "__main__":
    unittest.main()
