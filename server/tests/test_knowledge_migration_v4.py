"""Schema 4 of the memory: where a memory came from and which files it names. An older database opens with its
memories intact, after a copy; a newer one is refused as before."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from loro_api.knowledge_store import SCHEMA_VERSION, KnowledgeStore


def make_v3(path: Path) -> None:
    """A database as the version before this one left it: no origin columns, version 3, one memory in it."""
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            """CREATE TABLE entries (id TEXT PRIMARY KEY, scope TEXT NOT NULL CHECK(scope IN ('general', 'project')),
               project TEXT, category TEXT NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL,
               status TEXT NOT NULL CHECK(status IN ('active', 'pending', 'discarded')), origin TEXT NOT NULL,
               source_engine TEXT, source_conversation_id TEXT, replaces_id TEXT, version INTEGER NOT NULL DEFAULT 1,
               created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        conn.execute("CREATE TABLE skill_settings (skill_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, updated_at TEXT NOT NULL)")
        conn.execute("CREATE TABLE skill_sources (path TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
        conn.execute(
            """CREATE TABLE skill_proposals (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
               content TEXT NOT NULL, scope TEXT NOT NULL, project TEXT, origin TEXT NOT NULL, source_memory_id TEXT,
               status TEXT NOT NULL, path TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
               retire_ids TEXT NOT NULL DEFAULT '', overwrite INTEGER NOT NULL DEFAULT 0)""")
        conn.execute(
            "INSERT INTO entries VALUES ('old1', 'project', '/p', 'trampa', 'Vieja', 'texto viejo', 'active', 'user',"
            " NULL, NULL, NULL, 1, 't', 't')")
        conn.execute("PRAGMA user_version = 3")


class MigrationV4Tests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "knowledge.sqlite3"

    def version(self) -> int:
        with closing(sqlite3.connect(self.path)) as conn:
            return int(conn.execute("PRAGMA user_version").fetchone()[0])

    def test_a_database_of_version_3_opens_with_the_new_columns_and_its_memories_intact(self) -> None:
        make_v3(self.path)
        store = KnowledgeStore(self.path)
        store.initialize()
        self.assertEqual(self.version(), SCHEMA_VERSION)
        self.assertEqual(SCHEMA_VERSION, 4)
        old = store.get("old1")
        assert old is not None
        self.assertEqual((old["title"], old["text"], old["status"]), ("Vieja", "texto viejo", "active"))
        self.assertEqual((old["source_commit"], old["paths"], old["verified_at"], old["verified_commit"]), ("", [], "", ""))
        backups = list((self.root / "db_backups").glob("knowledge.sqlite3.v3-to-v4.*"))
        self.assertEqual(len(backups), 1)  # the copy made before migrating

    def test_a_database_of_version_4_is_left_alone(self) -> None:
        store = KnowledgeStore(self.path)
        store.initialize()
        store.add("algo", scope="general")
        before = self.path.read_bytes()
        KnowledgeStore(self.path).initialize()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse((self.root / "db_backups").exists())

    def test_a_database_of_version_5_is_refused_as_before(self) -> None:
        store = KnowledgeStore(self.path)
        store.initialize()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("PRAGMA user_version = 5")
        with self.assertRaises(RuntimeError):
            KnowledgeStore(self.path).initialize()

    def test_the_chain_from_older_versions_reaches_the_last_one(self) -> None:
        make_v3(self.path)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("ALTER TABLE skill_proposals DROP COLUMN retire_ids")
            conn.execute("ALTER TABLE skill_proposals DROP COLUMN overwrite")
            conn.execute("PRAGMA user_version = 2")  # the v2 step must not stop at the last version
        KnowledgeStore(self.path).initialize()
        self.assertEqual(self.version(), SCHEMA_VERSION)
        with closing(sqlite3.connect(self.path)) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(skill_proposals)")}
        self.assertTrue({"retire_ids", "overwrite"} <= columns)

    def test_a_new_database_has_the_columns_and_json_paths_come_back_as_a_list(self) -> None:
        store = KnowledgeStore(self.path)
        store.initialize()
        entry = store.add("algo", scope="general")
        self.assertEqual(entry["paths"], [])
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(json.loads(conn.execute("SELECT paths FROM entries").fetchone()[0]), [])


if __name__ == "__main__":
    unittest.main()
